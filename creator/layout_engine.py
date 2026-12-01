"""Content-Aware Layout Engine for JARVIS Document Creator.

Selects structural layout patterns per section based on content density,
presence of KPI metrics, tables, code blocks, callouts, and document type.
"""

from __future__ import annotations

from typing import Any, Dict, List


class LayoutEngine:
    """Decides how to visually arrange each section based on content and doc type."""

    SUPPORTED_LAYOUTS = (
        "metrics_hero",
        "data_focused",
        "code_focused",
        "callout_highlight",
        "multi_column",
        "narrative",
        "standard",
    )

    def select_layout(self, section: Dict[str, Any], doc_type: str = "business_report") -> str:
        """Select the best layout pattern for a single section.

        Args:
            section: Normalized section dictionary.
            doc_type: Canonical document type key.

        Returns:
            str: Layout pattern identifier.
        """
        explicit = section.get("layout")
        if explicit and str(explicit).strip().lower() in self.SUPPORTED_LAYOUTS:
            return str(explicit).strip().lower()

        has_metrics = bool(section.get("metrics") or section.get("bento_cards"))
        has_table = bool(section.get("table"))
        has_code = bool(section.get("code"))
        has_callout = bool(section.get("callout"))
        has_chart = bool(section.get("chart") or section.get("chart_path") or section.get("image_path"))
        text_len = len(str(section.get("text") or "").strip())
        bullets = section.get("bullets") or []
        bullet_count = len(bullets) if isinstance(bullets, (list, tuple)) else 0

        if has_metrics and bullet_count <= 3 and not has_table:
            return "metrics_hero"
        if has_code and not has_table:
            return "code_focused"
        if (has_table or has_chart) and text_len <= 420:
            return "data_focused"
        if has_callout and text_len <= 350 and bullet_count <= 3:
            return "callout_highlight"
        if bullet_count > 6 and all(len(str(b)) <= 120 for b in bullets):
            return "multi_column"
        if text_len > 450 and bullet_count == 0 and not has_table and not has_metrics:
            return "narrative"
        if doc_type in ("research_paper", "letter") and bullet_count == 0 and not has_metrics:
            return "narrative"
        return "standard"

    def plan_document_layouts(
        self,
        sections: List[Dict[str, Any]],
        doc_type: str = "business_report",
    ) -> List[Dict[str, Any]]:
        """Annotate a list of sections with resolved layout patterns.

        Preserves existing explicit 'layout' fields and avoids redundant copy.
        """
        planned: List[Dict[str, Any]] = []
        for sec in sections:
            if not isinstance(sec, dict):
                continue
            item = dict(sec)
            item["layout"] = self.select_layout(item, doc_type=doc_type)
            planned.append(item)
        return planned
