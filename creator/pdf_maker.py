"""Themed PDF Maker using ReportLab Platypus.

Generates publication-grade, layout-adaptive multi-page PDFs with:
- 5 cover page variants (executive, academic, minimal, editorial, showcase)
- Content-aware section layouts via LayoutEngine (metrics_hero, data_focused,
  multi_column, narrative, callout_highlight, code_focused, standard)
- Doc-type-aware typography & bundled TrueType font embedding (Georgia, Calibri,
  Arial, Consolas, JetBrains Mono, Noto Sans Devanagari)
- Rich content elements: callout boxes, syntax-formatted code blocks, citations,
  bento KPI grids, modern tables, and embedded charts
- Clean output without forced product branding by default (opt-in `branding=True`)
"""

from __future__ import annotations

import html
import logging
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    Image as RLImage,
    KeepTogether,
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from creator.chart_maker import generate_chart
from creator.doc_types import get_document_type_spec
from creator.layout_engine import LayoutEngine
from creator.themes import (
    THEMES,
    contains_devanagari,
    resolve_theme_and_typography,
)

logger = logging.getLogger(__name__)


class NumberedCanvas(canvas.Canvas):
    """Two-pass canvas to dynamically compute total page count and draw running footers."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: List[Dict[str, Any]] = []

    def showPage(self) -> None:
        """Capture page state and defer final drawing until save."""
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        """Draw running headers and footers on each captured page with total page count."""
        num_pages = len(self._saved_page_states)
        theme_cfg = getattr(self, "_theme_cfg", THEMES["clean_light"])
        doc_title = getattr(self, "_doc_title", "Document")

        text_hex = theme_cfg.get("subtitle_color", theme_cfg.get("text_color", "#64748B"))
        border_hex = theme_cfg.get("border_color", "#CBD5E1")
        footer_color = colors.HexColor(text_hex)
        line_color = colors.HexColor(border_hex)

        has_cover = getattr(self, "_has_cover_page", True)
        header_text = getattr(self, "_header_text", None)
        footer_text = getattr(self, "_footer_text", None)
        branding = getattr(self, "_branding", False)
        margin_pt = float(theme_cfg.get("spacing", {}).get("margin", 54))
        body_font = theme_cfg.get("body_font", "Helvetica")
        if contains_devanagari(header_text or "") or contains_devanagari(footer_text or "") or contains_devanagari(doc_title):
            footer_font = "Helvetica"
        else:
            footer_font = body_font if body_font in ("Helvetica", "Times-Roman") else "Helvetica"

        for state in self._saved_page_states:
            self.__dict__.update(state)
            page_num = self._pageNumber

            show_decorations = (page_num > 1) if has_cover else True
            if show_decorations:
                self.saveState()
                self.setFont(footer_font, 8.5)
                self.setFillColor(footer_color)
                self.setStrokeColor(line_color)
                self.setLineWidth(0.5)

                if header_text:
                    self.line(margin_pt, 792 - 42, 612 - margin_pt, 792 - 42)
                    self.drawString(margin_pt, 792 - 35, str(header_text)[:75])

                self.line(margin_pt, 42, 612 - margin_pt, 42)

                if footer_text:
                    self.drawString(margin_pt, 30, str(footer_text)[:68])
                else:
                    clean_title = doc_title[:52] + ("..." if len(doc_title) > 52 else "")
                    left_label = f"{clean_title} • Project JARVIS" if branding else clean_title
                    self.drawString(margin_pt, 30, left_label)

                page_str = f"Page {page_num} of {num_pages}"
                self.drawRightString(612 - margin_pt, 30, page_str)
                self.restoreState()

            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)


def _draw_page_background(
    canvas_obj: canvas.Canvas,
    doc: SimpleDocTemplate,
    theme_cfg: Dict[str, Any],
    is_cover: bool,
    cover_variant: str = "executive",
) -> None:
    """Draw full-page background color and variant-specific cover accents."""
    canvas_obj.saveState()
    bg_hex = theme_cfg.get("bg_color", "#FFFFFF")
    page_w, page_h = doc.pagesize

    canvas_obj.setFillColor(colors.HexColor(bg_hex))
    canvas_obj.rect(0, 0, page_w, page_h, fill=1, stroke=0)

    if is_cover:
        prim_hex = theme_cfg.get("cover_stripe_color", theme_cfg.get("primary_color", "#1E40AF"))
        sec_hex = theme_cfg.get("secondary_color", "#3B82F6")
        if cover_variant == "showcase":
            canvas_obj.setFillColor(colors.HexColor(prim_hex))
            canvas_obj.rect(0, page_h - 260, page_w, 260, fill=1, stroke=0)
            canvas_obj.setFillColor(colors.HexColor(sec_hex))
            canvas_obj.rect(0, page_h - 266, page_w, 6, fill=1, stroke=0)
        elif cover_variant == "executive":
            canvas_obj.setFillColor(colors.HexColor(prim_hex))
            canvas_obj.rect(0, page_h - 18, page_w, 18, fill=1, stroke=0)
            canvas_obj.setFillColor(colors.HexColor(sec_hex))
            canvas_obj.rect(0, page_h - 22, page_w, 4, fill=1, stroke=0)
        elif cover_variant == "academic":
            canvas_obj.setFillColor(colors.HexColor(prim_hex))
            canvas_obj.rect(0, page_h - 6, page_w, 6, fill=1, stroke=0)
        # minimal & editorial keep clean unobstructed paper

    canvas_obj.restoreState()


def _sanitize_filename(name: str) -> str:
    """Sanitize title to produce a safe filesystem filename."""
    clean = re.sub(r'[\\/*?:"<>|]', "", name)
    clean = clean.strip().replace(" ", "_").lower()
    return clean[:50] or "document"


def _split_paragraphs(text: str) -> List[str]:
    """Split multi-paragraph text cleanly while preserving single line breaks."""
    raw = str(text or "").strip()
    if not raw:
        return []
    blocks = [b.strip() for b in re.split(r"\n\s*\n", raw) if b.strip()]
    return blocks or [raw]


def _clean_math_notation(text: str) -> str:
    """Convert common inline LaTeX syntax to clean Unicode mathematical notation."""
    s = str(text or "")
    for pat, rep in (
        (r"\\subseteq", "⊆"),
        (r"\\subset", "⊂"),
        (r"\\in\b", "∈"),
        (r"\\times", "×"),
        (r"\\cdot", "·"),
        (r"\\leq", "≤"),
        (r"\\geq", "≥"),
        (r"\\neq", "≠"),
        (r"\\approx", "≈"),
        (r"\\{", "{"),
        (r"\\}", "}"),
    ):
        s = re.sub(pat, rep, s)
    return s.replace("\\(", "").replace("\\)", "")


def _format_inline_markdown(text: str, code_font: str = "Courier") -> str:
    """Convert inline markdown (`code`, **bold**, *italic*) to safe ReportLab markup."""
    s = _clean_math_notation(text)
    # Preserve simple intentional ReportLab tags / entities from callers (e.g., templates)
    placeholders: Dict[str, str] = {}
    for idx, pat in enumerate(
        (r"</?(?:b|i|u|br/?)>", r"&(?:bull|nbsp|ndash|mdash|amp|lt|gt);")
    ):
        def _store(m: re.Match[str], p_idx: int = idx) -> str:
            key = f"\x00TAG{p_idx}_{len(placeholders)}\x00"
            placeholders[key] = m.group(0)
            return key
        s = re.sub(pat, _store, s, flags=re.IGNORECASE)

    s = html.escape(s, quote=False)
    s = re.sub(r"`([^`]+)`", lambda m: f'<font name="{code_font}">{m.group(1)}</font>', s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", s)

    for key, orig in placeholders.items():
        s = s.replace(key, orig)
    return s


def _pick_font(text: str, default_font: str, dev_font: str, dev_registered: bool) -> str:
    """Select Devanagari font when needed, otherwise use the theme/preset font."""
    if dev_registered and contains_devanagari(text):
        return dev_font
    return default_font


def _build_bento_grid(
    metrics: List[Dict[str, Any]],
    theme_cfg: Dict[str, Any],
    body_font: str,
    head_font: str,
    usable_width: float = 492.0,
    hero: bool = False,
) -> Table:
    """Construct a 2-column Bento Grid metric callout panel."""
    bento_cfg = theme_cfg.get("bento", {})
    card_bg = colors.HexColor(bento_cfg.get("card_bg", theme_cfg.get("card_bg", "#F8FAFC")))
    border_col = colors.HexColor(bento_cfg.get("border_color", theme_cfg.get("primary_color", "#1E40AF")))
    metric_col = colors.HexColor(bento_cfg.get("metric_color", theme_cfg.get("primary_color", "#1E40AF")))
    label_col = colors.HexColor(bento_cfg.get("label_color", theme_cfg.get("subtitle_color", "#64748B")))

    val_size = 22 if hero else 19
    metric_style = ParagraphStyle(
        name="BentoMetric",
        fontName=head_font,
        fontSize=val_size,
        leading=val_size + 5,
        textColor=metric_col,
        alignment=0,
    )
    label_style = ParagraphStyle(
        name="BentoLabel",
        fontName=body_font,
        fontSize=9.5,
        leading=13,
        textColor=label_col,
        alignment=0,
    )

    card_cells = []
    for item in metrics:
        if isinstance(item, dict):
            val = str(item.get("value", item.get("val", "")))
            lbl = str(item.get("label", item.get("title", item.get("key", "Metric"))))
        else:
            val = str(item)
            lbl = "Metric"

        c_val_font = theme_cfg.get("devanagari_bold_font", head_font) if contains_devanagari(val) else head_font
        c_lbl_font = theme_cfg.get("devanagari_font", body_font) if contains_devanagari(lbl) else body_font

        v_style = ParagraphStyle("BMVal", parent=metric_style, fontName=c_val_font)
        l_style = ParagraphStyle("BMLbl", parent=label_style, fontName=c_lbl_font)

        card_cells.append([
            Paragraph(f"<b>{val}</b>", v_style),
            Spacer(1, 3),
            Paragraph(lbl, l_style),
        ])

    grid_rows: List[List[Any]] = []
    for i in range(0, len(card_cells), 2):
        row = [card_cells[i]]
        if i + 1 < len(card_cells):
            row.append(card_cells[i + 1])
        else:
            row.append("")
        grid_rows.append(row)

    col_w = usable_width / 2.0
    table = Table(grid_rows, colWidths=[col_w, col_w])
    table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), card_bg),
            ("BOX", (0, 0), (-1, -1), 1.2, border_col),
            ("INNERGRID", (0, 0), (-1, -1), 0.75, colors.HexColor(theme_cfg.get("border_color", "#CBD5E1"))),
            ("TOPPADDING", (0, 0), (-1, -1), 12 if hero else 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 12 if hero else 10),
            ("LEFTPADDING", (0, 0), (-1, -1), 12),
            ("RIGHTPADDING", (0, 0), (-1, -1), 12),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ])
    )
    return table


def _build_callout_box(
    callout: Any,
    theme_cfg: Dict[str, Any],
    body_font: str,
    head_font: str,
    usable_width: float,
    dev_registered: bool,
) -> Table:
    """Build a styled left-accent callout box for info, warning, tip, or example notes."""
    if isinstance(callout, dict):
        c_type = str(callout.get("type", "info")).strip().lower()
        c_title = str(callout.get("title") or c_type.upper()).strip()
        c_text = str(callout.get("text") or "").strip()
    else:
        c_type = "info"
        c_title = "NOTE"
        c_text = str(callout).strip()

    accent_map = {
        "warning": "#D97706",
        "tip": theme_cfg.get("accent_color", "#0D9488"),
        "example": theme_cfg.get("secondary_color", "#3B82F6"),
        "info": theme_cfg.get("primary_color", "#1E40AF"),
    }
    stripe_col = colors.HexColor(accent_map.get(c_type, theme_cfg.get("primary_color", "#1E40AF")))
    bg_col = colors.HexColor(theme_cfg.get("card_bg", "#F8FAFC"))
    border_col = colors.HexColor(theme_cfg.get("border_color", "#CBD5E1"))
    text_col = colors.HexColor(theme_cfg.get("text_color", "#1E293B"))

    t_font = _pick_font(c_title, head_font, theme_cfg.get("devanagari_bold_font", head_font), dev_registered)
    b_font = _pick_font(c_text, body_font, theme_cfg.get("devanagari_font", body_font), dev_registered)

    title_p = Paragraph(
        f"<b>{html.escape(c_title)}</b>",
        ParagraphStyle("CalloutTitle", fontName=t_font, fontSize=10, leading=13, textColor=stripe_col),
    )
    body_p = Paragraph(
        html.escape(c_text).replace("\n", "<br/>"),
        ParagraphStyle("CalloutBody", fontName=b_font, fontSize=10, leading=14, textColor=text_col),
    )

    tbl = Table([[title_p], [body_p]], colWidths=[usable_width])
    tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), bg_col),
            ("LINEBEFORE", (0, 0), (0, -1), 3.5, stripe_col),
            ("BOX", (0, 0), (-1, -1), 0.5, border_col),
            ("TOPPADDING", (0, 0), (-1, 0), 8),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
            ("TOPPADDING", (0, 1), (-1, 1), 2),
            ("BOTTOMPADDING", (0, 1), (-1, 1), 8),
            ("LEFTPADDING", (0, 0), (-1, -1), 12),
            ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ])
    )
    return tbl


def _build_code_box(
    code_obj: Any,
    theme_cfg: Dict[str, Any],
    usable_width: float,
) -> Table:
    """Build a shaded monospace code block."""
    if isinstance(code_obj, dict):
        lang = str(code_obj.get("language") or "code").strip()
        content = str(code_obj.get("content") or "").rstrip()
    else:
        lang = "code"
        content = str(code_obj or "").rstrip()

    code_font = theme_cfg.get("code_font", "Courier")
    bg_col = colors.HexColor(theme_cfg.get("card_bg", "#F8FAFC"))
    border_col = colors.HexColor(theme_cfg.get("border_color", "#CBD5E1"))
    text_col = colors.HexColor(theme_cfg.get("text_color", "#1E293B"))
    sub_col = colors.HexColor(theme_cfg.get("subtitle_color", "#64748B"))

    lang_p = Paragraph(
        f"<b>{html.escape(lang.upper())}</b>",
        ParagraphStyle("CodeLang", fontName=theme_cfg.get("heading_font", "Helvetica-Bold"), fontSize=8, leading=10, textColor=sub_col),
    )
    code_style = ParagraphStyle(
        "CodePre",
        fontName=code_font,
        fontSize=8.5,
        leading=11.5,
        textColor=text_col,
    )
    pre = Preformatted(content, code_style)

    tbl = Table([[lang_p], [pre]], colWidths=[usable_width])
    tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), bg_col),
            ("BOX", (0, 0), (-1, -1), 0.75, border_col),
            ("LINEBELOW", (0, 0), (-1, 0), 0.5, border_col),
            ("TOPPADDING", (0, 0), (-1, 0), 5),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 4),
            ("TOPPADDING", (0, 1), (-1, 1), 7),
            ("BOTTOMPADDING", (0, 1), (-1, 1), 8),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ])
    )
    return tbl


def make_pdf(
    title: str,
    sections: List[Dict[str, Any]],
    theme: Any = "clean_light",
    out_dir: str = "workspace",
    subtitle: Optional[str] = None,
    auto_open: bool = True,
    cover_page: bool = True,
    header_text: Optional[str] = None,
    footer_text: Optional[str] = None,
    author: Optional[str] = None,
    doc_type: Optional[str] = None,
    cover_variant: Optional[str] = None,
    branding: bool = False,
) -> str:
    """Build a themed, layout-adaptive PDF document using ReportLab Platypus."""
    try:
        theme_cfg = resolve_theme_and_typography(theme, doc_type=doc_type)
        dev_registered = "NotoSansDevanagari" in (
            theme_cfg.get("devanagari_font", ""),
            "NotoSansDevanagari",
        )
        # Ensure fonts registered
        from creator.themes import register_devanagari_fonts
        dev_registered = register_devanagari_fonts()

        doc_spec = get_document_type_spec(doc_type)
        effective_cover_variant = (cover_variant or doc_spec.get("cover_variant") or "executive").strip().lower()

        clean_author = (author or "").strip()
        if branding and not clean_author:
            clean_author = "Project JARVIS"

        norm_dir_lower = str(out_dir).replace("\\", "/").strip("/").lower()
        out_parts = Path(str(out_dir)).parts
        if ".." not in out_parts and (norm_dir_lower in ("desktop", "~/desktop")):
            target_dir = Path.home() / "Desktop"
        elif ".." not in out_parts and norm_dir_lower.startswith("desktop/"):
            target_dir = Path.home().joinpath("Desktop", *out_parts[1:])
        else:
            target_dir = Path(out_dir)
        target_dir.mkdir(parents=True, exist_ok=True)

        safe_name = _sanitize_filename(title)
        out_path = target_dir / f"{safe_name}_{theme_cfg['name']}.pdf"

        margin_pt = float(theme_cfg["spacing"]["margin"])
        usable_width = 612.0 - (2.0 * margin_pt)

        doc = SimpleDocTemplate(
            str(out_path),
            pagesize=letter,
            leftMargin=margin_pt,
            rightMargin=margin_pt,
            topMargin=margin_pt,
            bottomMargin=margin_pt + 14,
        )

        styles = getSampleStyleSheet()
        primary_col = colors.HexColor(theme_cfg["primary_color"])
        secondary_col = colors.HexColor(theme_cfg["secondary_color"])
        text_col = colors.HexColor(theme_cfg["text_color"])
        card_bg_col = colors.HexColor(theme_cfg["card_bg"])
        border_col = colors.HexColor(theme_cfg["border_color"])
        sub_col = colors.HexColor(theme_cfg.get("subtitle_color", "#64748B"))

        is_title_dev = contains_devanagari(title)
        head_font = (
            theme_cfg.get("devanagari_bold_font", "NotoSansDevanagari-Bold")
            if (is_title_dev and dev_registered)
            else theme_cfg.get("heading_font", "Helvetica-Bold")
        )
        body_font = (
            theme_cfg.get("devanagari_font", "NotoSansDevanagari")
            if (is_title_dev and dev_registered)
            else theme_cfg.get("body_font", "Helvetica")
        )
        dev_font = theme_cfg.get("devanagari_font", "NotoSansDevanagari")
        dev_bold = theme_cfg.get("devanagari_bold_font", "NotoSansDevanagari-Bold")

        spacing_cfg = theme_cfg["spacing"]
        cover_title_style = ParagraphStyle(
            name="CoverTitle",
            parent=styles["Title"],
            fontName=head_font,
            fontSize=spacing_cfg["title_size"],
            leading=spacing_cfg["title_size"] + 7,
            textColor=colors.white if effective_cover_variant == "showcase" else primary_col,
            alignment=1 if effective_cover_variant == "academic" else 0,
            spaceAfter=10,
        )

        cover_sub_style = ParagraphStyle(
            name="CoverSubtitle",
            parent=styles["Normal"],
            fontName=body_font,
            fontSize=12.5,
            leading=17,
            textColor=colors.HexColor("#E2E8F0") if effective_cover_variant == "showcase" else sub_col,
            alignment=1 if effective_cover_variant == "academic" else 0,
            spaceAfter=24,
        )

        heading_style = ParagraphStyle(
            name="SectionHeading",
            parent=styles["Heading1"],
            fontName=head_font,
            fontSize=spacing_cfg["heading_size"],
            leading=spacing_cfg["heading_size"] + 6,
            textColor=primary_col,
            spaceBefore=14,
            spaceAfter=6,
            keepWithNext=True,
        )

        body_style = ParagraphStyle(
            name="SectionBody",
            parent=styles["Normal"],
            fontName=body_font,
            fontSize=spacing_cfg["body_size"],
            leading=spacing_cfg["line_spacing"],
            textColor=text_col,
            spaceAfter=spacing_cfg.get("paragraph_space", 8),
        )

        bullet_style = ParagraphStyle(
            name="SectionBullet",
            parent=styles["Normal"],
            fontName=body_font,
            fontSize=spacing_cfg["bullet_size"],
            leading=spacing_cfg["bullet_size"] + 4.5,
            textColor=text_col,
            leftIndent=14,
            firstLineIndent=-9,
            spaceAfter=3.5,
        )

        table_cell_style = ParagraphStyle(
            name="TableCell",
            parent=styles["Normal"],
            fontName=body_font,
            fontSize=9.5,
            leading=13,
            textColor=text_col,
        )

        table_header_style = ParagraphStyle(
            name="TableHeaderCell",
            parent=styles["Normal"],
            fontName=head_font,
            fontSize=10,
            leading=13.5,
            textColor=colors.HexColor(theme_cfg["table_header_text"]),
        )

        meta_label_style = ParagraphStyle(
            name="MetaLabel",
            parent=styles["Normal"],
            fontName=head_font,
            fontSize=8.5,
            leading=12,
            textColor=sub_col,
        )
        meta_value_style = ParagraphStyle(
            name="MetaVal",
            parent=styles["Normal"],
            fontName=body_font,
            fontSize=9.5,
            leading=13,
            textColor=text_col,
        )

        story: List[Any] = []

        # -------------------------------------------------------------
        # 1. Cover Page Variants (Optional)
        # -------------------------------------------------------------
        if cover_page:
            if effective_cover_variant == "academic":
                story.append(Spacer(1, 120))
                story.append(Paragraph(title, cover_title_style))
                if subtitle:
                    sf = _pick_font(subtitle, body_font, dev_font, dev_registered)
                    story.append(Paragraph(subtitle, ParagraphStyle("AcSub", parent=cover_sub_style, fontName=sf)))
                if clean_author:
                    story.append(Spacer(1, 14))
                    story.append(Paragraph(
                        clean_author,
                        ParagraphStyle("AcAuth", fontName=head_font, fontSize=11.5, leading=15, textColor=text_col, alignment=1),
                    ))
                story.append(Spacer(1, 24))
                story.append(HRFlowable(width="45%", thickness=1.5, color=primary_col, hAlign="CENTER", spaceBefore=8, spaceAfter=20))
                story.append(PageBreak())

            elif effective_cover_variant == "minimal":
                story.append(Spacer(1, 80))
                story.append(Paragraph(title, cover_title_style))
                if subtitle:
                    sf = _pick_font(subtitle, body_font, dev_font, dev_registered)
                    story.append(Paragraph(subtitle, ParagraphStyle("MinSub", parent=cover_sub_style, fontName=sf)))
                if clean_author:
                    story.append(Paragraph(clean_author, ParagraphStyle("MinAuth", fontName=body_font, fontSize=10.5, leading=14, textColor=sub_col, spaceAfter=12)))
                story.append(HRFlowable(width="100%", thickness=1.0, color=border_col, spaceBefore=6, spaceAfter=20))
                story.append(PageBreak())

            elif effective_cover_variant == "editorial":
                story.append(Spacer(1, 95))
                if clean_author:
                    story.append(Paragraph(
                        clean_author.upper(),
                        ParagraphStyle("EdBy", fontName=head_font, fontSize=9.5, leading=13, textColor=secondary_col, spaceAfter=10),
                    ))
                story.append(Paragraph(title, cover_title_style))
                if subtitle:
                    sf = _pick_font(subtitle, body_font, dev_font, dev_registered)
                    story.append(Paragraph(subtitle, ParagraphStyle("EdSub", parent=cover_sub_style, fontName=sf)))
                story.append(HRFlowable(width="30%", thickness=2.5, color=primary_col, hAlign="LEFT", spaceBefore=6, spaceAfter=24))
                story.append(PageBreak())

            elif effective_cover_variant == "showcase":
                story.append(Spacer(1, 35))
                story.append(Paragraph(title, cover_title_style))
                if subtitle:
                    sf = _pick_font(subtitle, body_font, dev_font, dev_registered)
                    story.append(Paragraph(subtitle, ParagraphStyle("ShSub", parent=cover_sub_style, fontName=sf)))
                story.append(Spacer(1, 130))
                if clean_author:
                    story.append(Paragraph(
                        f"Prepared by {clean_author}",
                        ParagraphStyle("ShAuth", fontName=body_font, fontSize=11, leading=15, textColor=text_col),
                    ))
                story.append(PageBreak())

            else:  # "executive"
                story.append(Spacer(1, 85))
                story.append(Paragraph(title, cover_title_style))
                if subtitle:
                    sf = _pick_font(subtitle, body_font, dev_font, dev_registered)
                    story.append(Paragraph(subtitle, ParagraphStyle("ExecSub", parent=cover_sub_style, fontName=sf)))

                story.append(HRFlowable(width="100%", thickness=2.5, color=secondary_col, spaceBefore=4, spaceAfter=28))

                if clean_author:
                    meta_table_data = [[
                        Paragraph("<b>FORMAT:</b>", meta_label_style),
                        Paragraph("Generated PDF", meta_value_style),
                        Paragraph("<b>AUTHOR:</b>", meta_label_style),
                        Paragraph(clean_author, meta_value_style),
                    ]]
                else:
                    style_label = theme_cfg["name"].replace("_", " ").title()
                    second_lbl = "<b>STYLE:</b>" if theme_cfg.get("name") != "clean_light" else "<b>SECTIONS:</b>"
                    second_val = style_label if theme_cfg.get("name") != "clean_light" else f"{len(sections)} Sections"
                    meta_table_data = [[
                        Paragraph("<b>FORMAT:</b>", meta_label_style),
                        Paragraph("Generated PDF", meta_value_style),
                        Paragraph(second_lbl, meta_label_style),
                        Paragraph(second_val, meta_value_style),
                    ]]

                col_w = [75, usable_width * 0.34, 65, usable_width - 140 - usable_width * 0.34]
                meta_table = Table(meta_table_data, colWidths=col_w)
                meta_table.setStyle(
                    TableStyle([
                        ("BACKGROUND", (0, 0), (-1, -1), card_bg_col),
                        ("BOX", (0, 0), (-1, -1), 1.0, border_col),
                        ("INNERGRID", (0, 0), (-1, -1), 0.5, border_col),
                        ("TOPPADDING", (0, 0), (-1, -1), 9),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
                        ("LEFTPADDING", (0, 0), (-1, -1), 11),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 11),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ])
                )
                story.append(meta_table)
                story.append(Spacer(1, 28))

                # Compact chapter preview on cover page so cover feels rich & balanced
                preview_headings = [
                    str(s.get("heading")).strip()
                    for s in sections
                    if isinstance(s, dict) and s.get("heading")
                ][:8]
                if preview_headings:
                    story.append(Paragraph("<b>IN THIS DOCUMENT</b>", meta_label_style))
                    story.append(Spacer(1, 6))
                    for p_idx, p_h in enumerate(preview_headings, start=1):
                        pf = _pick_font(p_h, body_font, dev_font, dev_registered)
                        story.append(Paragraph(f"{p_idx}.  {html.escape(p_h)}", ParagraphStyle("CovToc", parent=bullet_style, fontName=pf, leftIndent=6, firstLineIndent=0, textColor=sub_col, spaceAfter=3)))

                story.append(Spacer(1, 24))
                story.append(HRFlowable(width="100%", thickness=0.75, color=border_col, spaceBefore=6, spaceAfter=10))
                story.append(PageBreak())

            # Dedicated Table of Contents page across all cover variants when 6+ sections exist
            all_headings = [
                str(s.get("heading")).strip()
                for s in sections
                if isinstance(s, dict) and s.get("heading")
            ]
            if len(all_headings) >= 6:
                story.append(Paragraph("Table of Contents", heading_style))
                story.append(HRFlowable(width="100%", thickness=0.8, color=secondary_col, spaceBefore=2, spaceAfter=10))
                for t_idx, t_h in enumerate(all_headings, start=1):
                    tf = _pick_font(t_h, body_font, dev_font, dev_registered)
                    story.append(
                        Paragraph(
                            f"<b>{t_idx}.</b> &nbsp; {html.escape(t_h)}",
                            ParagraphStyle("FullTocItem", parent=body_style, fontName=tf, spaceAfter=4, fontSize=10.5, leading=14),
                        )
                    )
                story.append(PageBreak())
        else:
            story.append(Spacer(1, 6))
            story.append(Paragraph(title, cover_title_style))
            if subtitle:
                sf = _pick_font(subtitle, body_font, dev_font, dev_registered)
                story.append(Paragraph(subtitle, ParagraphStyle("InlineSub", parent=cover_sub_style, fontName=sf, spaceAfter=10)))
            story.append(HRFlowable(width="100%", thickness=1.5, color=secondary_col, spaceBefore=2, spaceAfter=14))

        # -------------------------------------------------------------
        # 2. Layout-Aware Content Sections
        # -------------------------------------------------------------
        layout_engine = LayoutEngine()
        planned_sections = layout_engine.plan_document_layouts(sections, doc_type=doc_type or "business_report")

        for idx, sec in enumerate(planned_sections):
            layout = sec.get("layout", "standard")
            heading = sec.get("heading")
            sec_flowables: List[Any] = []
            if heading:
                h_font = _pick_font(heading, head_font, dev_bold, dev_registered)
                cur_h_style = ParagraphStyle("SecH", parent=heading_style, fontName=h_font)
                sec_flowables.append(Paragraph(heading, cur_h_style))
                sec_flowables.append(HRFlowable(width="100%", thickness=0.6, color=secondary_col, spaceBefore=1, spaceAfter=7))

            def _emit_prose() -> None:
                body_text = sec.get("text")
                if not body_text:
                    return
                code_font = theme_cfg.get("code_font", "Courier")
                for para_block in _split_paragraphs(body_text):
                    b_font = _pick_font(para_block, body_font, dev_font, dev_registered)
                    cur_b_style = ParagraphStyle("SecB", parent=body_style, fontName=b_font)
                    formatted = _format_inline_markdown(para_block, code_font=code_font).replace("\n", "<br/>")
                    sec_flowables.append(Paragraph(formatted, cur_b_style))

            def _emit_metrics(hero: bool = False) -> None:
                metrics = sec.get("metrics") or sec.get("bento_cards")
                if metrics and isinstance(metrics, list):
                    sec_flowables.append(Spacer(1, 4))
                    bento_tbl = _build_bento_grid(
                        metrics,
                        theme_cfg,
                        body_font,
                        head_font,
                        usable_width=usable_width,
                        hero=hero,
                    )
                    sec_flowables.append(bento_tbl)
                    sec_flowables.append(Spacer(1, 8))

            def _emit_bullets(two_col: bool = False) -> None:
                bullets = sec.get("bullets", [])
                if isinstance(bullets, str):
                    bullets = [b.strip("-*• 0123456789.") for b in bullets.splitlines() if b.strip()]
                if not bullets or not isinstance(bullets, (list, tuple)):
                    return

                code_font = theme_cfg.get("code_font", "Courier")
                if two_col and len(bullets) >= 4:
                    cell_items: List[Paragraph] = []
                    for bullet in bullets:
                        b_str = str(bullet)
                        b_font = _pick_font(b_str, body_font, dev_font, dev_registered)
                        c_style = ParagraphStyle("ColBl", parent=bullet_style, fontName=b_font, leftIndent=8, firstLineIndent=-8, spaceAfter=2)
                        cell_items.append(Paragraph(f"&bull;&nbsp;{_format_inline_markdown(b_str, code_font=code_font)}", c_style))
                    rows: List[List[Any]] = []
                    for i in range(0, len(cell_items), 2):
                        rows.append([cell_items[i], cell_items[i + 1] if i + 1 < len(cell_items) else ""])
                    col_w = usable_width / 2.0
                    b_tbl = Table(rows, colWidths=[col_w, col_w])
                    b_tbl.setStyle(
                        TableStyle([
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("TOPPADDING", (0, 0), (-1, -1), 3),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                            ("LEFTPADDING", (0, 0), (-1, -1), 4),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                            ("LINEBEFORE", (1, 0), (1, -1), 0.4, border_col),
                        ])
                    )
                    sec_flowables.append(b_tbl)
                    sec_flowables.append(Spacer(1, 8))
                else:
                    for bullet in bullets:
                        bullet_str = str(bullet)
                        b_font = _pick_font(bullet_str, body_font, dev_font, dev_registered)
                        cur_bl_style = ParagraphStyle("SecBl", parent=bullet_style, fontName=b_font)
                        sec_flowables.append(Paragraph(f"&bull; &nbsp; {_format_inline_markdown(bullet_str, code_font=code_font)}", cur_bl_style))
                    sec_flowables.append(Spacer(1, 6))

            def _emit_table() -> None:
                table_data = sec.get("table")
                if not table_data or not isinstance(table_data, (list, tuple)):
                    return
                flowable_table_data = []
                for row_idx, row in enumerate(table_data):
                    styled_row = []
                    row_cells = row if isinstance(row, (list, tuple)) else [row]
                    for cell in row_cells:
                        c_str = str(cell)
                        if row_idx == 0:
                            h_cell_font = _pick_font(c_str, head_font, dev_bold, dev_registered)
                            c_style = ParagraphStyle("THC", parent=table_header_style, fontName=h_cell_font)
                            styled_row.append(Paragraph(c_str, c_style))
                        else:
                            c_font = _pick_font(c_str, body_font, dev_font, dev_registered)
                            c_style = ParagraphStyle("TDC", parent=table_cell_style, fontName=c_font)
                            styled_row.append(Paragraph(c_str, c_style))
                    if styled_row:
                        flowable_table_data.append(styled_row)

                if not flowable_table_data:
                    return
                num_cols = max(len(r) for r in flowable_table_data)
                col_widths = [usable_width / max(num_cols, 1)] * num_cols
                tbl = Table(flowable_table_data, colWidths=col_widths)
                tbl.setStyle(
                    TableStyle([
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(theme_cfg["table_header_bg"])),
                        ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
                        ("TOPPADDING", (0, 0), (-1, 0), 6),
                        ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor(theme_cfg["card_bg"]), colors.HexColor(theme_cfg["table_row_alt"])]),
                        ("INNERGRID", (0, 0), (-1, -1), 0.5, border_col),
                        ("BOX", (0, 0), (-1, -1), 0.9, border_col),
                        ("TOPPADDING", (0, 1), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 1), (-1, -1), 5),
                        ("LEFTPADDING", (0, 0), (-1, -1), 8),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ])
                )
                sec_flowables.append(Spacer(1, 6))
                sec_flowables.append(tbl)
                sec_flowables.append(Spacer(1, 10))

            def _emit_chart() -> None:
                chart_cfg = sec.get("chart")
                chart_path = sec.get("chart_path") or sec.get("image_path")
                if chart_cfg and isinstance(chart_cfg, dict):
                    try:
                        if "labels" in chart_cfg and "values" in chart_cfg:
                            from creator.charts import make_chart
                            c_kind = chart_cfg.get("kind", chart_cfg.get("type", "bar"))
                            c_labels = chart_cfg.get("labels", [])
                            c_values = chart_cfg.get("values", [])
                            c_title = chart_cfg.get("title", f"{heading or 'Chart'}")
                            chart_path = make_chart(
                                kind=c_kind,
                                labels=c_labels,
                                values=c_values,
                                title=c_title,
                                theme=theme_cfg["name"],
                                out_dir=out_dir,
                            )
                        else:
                            c_type = chart_cfg.get("type", chart_cfg.get("kind", "bar"))
                            c_data = chart_cfg.get("data", {})
                            c_title = chart_cfg.get("title", f"{heading or 'Chart'}")
                            chart_path = generate_chart(
                                chart_type=c_type,
                                data=c_data,
                                title=c_title,
                                theme=theme_cfg["name"],
                                out_dir=out_dir,
                            )
                    except Exception as _c_err:
                        logger.warning("Failed to render section chart in make_pdf: %s", _c_err)
                        chart_path = None
                elif chart_cfg and isinstance(chart_cfg, str) and os.path.exists(chart_cfg):
                    chart_path = chart_cfg

                if chart_path and os.path.exists(chart_path):
                    try:
                        c_img = RLImage(chart_path, width=min(440, usable_width), height=230)
                        c_img.hAlign = "CENTER"
                        sec_flowables.append(Spacer(1, 6))
                        sec_flowables.append(c_img)
                        sec_flowables.append(Spacer(1, 10))
                    except Exception:
                        pass

            def _emit_callout() -> None:
                callout_obj = sec.get("callout")
                if callout_obj:
                    sec_flowables.append(Spacer(1, 4))
                    sec_flowables.append(_build_callout_box(callout_obj, theme_cfg, body_font, head_font, usable_width, dev_registered))
                    sec_flowables.append(Spacer(1, 8))

            def _emit_code() -> None:
                code_obj = sec.get("code")
                if code_obj:
                    sec_flowables.append(Spacer(1, 4))
                    sec_flowables.append(_build_code_box(code_obj, theme_cfg, usable_width))
                    sec_flowables.append(Spacer(1, 8))

            def _emit_citations() -> None:
                citations = sec.get("citations")
                if citations and isinstance(citations, list):
                    cit_style = ParagraphStyle(
                        name="CitNote",
                        fontName=body_font,
                        fontSize=8.5,
                        leading=12,
                        textColor=sub_col,
                        spaceAfter=2,
                    )
                    sec_flowables.append(Spacer(1, 4))
                    for c_idx, cit in enumerate(citations, start=1):
                        if isinstance(cit, dict):
                            cid = cit.get("id", c_idx)
                            ctext = str(cit.get("text", "")).strip()
                            curl = str(cit.get("url", "")).strip()
                            line = f"[{cid}] {html.escape(ctext)}" + (f" — {html.escape(curl)}" if curl else "")
                        else:
                            line = f"[{c_idx}] {html.escape(str(cit))}"
                        c_font = _pick_font(line, body_font, dev_font, dev_registered)
                        sec_flowables.append(Paragraph(line, ParagraphStyle("CitItem", parent=cit_style, fontName=c_font)))
                    sec_flowables.append(Spacer(1, 4))

            # Render elements in layout-specific order
            if layout == "metrics_hero":
                _emit_metrics(hero=True)
                _emit_prose()
                _emit_bullets()
                _emit_callout()
                _emit_code()
                _emit_table()
                _emit_chart()
            elif layout == "data_focused":
                _emit_prose()
                _emit_table()
                _emit_chart()
                _emit_metrics()
                _emit_bullets()
                _emit_callout()
                _emit_code()
            elif layout == "code_focused":
                _emit_prose()
                _emit_code()
                _emit_callout()
                _emit_bullets()
                _emit_metrics()
                _emit_table()
                _emit_chart()
            elif layout == "callout_highlight":
                _emit_callout()
                _emit_prose()
                _emit_bullets()
                _emit_metrics()
                _emit_table()
                _emit_chart()
                _emit_code()
            elif layout == "multi_column":
                _emit_prose()
                _emit_bullets(two_col=True)
                _emit_metrics()
                _emit_callout()
                _emit_code()
                _emit_table()
                _emit_chart()
            else:  # standard or narrative
                _emit_prose()
                _emit_metrics()
                _emit_bullets()
                _emit_callout()
                _emit_code()
                _emit_table()
                _emit_chart()

            _emit_citations()

            # Keep heading + horizontal rule + lead content block together to prevent orphaned headings
            if heading and len(sec_flowables) >= 3:
                head_group = sec_flowables[:3]
                tail_group = sec_flowables[3:]
                # If the next flowable right after HR is Spacer, include the following block too
                if len(sec_flowables) >= 4 and isinstance(sec_flowables[2], Spacer):
                    head_group = sec_flowables[:4]
                    tail_group = sec_flowables[4:]
                story.append(KeepTogether(head_group))
                story.extend(tail_group)
            else:
                story.extend(sec_flowables)

            if sec.get("page_break_after") and idx < len(planned_sections) - 1:
                story.append(PageBreak())
            else:
                story.append(Spacer(1, 8))

        def on_first(canv: canvas.Canvas, d: SimpleDocTemplate) -> None:
            _draw_page_background(canv, d, theme_cfg, is_cover=cover_page, cover_variant=effective_cover_variant)

        def on_later(canv: canvas.Canvas, d: SimpleDocTemplate) -> None:
            _draw_page_background(canv, d, theme_cfg, is_cover=False, cover_variant=effective_cover_variant)

        doc.build(
            story,
            onFirstPage=on_first,
            onLaterPages=on_later,
            canvasmaker=lambda *args, **kwargs: _init_canvas(
                args,
                kwargs,
                theme_cfg=theme_cfg,
                doc_title=title,
                cover_page=cover_page,
                header_text=header_text,
                footer_text=footer_text,
                author=clean_author,
                branding=branding,
            ),
        )

        resolved_path = str(out_path.resolve())

        if auto_open:
            try:
                if hasattr(os, "startfile"):
                    os.startfile(resolved_path)
            except Exception:
                pass

        return resolved_path

    except Exception as exc:
        raise RuntimeError(f"make_pdf failed for '{title}': {exc}") from exc


def _init_canvas(
    args: tuple,
    kwargs: dict,
    theme_cfg: dict,
    doc_title: str,
    cover_page: bool = True,
    header_text: Optional[str] = None,
    footer_text: Optional[str] = None,
    author: Optional[str] = None,
    branding: bool = False,
) -> NumberedCanvas:
    """Helper to initialize NumberedCanvas with document parameters."""
    canv = NumberedCanvas(*args, **kwargs)
    setattr(canv, "_theme_cfg", theme_cfg)
    setattr(canv, "_doc_title", doc_title)
    setattr(canv, "_has_cover_page", cover_page)
    setattr(canv, "_header_text", header_text)
    setattr(canv, "_footer_text", footer_text)
    setattr(canv, "_branding", branding)
    return canv
