"""Tests for Claude-Quality Document Creator Upgrade (Phases 1-6).

Verifies:
- Phase 1: Elimination of boilerplate filler in templates and honest offline outlines
- Phase 2: Document type classification, adaptive typography presets, LayoutEngine, and cover variants
- Phase 3: Clean output free of forced JARVIS branding by default (with opt-in branding=True)
- Phase 4: Dynamic AI-generated theme palettes (build_dynamic_theme)
- Phase 5: Content quality gates (filler_score, flag_generic_content, check_section_diversity)
- Phase 6: Rich elements (callouts, code blocks, citations, multi-paragraph splitting) across PDF, DOCX, PPTX, HTML
"""

from __future__ import annotations

from pathlib import Path
import pytest
import docx
from pptx import Presentation
from pypdf import PdfReader

from creator.doc_types import DOCUMENT_TYPES, classify_document_type, get_document_type_spec
from creator.layout_engine import LayoutEngine
from creator.quality import (
    check_section_diversity,
    evaluate_document_quality,
    filler_score,
    flag_generic_content,
)
from creator.themes import (
    TYPOGRAPHY_PRESETS,
    build_dynamic_theme,
    get_theme,
    resolve_theme_and_typography,
)
from creator.templates import application_letter, assignment_cover, project_report, resume
from creator.pdf_maker import make_pdf
from creator.docx_maker import make_docx
from creator.pptx_maker import make_pptx
from creator.web_maker import make_website
from creator.tools import _normalize_single_section
import creator.outline as outline_module


# =====================================================================
# Phase 1 & Phase 3: Kill Slop & Clean Output (No Forced Branding)
# =====================================================================
def test_project_report_has_no_injected_boilerplate_or_branding(tmp_path: Path) -> None:
    """Templates must not inject fake executive summary/conclusion filler or JARVIS branding."""
    pdf_path = project_report(
        title="Lithium-Sulfur Cathode Stability",
        author="Dr. Elena Vance",
        chapters=[
            {
                "heading": "Electrolyte Degradation",
                "text": "Polysulfide shuttling reduces coulombic efficiency below 92% after 80 cycles.",
                "bullets": ["Ether-based solvent evaporation at 45°C"],
            }
        ],
        out_dir=str(tmp_path),
        kind="pdf",
        auto_open=False,
    )
    reader = PdfReader(pdf_path)
    full_text = "\n".join(page.extract_text() or "" for page in reader.pages)

    assert "Lithium-Sulfur Cathode Stability" in full_text
    assert "Polysulfide shuttling" in full_text
    assert "All test cases passed with zero regressions" not in full_text
    assert "JARVIS" not in full_text
    assert "Conclusion & Future Roadmap" not in full_text


def test_assignment_cover_avoids_fake_course_code_defaults(tmp_path: Path) -> None:
    """Assignment cover must not fabricate CS-2026 or Assignment 1 when omitted."""
    docx_path = assignment_cover(
        subject="Thermodynamics",
        name="Rohan Kulkarni",
        roll_no="ME-104",
        title="Entropy Analysis",
        out_dir=str(tmp_path),
        kind="docx",
        auto_open=False,
    )
    doc = docx.Document(docx_path)
    all_text = "\n".join(p.text for p in doc.paragraphs)
    for t in doc.tables:
        for row in t.rows:
            all_text += "\n" + " ".join(c.text for c in row.cells)

    assert "Rohan Kulkarni" in all_text
    assert "CS-2026" not in all_text
    assert "Assignment 1" not in all_text
    assert "JARVIS" not in all_text


def test_resume_and_letter_have_zero_jarvis_slop(tmp_path: Path) -> None:
    """Resume and letter must not inject fake 'autonomous AI systems' bios or JARVIS branding."""
    res_pdf = resume(
        data={
            "name": "Maya Lin",
            "role": "Embedded Firmware Engineer",
            "experience": [
                {
                    "role": "Firmware Engineer",
                    "company": "Helios Robotics",
                    "period": "2023 - 2026",
                    "bullets": ["Reduced CAN-bus ISR jitter from 42us to 8us on STM32H7."],
                }
            ],
        },
        out_dir=str(tmp_path),
        kind="pdf",
        auto_open=False,
    )
    res_text = "\n".join(p.extract_text() or "" for p in PdfReader(res_pdf).pages)
    assert "Maya Lin" in res_text
    assert "STM32H7" in res_text
    assert "JARVIS" not in res_text
    assert "programmatic document engines" not in res_text

    ltr_pdf = application_letter(
        data={
            "applicant_name": "Maya Lin",
            "recipient_name": "Hiring Committee",
            "company_name": "Orbital Systems",
            "subject": "Senior Firmware Role",
            "body_paragraphs": ["I built real-time motor control firmware for 6-axis industrial arms."],
        },
        out_dir=str(tmp_path),
        kind="pdf",
        auto_open=False,
    )
    ltr_text = "\n".join(p.extract_text() or "" for p in PdfReader(ltr_pdf).pages)
    assert "6-axis industrial arms" in ltr_text
    assert "JARVIS" not in ltr_text
    assert "full-lifecycle document generation" not in ltr_text


