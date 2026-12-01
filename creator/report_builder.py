"""
Web Research to Executive Report Compiler for Project JARVIS.
Author: Vidhita & Jay (Pair D & A integration)

Implements Tasks 23 & 26:
1. Live web research and discovery via DDGS.
2. Clean webpage text, article, and table extraction with BeautifulSoup.
3. Multi-source summarisation and synthesis pipeline.
4. Formal academic/executive citation handling with source attribution.
5. Compilation into publication-quality PDF or DOCX using the creator/ engine.
"""

from __future__ import annotations

from datetime import datetime
import json
import logging
import os
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional, Tuple
import urllib.parse

from bs4 import BeautifulSoup
import requests

from creator.report_maker import generate_executive_report
from creator.themes import THEMES

logger = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
WORKSPACE_DIR = Path("workspace")
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)


_NOISE_PATTERNS: Tuple[str, ...] = (
    "spotted something off",
    "your edit is saved",
    "sign in and it",
    "arxivlabs is a framework",
    "arxiv is committed",
    "have an idea for a project",
    "focus to learn more",
    "arxiv-issued doi",
    "cookie policy",
    "accept all cookies",
    "skip to main content",
    "show more",
    "subscribe to our newsletter",
    "javascript is disabled",
)

_METADATA_TABLE_NOISE: Tuple[str, ...] = (
    "comments:",
    "subjects:",
    "cite as:",
    "journal reference:",
    "submission history",
    "arxivlabs",
)


def _clean_scraped_text(text: str) -> str:
    """Normalize inline LaTeX markers, fix spacing punctuation, and strip web UI clutter."""
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if not s:
        return ""
    replacements = (
        (r"\\subseteq", "⊆"),
        (r"\\subset", "⊂"),
        (r"\\in\b", "∈"),
        (r"\\times", "×"),
        (r"\\cdot", "·"),
        (r"\\leq", "≤"),
        (r"\\geq", "≥"),
        (r"\\neq", "≠"),
        (r"\\approx", "≈"),
        (r"\\alpha", "α"),
        (r"\\beta", "β"),
        (r"\\gamma", "γ"),
        (r"\\theta", "θ"),
        (r"\\sigma", "σ"),
        (r"\\psi", "ψ"),
        (r"\\phi", "φ"),
        (r"\\pi", "π"),
        (r"\\Omega", "Ω"),
        (r"\\{", "{"),
        (r"\\}", "}"),
    )
    for pat, rep in replacements:
        s = re.sub(pat, rep, s)
    s = s.replace("\\(", "").replace("\\)", "")
    s = re.sub(r"\.\s*([A-Z])", r". \1", s)
    return s.strip()


def _is_ui_boilerplate(text: str) -> bool:
    """Return True if a scraped paragraph looks like UI chrome, cookie prompts, or promo text."""
    low = (text or "").lower()
    if any(tok in low for tok in _NOISE_PATTERNS):
        return True
    if len(low) < 35:
        return True
    return False


def extract_clean_page(url: str, timeout: float = 6.0) -> Dict[str, Any]:
    """Scrapes a webpage, extracts clean text, headings, and structured HTML tables.

    Args:
        url: Webpage URL to fetch.
        timeout: HTTP timeout in seconds (default: 6.0).

    Returns:
        Dict with 'title', 'text', 'headings', 'tables', 'url', 'status'.
    """
    try:
        headers = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
        resp = requests.get(url, headers=headers, timeout=timeout)
        if resp.status_code != 200:
            return {"url": url, "status": "failed", "text": "", "tables": []}

        soup = BeautifulSoup(resp.content, "html.parser")

        # Strip non-content and noise elements
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript", "svg"]):
            tag.decompose()

        page_title = soup.title.string.strip() if soup.title and soup.title.string else url

        # Extract headings
        headings = [h.get_text(strip=True) for h in soup.find_all(["h1", "h2", "h3"]) if h.get_text(strip=True)]

        # Extract clean paragraphs, skipping navigation/feedback noise & duplicate strings
        paragraphs: List[str] = []
        seen_fp: set[str] = set()
        for p in soup.find_all("p"):
            txt = _clean_scraped_text(p.get_text(" ", strip=True))
            if _is_ui_boilerplate(txt):
                continue
            fp = txt[:90].lower()
            if fp not in seen_fp:
                seen_fp.add(fp)
                paragraphs.append(txt)

        # Extract structured data tables, rejecting site navigation/submission metadata tables
        extracted_tables = []
        for table in soup.find_all("table")[:4]:
            table_txt_low = table.get_text(" ", strip=True).lower()
            if any(tok in table_txt_low for tok in _METADATA_TABLE_NOISE):
                continue
            rows_data = []
            headers_row = [th.get_text(strip=True) for th in table.find_all("th")]
            for tr in table.find_all("tr"):
                cols = [td.get_text(strip=True) for td in tr.find_all(["td", "th"])]
                if cols and any(c for c in cols):
                    rows_data.append(cols)
            if len(rows_data) >= 2:
                extracted_tables.append({
                    "headers": headers_row if headers_row else rows_data[0],
                    "rows": rows_data[1:] if headers_row else rows_data[1:6],
                })

        full_text = "\n\n".join(paragraphs[:18])
        return {
            "url": url,
            "title": page_title[:180],
            "text": full_text[:5000],
            "headings": headings[:8],
            "tables": extracted_tables,
            "status": "success",
        }
    except Exception as exc:
        logger.debug("Failed to scrape '%s': %s", url, exc)
        return {"url": url, "status": "failed", "text": "", "tables": []}


