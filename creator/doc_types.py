"""Document Type Taxonomy & Classification for JARVIS Document Creator.

Maps document intent (research paper, business report, one-pager, letter,
resume, presentation deck, technical doc) to structure, cover page style,
typography preset, and tone.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional

DOCUMENT_TYPES: Dict[str, Dict[str, Any]] = {
    "research_paper": {
        "name": "research_paper",
        "description": "Academic or scientific research paper with structured methodology and citations.",
        "structure": [
            "abstract",
            "introduction",
            "methodology",
            "results",
            "discussion",
            "conclusion",
            "references",
        ],
        "cover_page": True,
        "cover_variant": "academic",
        "numbering": "academic",
        "tone": "academic, evidence-driven, precise",
        "typography_preset": "academic",
    },
    "business_report": {
        "name": "business_report",
        "description": "Analytical business or strategy report with KPIs, tables, and recommendations.",
        "structure": ["executive_summary", "analysis", "recommendations"],
        "cover_page": True,
        "cover_variant": "executive",
        "numbering": "corporate",
        "tone": "analytical, direct, decision-oriented",
        "typography_preset": "corporate",
    },
    "one_pager": {
        "name": "one_pager",
        "description": "Concise single-page brief, memo, or summary without a separate cover page.",
        "structure": ["single_section"],
        "cover_page": False,
        "cover_variant": "minimal",
        "numbering": None,
        "tone": "concise, crisp, scannable",
        "typography_preset": "compact",
    },
    "letter": {
        "name": "letter",
        "description": "Formal cover letter, application letter, or executive correspondence.",
        "structure": ["header", "salutation", "body", "closing"],
        "cover_page": False,
        "cover_variant": "editorial",
        "numbering": None,
        "tone": "formal, clear, personal",
        "typography_preset": "editorial",
    },
    "resume": {
        "name": "resume",
        "description": "Compact, scannable curriculum vitae or resume starting directly on page 1.",
        "structure": ["header", "summary", "experience", "skills", "education"],
        "cover_page": False,
        "cover_variant": "minimal",
        "numbering": None,
        "tone": "accomplishment-oriented, quantitative, crisp",
        "typography_preset": "compact",
    },
    "presentation_deck": {
        "name": "presentation_deck",
        "description": "Visual 16:9 presentation slide deck designed for live storytelling.",
        "structure": ["title_slide", "content_slides", "closing"],
        "cover_page": True,
        "cover_variant": "showcase",
        "numbering": None,
        "tone": "engaging, visual, high-signal",
        "typography_preset": "corporate",
    },
    "technical_doc": {
        "name": "technical_doc",
        "description": "Engineering specification, architecture RFC, or developer documentation.",
        "structure": [
            "overview",
            "architecture",
            "implementation",
            "api_reference",
            "deployment",
        ],
        "cover_page": True,
        "cover_variant": "minimal",
        "numbering": "technical",
        "tone": "precise, concrete, implementation-focused",
        "typography_preset": "corporate",
    },
}

DOC_TYPE_ALIASES: Dict[str, str] = {
    "research": "research_paper",
    "paper": "research_paper",
    "academic": "research_paper",
    "thesis": "research_paper",
    "report": "business_report",
    "business": "business_report",
    "executive_report": "business_report",
    "brief": "one_pager",
    "memo": "one_pager",
    "summary": "one_pager",
    "one-pager": "one_pager",
    "onepager": "one_pager",
    "cover_letter": "letter",
    "application_letter": "letter",
    "cv": "resume",
    "curriculum_vitae": "resume",
    "deck": "presentation_deck",
    "slides": "presentation_deck",
    "presentation": "presentation_deck",
    "pptx": "presentation_deck",
    "tech": "technical_doc",
    "technical": "technical_doc",
    "spec": "technical_doc",
    "rfc": "technical_doc",
    "architecture": "technical_doc",
    "documentation": "technical_doc",
}


def get_document_type_spec(doc_type: Optional[str]) -> Dict[str, Any]:
    """Return the document type specification, falling back to 'business_report'."""
    if not doc_type:
        return DOCUMENT_TYPES["business_report"]
    key = str(doc_type).strip().lower().replace(" ", "_").replace("-", "_")
    if key in DOCUMENT_TYPES:
        return DOCUMENT_TYPES[key]
    if key in DOC_TYPE_ALIASES:
        return DOCUMENT_TYPES[DOC_TYPE_ALIASES[key]]
    return DOCUMENT_TYPES["business_report"]


def classify_document_type(
    topic: str,
    kind: str = "pdf",
    user_override: Optional[str] = None,
) -> str:
    """Classify a user request/topic into a canonical document type.

    Args:
        topic: Topic or user prompt.
        kind: Output file kind ('pdf', 'docx', 'pptx', 'web').
        user_override: Explicit document type override if supplied.

    Returns:
        str: Canonical key in DOCUMENT_TYPES.
    """
    if user_override:
        key = str(user_override).strip().lower().replace(" ", "_").replace("-", "_")
        if key in DOCUMENT_TYPES:
            return key
        if key in DOC_TYPE_ALIASES:
            return DOC_TYPE_ALIASES[key]

    clean_kind = (kind or "pdf").strip().lower()
    if clean_kind in ("pptx", "presentation", "slides", "deck"):
        return "presentation_deck"

    t = (topic or "").strip().lower()
    if re.search(r"\b(resume|curriculum vitae|\bcv\b)\b", t):
        return "resume"
    if re.search(r"\b(cover letter|application letter|resignation|recommendation letter|formal letter)\b", t):
        return "letter"
    if re.search(r"\b(one[\s-]?pager|memo|quick brief|cheat[\s-]?sheet|fact[\s-]?sheet|handout)\b", t):
        return "one_pager"
    if re.search(r"\b(research paper|literature review|white[\s-]?paper|thesis|dissertation|empirical study|journal|academic)\b", t):
        return "research_paper"
    if re.search(
        r"\b(api|sdk|rfc|architecture|specification|system design|implementation|deployment|"
        r"microservices|protocol|codebase|cli|devops|python|javascript|typescript|rust|golang|"
        r"websocket|http|quic|grpc|graphql|backpressure|async|concurrency|database|sql|postgres|"
        r"redis|kafka|kubernetes|docker|linux|compiler|algorithm|distributed|backend|frontend|"
        r"cybersecurity|encryption|oauth|jwt)\b",
        t,
    ):
        return "technical_doc"

    return "business_report"