def test_offline_fallback_outline_is_honest_and_minimal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Offline fallback must be transparent instead of pretending to be an expert analysis."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    outline = outline_module.generate_outline("CRISPR Prime Editing", allow_offline_template=True)
    combined = " ".join(s.get("text", "") for s in outline["sections"])
    assert "minimal offline outline" in combined.lower()
    assert filler_score(combined) < 0.1


def test_clean_output_branding_opt_in(tmp_path: Path) -> None:
    """PDF, DOCX, PPTX, and HTML must omit JARVIS branding by default, and include it only when branding=True."""
    secs = [{"heading": "Findings", "text": "Measured throughput reached 14,200 req/s at p99 = 19ms."}]

    # Default (branding=False)
    pdf_clean = make_pdf("Throughput Benchmark", secs, out_dir=str(tmp_path), auto_open=False)
    docx_clean = make_docx("Throughput Benchmark", secs, out_dir=str(tmp_path), auto_open=False)
    pptx_clean = make_pptx("Throughput Benchmark", secs, out_dir=str(tmp_path), auto_open=False)
    html_clean = make_website("Throughput Benchmark", secs, out_dir=str(tmp_path), auto_open=False)

    assert "JARVIS" not in "\n".join(p.extract_text() or "" for p in PdfReader(pdf_clean).pages)
    assert "JARVIS" not in "\n".join(
        p.text for s in docx.Document(docx_clean).sections for p in list(s.header.paragraphs) + list(s.footer.paragraphs)
    )
    prs = Presentation(pptx_clean)
    pptx_all_text = "\n".join(
        shape.text for slide in prs.slides for shape in slide.shapes if shape.has_text_frame
    )
    assert "JARVIS" not in pptx_all_text
    assert "J.A.R.V.I.S." not in Path(html_clean).read_text(encoding="utf-8")

    # Opt-in (branding=True)
    pptx_branded = make_pptx("Branded Deck", secs, out_dir=str(tmp_path), auto_open=False, branding=True)
    prs_b = Presentation(pptx_branded)
    branded_text = "\n".join(
        shape.text for slide in prs_b.slides for shape in slide.shapes if shape.has_text_frame
    )
    assert "JARVIS" in branded_text


# =====================================================================
# Phase 2: Document Types, Adaptive Typography, Layout Engine, Cover Variants
# =====================================================================
def test_document_type_classification_and_typography() -> None:
    """Verify doc_type classification and distinct typography presets per document archetype."""
    assert classify_document_type("Research Paper on Transformer Attention") == "research_paper"
    assert classify_document_type("Software Engineer Resume") == "resume"
    assert classify_document_type("Cover Letter for Backend Role") == "letter"
    assert classify_document_type("One-Pager on Q3 Hiring") == "one_pager"
    assert classify_document_type("Microservices API Architecture RFC") == "technical_doc"
    assert classify_document_type("Q4 Revenue Analysis", kind="pptx") == "presentation_deck"

    acad = resolve_theme_and_typography("clean_light", doc_type="research_paper")
    comp = resolve_theme_and_typography("clean_light", doc_type="resume")
    assert acad["spacing"]["margin"] > comp["spacing"]["margin"]
    assert acad["spacing"]["line_spacing"] > comp["spacing"]["line_spacing"]
    assert acad["font_family_name"] == "Georgia"
    assert comp["font_family_name"] == "Arial"
    assert set(TYPOGRAPHY_PRESETS.keys()) >= {"academic", "corporate", "compact", "editorial"}