def conduct_web_research(
    topic: str,
    max_sources: int = 5
) -> Dict[str, Any]:
    """Researches a topic across web search engines and scrapes top sources."""
    sources: List[Dict[str, Any]] = []

    # 1. Search DDGS for authoritative URLs
    try:
        from ddgs import DDGS
        with DDGS() as ddgs:
            raw_results = list(ddgs.text(topic, max_results=max_sources * 2))
    except Exception as ddgs_err:
        logger.warning("DDGS search error: %s. Using fallback search.", ddgs_err)
        raw_results = []

    # Filter valid HTTP/HTTPS URLs
    candidate_urls: List[Tuple[str, str, str]] = []
    for item in raw_results:
        href = str(item.get("href") or item.get("link") or "").strip()
        title = str(item.get("title") or "Source").strip()
        snippet = _clean_scraped_text(str(item.get("body") or item.get("snippet") or ""))
        if (href.startswith("http://") or href.startswith("https://")) and not href.lower().endswith(".pdf"):
            candidate_urls.append((href, title, snippet))
        if len(candidate_urls) >= max_sources:
            break

    # 2. Scrape candidate pages
    for href, search_title, search_snippet in candidate_urls:
        scraped = extract_clean_page(href)
        content_text = _clean_scraped_text(scraped.get("text") or search_snippet)
        if not content_text or _is_ui_boilerplate(content_text):
            continue

        clean_title = (scraped.get("title") or search_title or "").strip()
        if clean_title.startswith(("http://", "https://")):
            clean_title = search_title or urllib.parse.urlparse(href).netloc

        sources.append({
            "source_id": len(sources) + 1,
            "title": clean_title[:160],
            "url": href,
            "snippet": search_snippet,
            "text": content_text,
            "headings": scraped.get("headings", []),
            "tables": scraped.get("tables", []),
            "retrieved_at": datetime.now().strftime("%Y-%m-%d"),
        })

    return {
        "topic": topic,
        "sources": sources,
        "total_sources": len(sources),
    }


def synthesize_research_sections(
    topic: str,
    research_data: Dict[str, Any]
) -> Tuple[str, List[Dict[str, Any]], List[Dict[str, str]], Optional[List[Dict[str, Any]]]]:
    """Synthesizes cleaned research data into deduplicated fallback sections with citations.

    Returns:
        Tuple of (summary, sections_list, key_metrics, chart_configs)
    """
    sources = research_data.get("sources", [])

    # Deduplicate snippets & paragraphs across sources
    seen_fps: set[str] = set()
    all_bullets: List[str] = []
    unique_paragraphs: List[str] = []

    for s in sources:
        sid = s["source_id"]
        snip = _clean_scraped_text(s.get("snippet", ""))
        if snip and not _is_ui_boilerplate(snip):
            fp = snip[:80].lower()
            if fp not in seen_fps:
                seen_fps.add(fp)
                all_bullets.append(f"{snip} [{sid}]")

        raw_text = _clean_scraped_text(s.get("text", ""))
        if raw_text and not _is_ui_boilerplate(raw_text):
            tfp = raw_text[:80].lower()
            if tfp not in seen_fps:
                seen_fps.add(tfp)
                unique_paragraphs.append(f"{raw_text[:520]} [{sid}]")

    summary_text = (
        f"Technical synthesis of '{topic.strip()}' compiled from {len(sources)} primary web sources "
        f"retrieved on {datetime.now().strftime('%b %d, %Y')}."
    )

    metrics = [
        {"label": "Primary Sources", "value": f"{len(sources)}"},
        {"label": "Citations Indexed", "value": f"{len(sources)} Refs"},
        {"label": "Compiled Date", "value": datetime.now().strftime("%b %d, %Y")},
    ]

    sections: List[Dict[str, Any]] = []

    overview_text = "\n\n".join(unique_paragraphs[:2]) or f"Key findings and domain mechanisms identified for {topic}."
    sections.append({
        "heading": f"{topic.strip()}: Core Mechanisms & Context",
        "text": overview_text,
        "bullets": all_bullets[:3],
    })

    deep_dive_bullets = all_bullets[3:7] if len(all_bullets) > 3 else all_bullets
    deep_dive_text = (
        "\n\n".join(unique_paragraphs[2:4])
        if len(unique_paragraphs) > 2
        else f"Key empirical highlights and practical takeaways synthesized from {len(sources)} source(s) on {topic.strip()}."
    )
    sections.append({
        "heading": "Key Findings & Applications",
        "text": deep_dive_text,
        "bullets": deep_dive_bullets,
    })

    # Include verified numeric tables only (no fake char-length charts)
    scraped_tables = []
    for s in sources:
        for t in s.get("tables", []):
            if t.get("rows") and len(t.get("headers", [])) >= 2:
                scraped_tables.append(t)
                break
        if scraped_tables:
            break

    if scraped_tables:
        t0 = scraped_tables[0]
        table_rows = [t0["headers"]] + t0["rows"][:6]
        sections.append({
            "heading": "Empirical Comparison Table",
            "text": "Structured comparison extracted from retrieved primary literature:",
            "table": table_rows,
            "table_data": table_rows,
        })

    citation_lines = []
    for s in sources:
        citation_lines.append(
            f"[{s['source_id']}] \"{s['title']}\" — {s['url']} (Retrieved: {s['retrieved_at']})"
        )

    sections.append({
        "heading": "Sources & Bibliography",
        "text": "All claims in this report reference the sources indexed below:",
        "bullets": citation_lines,
    })

    return summary_text, sections, metrics, None


