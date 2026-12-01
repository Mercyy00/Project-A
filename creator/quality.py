"""Content Quality Gates for JARVIS Document Creator.

Detects generic AI-slop filler phrases, thin sections, and repetitive
cross-section content before rendering final documents.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Set

FILLER_PHRASES: List[str] = [
    "comprehensive analysis",
    "strategic framework",
    "key insights",
    "robust architecture",
    "cutting-edge technology",
    "in today's rapidly evolving",
    "it is worth noting that",
    "plays a crucial role",
    "leveraging the power of",
    "paradigm shift",
    "synergistic approach",
    "holistic perspective",
    "best-in-class",
    "world-class",
    "state-of-the-art",
    "seamless integration",
    "actionable insights",
    "operational excellence",
    "next-generation",
    "delivers a strategic analysis",
    "outlining essential methodologies",
    "confirm robust stability and production readiness",
    "zero regressions",
]


def filler_score(text: str) -> float:
    """Compute a normalized 0.0-1.0 score indicating AI filler phrase density.

    Args:
        text: Input prose or combined section text.

    Returns:
        float: Score in [0.0, 1.0]. Higher values indicate heavier generic filler.
    """
    clean = (text or "").strip().lower()
    if not clean:
        return 0.0

    hits = 0
    for phrase in FILLER_PHRASES:
        if phrase in clean:
            hits += clean.count(phrase)

    word_count = max(len(re.findall(r"\w+", clean)), 1)
    # Normalize: ~3 filler hits in 100 words => high slop (~0.6), 1 hit in 40 words => ~0.5
    raw_density = (hits * 20.0) / float(word_count)
    return round(min(1.0, raw_density), 3)


def _tokenize(text: str) -> Set[str]:
    """Extract meaningful lowercase content tokens (>= 4 chars)."""
    words = re.findall(r"[a-zA-Z0-9\u0900-\u097f]{4,}", (text or "").lower())
    stopwords = {
        "this", "that", "with", "from", "have", "will", "been", "they", "their",
        "which", "when", "where", "what", "there", "these", "those", "about",
        "into", "over", "under", "more", "most", "such", "also", "only", "some",
    }
    return {w for w in words if w not in stopwords}


def check_section_diversity(
    sections: List[Dict[str, Any]],
    similarity_threshold: float = 0.55,
) -> List[str]:
    """Detect pairs of sections with overly repetitive or overlapping content.

    Args:
        sections: List of section dictionaries.
        similarity_threshold: Jaccard similarity above which a warning is raised.

    Returns:
        List[str]: Human-readable warnings for overlapping section pairs.
    """
    warnings: List[str] = []
    token_sets: List[tuple[str, Set[str]]] = []

    for idx, sec in enumerate(sections):
        if not isinstance(sec, dict):
            continue
        heading = str(sec.get("heading") or f"Section {idx + 1}")
        combined = " ".join(
            [str(sec.get("text") or "")]
            + [str(b) for b in (sec.get("bullets") or [])]
        )
        tokens = _tokenize(combined)
        if len(tokens) >= 8:
            token_sets.append((heading, tokens))

    for i in range(len(token_sets)):
        h_i, t_i = token_sets[i]
        for j in range(i + 1, len(token_sets)):
            h_j, t_j = token_sets[j]
            union = t_i | t_j
            if not union:
                continue
            jaccard = len(t_i & t_j) / len(union)
            if jaccard >= similarity_threshold:
                warnings.append(
                    f"High content overlap ({jaccard:.0%}) between '{h_i}' and '{h_j}'."
                )
    return warnings


def flag_generic_content(
    sections: List[Dict[str, Any]],
    threshold: float = 0.25,
) -> List[Dict[str, Any]]:
    """Inspect sections for high filler density and return structured warnings.

    Args:
        sections: List of document section dictionaries.
        threshold: Filler score threshold (0.0-1.0) above which a section is flagged.

    Returns:
        List of warning dicts containing 'index', 'heading', 'filler_score', 'matched_phrases'.
    """
    flagged: List[Dict[str, Any]] = []
    for idx, sec in enumerate(sections):
        if not isinstance(sec, dict):
            continue
        heading = str(sec.get("heading") or f"Section {idx + 1}")
        combined = " ".join(
            [heading, str(sec.get("text") or "")]
            + [str(b) for b in (sec.get("bullets") or [])]
        )
        score = filler_score(combined)
        lowered = combined.lower()
        matched = [p for p in FILLER_PHRASES if p in lowered]
        if score >= threshold or len(matched) >= 2:
            flagged.append({
                "index": idx,
                "heading": heading,
                "filler_score": score,
                "matched_phrases": matched,
            })
    return flagged


def evaluate_document_quality(
    sections: List[Dict[str, Any]],
    filler_threshold: float = 0.25,
) -> Dict[str, Any]:
    """Run all quality gates (filler detection + section diversity) on document sections.

    Returns:
        Dict with 'passed' (bool), 'score' (0-100), 'filler_warnings', 'diversity_warnings',
        and 'flagged_indices'.
    """
    filler_warnings = flag_generic_content(sections, threshold=filler_threshold)
    diversity_warnings = check_section_diversity(sections)

    penalty = len(filler_warnings) * 20 + len(diversity_warnings) * 15
    quality_score = max(0, 100 - penalty)
    return {
        "passed": len(filler_warnings) == 0 and len(diversity_warnings) == 0,
        "score": quality_score,
        "filler_warnings": filler_warnings,
        "diversity_warnings": diversity_warnings,
        "flagged_indices": [w["index"] for w in filler_warnings],
    }