def test_layout_engine_selects_varied_layouts() -> None:
    """Verify LayoutEngine adapts section layout to content structure."""
    engine = LayoutEngine()
    assert engine.select_layout({"metrics": [{"label": "CPU", "value": "12%"}], "bullets": ["Low"]}) == "metrics_hero"
    assert engine.select_layout({"table": [["A", "B"], ["1", "2"]], "text": "Summary"}) == "data_focused"
    assert engine.select_layout({"code": {"language": "python", "content": "print(1)"}}) == "code_focused"
    assert engine.select_layout({"callout": {"type": "warning", "text": "Breaking change"}}) == "callout_highlight"
    assert engine.select_layout({"bullets": [f"Item {i}" for i in range(8)]}) == "multi_column"
    assert engine.select_layout({"text": "A " * 300, "bullets": []}) == "narrative"


@pytest.mark.parametrize("variant", ["executive", "academic", "minimal", "editorial", "showcase"])
def test_pdf_and_docx_cover_variants(tmp_path: Path, variant: str) -> None:
    """All 5 cover variants render cleanly without error."""
    secs = [{"heading": "Section 1", "text": "Concrete findings from lab bench tests."}]
    pdf_p = make_pdf(
        f"Cover {variant}",
        secs,
        out_dir=str(tmp_path),
        subtitle="Test Subtitle",
        author="Ada Lovelace",
        cover_variant=variant,
        auto_open=False,
    )
    docx_p = make_docx(
        f"Cover {variant}",
        secs,
        out_dir=str(tmp_path),
        subtitle="Test Subtitle",
        author="Ada Lovelace",
        cover_variant=variant,
        auto_open=False,
    )
    assert Path(pdf_p).exists() and Path(pdf_p).stat().st_size > 1000
    assert Path(docx_p).exists() and Path(docx_p).stat().st_size > 1000


# =====================================================================
# Phase 4: Dynamic AI-Generated Themes
# =====================================================================
def test_dynamic_theme_palette_generation_and_rendering(tmp_path: Path) -> None:
    """Custom AI-generated palette builds a valid theme and renders across PDF/DOCX/PPTX/HTML."""
    custom_theme = build_dynamic_theme({
        "name": "quantum_cobalt",
        "bg_color": "#0F172A",
        "text_color": "#F8FAFC",
        "primary_color": "#2563EB",
        "secondary_color": "#38BDF8",
        "accent_color": "#10B981",
        "typography_feel": "technical",
    })
    assert custom_theme["name"] == "quantum_cobalt"
    assert get_theme(custom_theme)["bg_color"] == "#0F172A"

    secs = [{"heading": "Gate Fidelity", "text": "Two-qubit CZ gate fidelity measured at 99.62%."}]
    pdf_p = make_pdf("Dynamic Theme Test", secs, theme=custom_theme, out_dir=str(tmp_path), auto_open=False)
    html_p = make_website("Dynamic Theme Test", secs, theme=custom_theme, out_dir=str(tmp_path), auto_open=False)
    assert "quantum_cobalt" in pdf_p
    assert "#2563EB" in Path(html_p).read_text(encoding="utf-8")


# =====================================================================
# Phase 5: Content Quality Gates
# =====================================================================
def test_quality_gates_detect_filler_and_duplication() -> None:
    """Verify filler_score, flag_generic_content, and check_section_diversity catch AI slop."""
    slop_sections = [
        {
            "heading": "Overview",
            "text": "This comprehensive analysis delivers a strategic framework with robust architecture and cutting-edge technology.",
            "bullets": ["Synergistic approach to operational excellence", "Best-in-class paradigm shift"],
        },
        {
            "heading": "Duplicate",
            "text": "This comprehensive analysis delivers a strategic framework with robust architecture and cutting-edge technology.",
            "bullets": ["Synergistic approach to operational excellence", "Best-in-class paradigm shift"],
        },
    ]
    report = evaluate_document_quality(slop_sections)
    assert report["passed"] is False
    assert report["score"] < 70
    assert len(report["filler_warnings"]) >= 1
    assert len(report["diversity_warnings"]) >= 1

    clean_sections = [
        {
            "heading": "Thermal Budget",
            "text": "At 18W TDP, the heatsink maintains die temperature at 67°C under sustained AVX-512 load.",
            "bullets": ["Copper vapor chamber lowers thermal resistance by 0.14 °C/W."],
        },
        {
            "heading": "Memory Bandwidth",
            "text": "Dual-channel LPDDR5X-7500 delivers 120 GB/s peak theoretical bandwidth.",
            "bullets": ["Measured STREAM Triad throughput reaches 98.4 GB/s."],
        },
    ]
    clean_report = evaluate_document_quality(clean_sections)
    assert clean_report["passed"] is True
    assert clean_report["score"] == 100