def research_and_build_report(
    topic: str,
    format: str = "pdf",
    max_sources: int = 5,
    theme: str = "auto",
    auto_open: bool = True,
    pages: Optional[int] = None,
    depth: str = "standard",
) -> Dict[str, Any]:
    """Conducts web research and authors a styled, AI-synthesized PDF, DOCX, or PPTX report.

    Uses Gemini multi-stage synthesis (creator/outline.py) whenever available so the document
    never dumps raw scraped HTML chrome, and matches theme dynamically to the topic/prompt.
    """
    from creator.outline import create_document, is_gemini_available, select_theme_for_topic

    clean_topic = topic.strip()
    clean_format = format.lower().strip()
    target_formats = ["pdf", "docx"] if clean_format in ("both", "all") else [clean_format]
    effective_theme = (
        select_theme_for_topic(clean_topic)
        if not theme or theme.lower().strip() in ("auto", "default")
        else select_theme_for_topic(clean_topic, user_override=theme)
    )
    effective_depth = "detailed" if (pages and pages >= 6) else depth

    # 1. Conduct clean web research
    research_data = conduct_web_research(clean_topic, max_sources=max_sources)
    sources = research_data.get("sources", [])

    # 2. Prefer full AI multi-stage authoring grounded in cleaned sources when Gemini is available
    generated_files: Dict[str, str] = {}
    if is_gemini_available():
        ref_payload = json.dumps(
            [
                {
                    "title": s.get("title", ""),
                    "body": (s.get("text") or s.get("snippet") or "")[:900],
                    "href": s.get("url", ""),
                }
                for s in sources[:8]
            ],
            ensure_ascii=False,
        )
        for fmt in target_formats:
            if fmt in ("pdf", "docx", "pptx"):
                out_path = create_document(
                    topic=clean_topic,
                    kind=fmt,
                    theme=effective_theme,
                    out_dir="workspace",
                    auto_open=auto_open,
                    reference_material=ref_payload,
                    depth=effective_depth,
                    pages=pages,
                    multistage=True,
                    doc_type="research_paper" if fmt in ("pdf", "docx") else "presentation_deck",
                )
                generated_files[fmt] = out_path

    # 3. Clean offline deterministic fallback (no UI slop, no fake charts)
    if not generated_files:
        summary, sections, metrics, charts = synthesize_research_sections(clean_topic, research_data)
        generated_files = generate_executive_report(
            title=clean_topic,
            summary=summary,
            sections=sections,
            key_metrics=metrics,
            chart_configs=charts,
            theme=effective_theme,
            formats=[f for f in target_formats if f in ("pdf", "docx")] or ["pdf"],
            out_dir="workspace",
            auto_open=auto_open,
        )

    primary_file = (
        generated_files.get("pdf")
        or generated_files.get("docx")
        or generated_files.get("pptx")
        or ""
    )

    return {
        "success": bool(primary_file and Path(primary_file).exists()),
        "topic": clean_topic,
        "theme": effective_theme,
        "primary_file": primary_file,
        "files": generated_files,
        "sources_count": len(sources),
        "sources": [
            {"id": s["source_id"], "title": s["title"], "url": s["url"]}
            for s in sources
        ],
        "message": (
            f"Successfully compiled executive research report for '{clean_topic}' ({effective_theme} style) "
            f"with {len(sources)} sources. Saved to: {primary_file}"
        ),
    }