# =====================================================================
# Phase 6: Rich Elements (Callouts, Code Blocks, Citations, Multi-Paragraph)
# =====================================================================
def test_rich_elements_preserved_and_rendered_across_all_formats(tmp_path: Path) -> None:
    """Verify callouts, code blocks, citations, and multi-column bullets render across PDF, DOCX, PPTX, HTML."""
    raw_section = {
        "heading": "Async Retry Implementation",
        "text": "Exponential backoff prevents thundering-herd retries when upstream APIs return 429.\n\nJitter spreads client reconnects evenly across the backoff window.",
        "callout": {
            "type": "warning",
            "title": "Rate Limit Guard",
            "text": "Never retry 400 Bad Request errors; only retry 429 and 5xx.",
        },
        "code": {
            "language": "python",
            "content": "delay = min(cap, base * (2 ** attempt)) * random.uniform(0.5, 1.0)",
        },
        "bullets": [f"Retry rule {i}" for i in range(1, 9)],
        "citations": [
            {"id": "1", "text": "AWS Architecture Blog: Exponential Backoff and Jitter", "url": "https://aws.amazon.com/builders-library/"}
        ],
    }

    norm = _normalize_single_section(raw_section)
    assert "callout" in norm
    assert "code" in norm
    assert "citations" in norm

    pdf_p = make_pdf("Retry Design", [norm], doc_type="technical_doc", out_dir=str(tmp_path), auto_open=False)
    docx_p = make_docx("Retry Design", [norm], doc_type="technical_doc", out_dir=str(tmp_path), auto_open=False)
    pptx_p = make_pptx("Retry Design", [norm], doc_type="presentation_deck", out_dir=str(tmp_path), auto_open=False)
    html_p = make_website("Retry Design", [norm], doc_type="technical_doc", out_dir=str(tmp_path), auto_open=False)

    pdf_txt = "\n".join(p.extract_text() or "" for p in PdfReader(pdf_p).pages)
    assert "Rate Limit Guard" in pdf_txt
    assert "random.uniform" in pdf_txt
    assert "AWS Architecture Blog" in pdf_txt

    html_txt = Path(html_p).read_text(encoding="utf-8")
    assert "callout-warning" in html_txt
    assert "copyCode" in html_txt
    assert "AWS Architecture Blog" in html_txt

    assert Path(docx_p).stat().st_size > 5000
    assert Path(pptx_p).stat().st_size > 5000


def test_default_clean_light_from_brain_allows_dynamic_theme_and_inline_markdown(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Passing default theme='clean_light' without explicit light directive lets AI/semantic theme run."""
    monkeypatch.setenv("GEMINI_API_KEY", "AQ.FakeValidKeyForTesting1234567890")
    captured: Dict[str, Any] = {}

    def fake_single_pass(*args: Any, **kwargs: Any) -> Dict[str, Any]:
        return {
            "title": "WebSocket Flow Control",
            "subtitle": "Bounded Queues in Python",
            "document_type": "technical_doc",
            "theme_config": build_dynamic_theme({
                "name": "async_slate",
                "bg_color": "#FFFFFF",
                "text_color": "#0F172A",
                "primary_color": "#0284C7",
                "secondary_color": "#38BDF8",
                "accent_color": "#0D9488",
                "typography_feel": "technical",
            }),
            "sections": [
                {
                    "heading": "Bounded Queues",
                    "text": "Use `asyncio.Queue(maxsize=256)` with **explicit** drop policies.",
                    "bullets": ["Track `queue.qsize()` per peer"],
                }
            ],
        }

    monkeypatch.setattr(outline_module, "_request_gemini_outline", fake_single_pass)

    pdf_p = outline_module.create_document(
        topic="Python WebSocket Backpressure Techniques",
        kind="pdf",
        theme="clean_light",
        out_dir=str(tmp_path),
        auto_open=False,
    )
    assert "async_slate" in pdf_p
    pdf_txt = "\n".join(p.extract_text() or "" for p in PdfReader(pdf_p).pages)
    assert "`asyncio.Queue" not in pdf_txt
    assert "asyncio.Queue(maxsize=256)" in pdf_txt
    assert "**explicit**" not in pdf_txt

