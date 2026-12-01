"""Themed Word DOCX Maker using python-docx.

Generates publication-grade, layout-adaptive Word (.docx) documents with:
- 5 cover page variants (executive, academic, minimal, editorial, showcase)
- Content-aware layout ordering via LayoutEngine (metrics_hero, data_focused,
  multi_column, narrative, callout_highlight, code_focused, standard)
- Doc-type-aware typography and spacing presets
- Rich content elements: callout boxes, monospace code blocks, citations,
  bento KPI cards, modern tables, and embedded charts
- Clean output without forced product branding by default (opt-in `branding=True`)
"""

from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

from creator.chart_maker import generate_chart
from creator.doc_types import get_document_type_spec
from creator.layout_engine import LayoutEngine
from creator.themes import (
    contains_devanagari,
    hex_to_rgb,
    resolve_theme_and_typography,
)


def _sanitize_filename(name: str) -> str:
    """Sanitize title to produce a safe filesystem filename."""
    clean = re.sub(r'[\\/*?:"<>|]', "", name)
    clean = clean.strip().replace(" ", "_").lower()
    return clean[:50] or "document"


def _set_cell_background(cell: Any, fill_hex: str) -> None:
    """Set the background shading of a table cell."""
    clean_hex = fill_hex.lstrip("#")
    tcPr = cell._tc.get_or_add_tcPr()
    for s in tcPr.findall(qn("w:shd")):
        tcPr.remove(s)
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{clean_hex}"/>')
    tcPr.append(shd)


def _set_cell_margins(cell: Any, top: int = 140, bottom: int = 140, left: int = 180, right: int = 180) -> None:
    """Set internal cell margins (padding in dxa, 20 dxa = 1 pt)."""
    tcPr = cell._tc.get_or_add_tcPr()
    for existing in tcPr.findall(qn("w:tcMar")):
        tcPr.remove(existing)
    tcMar = parse_xml(
        f'<w:tcMar {nsdecls("w")}>'
        f'  <w:top w:w="{top}" w:type="dxa"/>'
        f'  <w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'  <w:left w:w="{left}" w:type="dxa"/>'
        f'  <w:right w:w="{right}" w:type="dxa"/>'
        f'</w:tcMar>'
    )
    tcPr.append(tcMar)


def _set_table_borders(table: Any, border_hex: str = "CBD5E1") -> None:
    """Apply clean horizontal borders to a docx data table."""
    clean_hex = border_hex.lstrip("#")
    tblPr = table._tbl.tblPr
    for b in tblPr.findall(qn("w:tblBorders")):
        tblPr.remove(b)

    tbl_borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'  <w:top w:val="single" w:sz="6" w:space="0" w:color="{clean_hex}"/>'
        f'  <w:left w:val="none"/>'
        f'  <w:bottom w:val="single" w:sz="8" w:space="0" w:color="{clean_hex}"/>'
        f'  <w:right w:val="none"/>'
        f'  <w:insideH w:val="single" w:sz="4" w:space="0" w:color="{clean_hex}"/>'
        f'  <w:insideV w:val="none"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(tbl_borders)


def _set_card_borders(table: Any, border_hex: str = "3B82F6") -> None:
    """Apply boxed card borders to a Bento Grid table."""
    clean_hex = border_hex.lstrip("#")
    tblPr = table._tbl.tblPr
    for b in tblPr.findall(qn("w:tblBorders")):
        tblPr.remove(b)

    tbl_borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'  <w:top w:val="single" w:sz="8" w:space="0" w:color="{clean_hex}"/>'
        f'  <w:left w:val="single" w:sz="8" w:space="0" w:color="{clean_hex}"/>'
        f'  <w:bottom w:val="single" w:sz="8" w:space="0" w:color="{clean_hex}"/>'
        f'  <w:right w:val="single" w:sz="8" w:space="0" w:color="{clean_hex}"/>'
        f'  <w:insideH w:val="single" w:sz="6" w:space="0" w:color="{clean_hex}"/>'
        f'  <w:insideV w:val="single" w:sz="6" w:space="0" w:color="{clean_hex}"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(tbl_borders)


def _set_callout_borders(table: Any, accent_hex: str, border_hex: str) -> None:
    """Apply thick left-accent border and subtle outer borders to a callout box."""
    clean_acc = accent_hex.lstrip("#")
    clean_brd = border_hex.lstrip("#")
    tblPr = table._tbl.tblPr
    for b in tblPr.findall(qn("w:tblBorders")):
        tblPr.remove(b)

    tbl_borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'  <w:top w:val="single" w:sz="4" w:space="0" w:color="{clean_brd}"/>'
        f'  <w:left w:val="single" w:sz="24" w:space="0" w:color="{clean_acc}"/>'
        f'  <w:bottom w:val="single" w:sz="4" w:space="0" w:color="{clean_brd}"/>'
        f'  <w:right w:val="single" w:sz="4" w:space="0" w:color="{clean_brd}"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(tbl_borders)


def _set_borderless(table: Any) -> None:
    """Remove all table borders for multi-column layout grids."""
    tblPr = table._tbl.tblPr
    for b in tblPr.findall(qn("w:tblBorders")):
        tblPr.remove(b)
    tblPr.append(
        parse_xml(
            f'<w:tblBorders {nsdecls("w")}>'
            f'  <w:top w:val="none"/><w:left w:val="none"/>'
            f'  <w:bottom w:val="none"/><w:right w:val="none"/>'
            f'  <w:insideH w:val="none"/><w:insideV w:val="none"/>'
            f'</w:tblBorders>'
        )
    )


def _format_run(
    run: Any,
    text: str,
    font_name: str,
    size_pt: float,
    color_rgb: RGBColor,
    bold: bool = False,
    italic: bool = False,
) -> None:
    """Format a text run with font, Devanagari complex script, and color."""
    run.text = text
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color_rgb

    if contains_devanagari(text):
        rPr = run._r.get_or_add_rPr()
        for existing_rfonts in rPr.findall(f"{{{nsdecls('w').split('\"')[1]}}}rFonts"):
            rPr.remove(existing_rfonts)
        rFonts = parse_xml(
            f'<w:rFonts {nsdecls("w")} w:ascii="{font_name}" w:hAnsi="{font_name}" w:cs="Noto Sans Devanagari"/>'
        )
        rPr.append(rFonts)


def _split_paragraphs(text: str) -> List[str]:
    """Split multi-paragraph text on blank lines."""
    raw = str(text or "").strip()
    if not raw:
        return []
    blocks = [b.strip() for b in re.split(r"\n\s*\n", raw) if b.strip()]
    return blocks or [raw]


def make_docx(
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
    """Build a themed, layout-adaptive Word document using python-docx."""
    try:
        theme_cfg = resolve_theme_and_typography(theme, doc_type=doc_type)
        doc_spec = get_document_type_spec(doc_type)
        effective_cover_variant = (cover_variant or doc_spec.get("cover_variant") or "executive").strip().lower()

        target_dir = Path(out_dir)
        target_dir.mkdir(parents=True, exist_ok=True)

        safe_name = _sanitize_filename(title)
        out_path = target_dir / f"{safe_name}_{theme_cfg['name']}.docx"

        doc = docx.Document()
        clean_author = (author or "").strip()
        if branding and not clean_author:
            clean_author = "Project JARVIS"

        font_name = theme_cfg.get("font_family_name", "Arial")
        margin_in = float(theme_cfg["spacing"].get("margin", 54)) / 72.0
        prim_rgb = RGBColor(*hex_to_rgb(theme_cfg["primary_color"]))
        sec_rgb = RGBColor(*hex_to_rgb(theme_cfg["secondary_color"]))
        text_rgb = RGBColor(*hex_to_rgb(theme_cfg["text_color"]))
        sub_rgb = RGBColor(*hex_to_rgb(theme_cfg.get("subtitle_color", "#64748B")))
        border_hex = theme_cfg.get("border_color", "#CBD5E1").lstrip("#")

        for section in doc.sections:
            section.top_margin = Inches(margin_in)
            section.bottom_margin = Inches(margin_in)
            section.left_margin = Inches(margin_in)
            section.right_margin = Inches(margin_in)

            header = section.header
            header_p = header.paragraphs[0]
            default_hdr = f"{title[:45]} | JARVIS" if branding else title[:50]
            header_p.text = header_text or default_hdr
            header_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            if header_p.runs:
                _format_run(header_p.runs[0], header_p.text, font_name, 8.5, sub_rgb)

            footer = section.footer
            footer_p = footer.paragraphs[0]
            if footer_text:
                footer_p.text = footer_text
            elif clean_author:
                footer_p.text = f"{title[:40]}  •  {clean_author}" + ("  •  Project JARVIS" if branding else "")
            else:
                footer_p.text = f"{title[:50]}" + ("  •  Project JARVIS" if branding else "")
            footer_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            if footer_p.runs:
                _format_run(footer_p.runs[0], footer_p.text, font_name, 8.5, sub_rgb)

        # -------------------------------------------------------------
        # 1. Cover Page Variants (Optional)
        # -------------------------------------------------------------
        spacing_cfg = theme_cfg["spacing"]
        if cover_page:
            banner_p = doc.add_paragraph()
            banner_p.paragraph_format.space_before = Pt(48 if effective_cover_variant == "academic" else 36)
            banner_p.paragraph_format.space_after = Pt(8)

            if effective_cover_variant == "editorial" and clean_author:
                by_p = doc.add_paragraph()
                _format_run(by_p.add_run(), clean_author.upper(), font_name, 9.5, sec_rgb, bold=True)
                by_p.paragraph_format.space_after = Pt(8)

            title_p = doc.add_paragraph()
            if effective_cover_variant == "academic":
                title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _format_run(title_p.add_run(), title, font_name, spacing_cfg["title_size"], prim_rgb, bold=True)
            title_p.paragraph_format.space_after = Pt(6)

            if subtitle:
                sub_p = doc.add_paragraph()
                if effective_cover_variant == "academic":
                    sub_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _format_run(sub_p.add_run(), subtitle, font_name, 12.5, sub_rgb, italic=True)
                sub_p.paragraph_format.space_after = Pt(22)

            if effective_cover_variant == "academic" and clean_author:
                auth_p = doc.add_paragraph()
                auth_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _format_run(auth_p.add_run(), clean_author, font_name, 11.5, text_rgb)
                auth_p.paragraph_format.space_after = Pt(20)
            elif effective_cover_variant == "executive" and (clean_author or branding):
                meta_table = doc.add_table(rows=1, cols=2)
                meta_table.alignment = WD_TABLE_ALIGNMENT.CENTER
                meta_table.autofit = False
                meta_items = [
                    ("AUTHOR", clean_author or "Document Author"),
                    ("STYLE", theme_cfg["name"].replace("_", " ").title()),
                ]
                for c_idx, (label, val) in enumerate(meta_items):
                    cell = meta_table.cell(0, c_idx)
                    cell.width = Inches(3.3)
                    _set_cell_background(cell, theme_cfg.get("card_bg", "#F8FAFC"))
                    _set_cell_margins(cell, top=150, bottom=150, left=180, right=180)
                    cp = cell.paragraphs[0]
                    cp.paragraph_format.space_after = Pt(0)
                    _format_run(cp.add_run(), f"{label}: ", font_name, 9, sub_rgb, bold=True)
                    _format_run(cp.add_run(), val, font_name, 10, text_rgb)
                _set_card_borders(meta_table, border_hex)

            post_p = doc.add_paragraph()
            post_p.paragraph_format.space_before = Pt(40)
            doc.add_page_break()

            toc_headings = [
                str(s.get("heading")).strip()
                for s in sections
                if isinstance(s, dict) and s.get("heading")
            ]
            if len(toc_headings) >= 6:
                toc_h = doc.add_paragraph()
                _format_run(toc_h.add_run(), "Table of Contents", font_name, spacing_cfg["heading_size"], prim_rgb, bold=True)
                toc_h.paragraph_format.space_after = Pt(8)
                for t_idx, t_h in enumerate(toc_headings, start=1):
                    tp = doc.add_paragraph()
                    tp.paragraph_format.space_after = Pt(3)
                    _format_run(tp.add_run(), f"{t_idx}. {t_h}", font_name, 10.5, text_rgb)
                doc.add_page_break()
        else:
            title_p = doc.add_paragraph()
            _format_run(title_p.add_run(), title, font_name, spacing_cfg["title_size"], prim_rgb, bold=True)
            title_p.paragraph_format.space_after = Pt(4)
            if subtitle:
                sub_p = doc.add_paragraph()
                _format_run(sub_p.add_run(), subtitle, font_name, 11.5, sub_rgb, italic=True)
                sub_p.paragraph_format.space_after = Pt(12)

        # -------------------------------------------------------------
        # 2. Layout-Aware Content Sections
        # -------------------------------------------------------------
        layout_engine = LayoutEngine()
        planned_sections = layout_engine.plan_document_layouts(sections, doc_type=doc_type or "business_report")

        for sec in planned_sections:
            layout = sec.get("layout", "standard")
            heading = sec.get("heading")
            if heading:
                h_p = doc.add_paragraph()
                _format_run(h_p.add_run(), heading, font_name, spacing_cfg["heading_size"], prim_rgb, bold=True)
                h_p.paragraph_format.space_before = Pt(14)
                h_p.paragraph_format.space_after = Pt(5)
                h_p.paragraph_format.keep_with_next = True

            def _emit_prose() -> None:
                body_text = sec.get("text")
                if not body_text:
                    return
                for para_block in _split_paragraphs(body_text):
                    b_p = doc.add_paragraph()
                    _format_run(b_p.add_run(), para_block, font_name, spacing_cfg["body_size"], text_rgb)
                    b_p.paragraph_format.space_after = Pt(spacing_cfg.get("paragraph_space", 8))

            def _emit_metrics() -> None:
                metrics = sec.get("metrics") or sec.get("bento_cards")
                if not metrics or not isinstance(metrics, list):
                    return
                num_items = len(metrics)
                rows_count = (num_items + 1) // 2
                bento_table = doc.add_table(rows=rows_count, cols=2)
                bento_table.alignment = WD_TABLE_ALIGNMENT.CENTER
                _set_card_borders(bento_table, theme_cfg.get("primary_color", "#1E40AF"))
                b_card_bg = theme_cfg.get("card_bg", "#F8FAFC")

                for idx, item in enumerate(metrics):
                    r_i = idx // 2
                    c_i = idx % 2
                    cell = bento_table.cell(r_i, c_i)
                    cell.width = Inches(3.3)
                    _set_cell_background(cell, b_card_bg)
                    _set_cell_margins(cell, top=150, bottom=150, left=180, right=180)
                    if isinstance(item, dict):
                        val_str = str(item.get("value", ""))
                        lbl_str = str(item.get("label", item.get("title", "")))
                    else:
                        val_str = str(item)
                        lbl_str = ""
                    cp = cell.paragraphs[0]
                    cp.paragraph_format.space_after = Pt(2)
                    _format_run(cp.add_run(), val_str, font_name, 18, prim_rgb, bold=True)
                    lp = cell.add_paragraph()
                    lp.paragraph_format.space_after = Pt(0)
                    _format_run(lp.add_run(), lbl_str, font_name, 9.5, sub_rgb)

                gap_p = doc.add_paragraph()
                gap_p.paragraph_format.space_before = Pt(4)

            def _emit_bullets(two_col: bool = False) -> None:
                bullets = sec.get("bullets", [])
                if isinstance(bullets, str):
                    bullets = [b.strip("-*• ") for b in bullets.splitlines() if b.strip()]
                if not bullets:
                    return

                if two_col and len(bullets) >= 4:
                    rows_cnt = (len(bullets) + 1) // 2
                    b_tbl = doc.add_table(rows=rows_cnt, cols=2)
                    b_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
                    _set_borderless(b_tbl)
                    for idx, bullet in enumerate(bullets):
                        cell = b_tbl.cell(idx // 2, idx % 2)
                        cell.width = Inches(3.3)
                        _set_cell_margins(cell, top=40, bottom=40, left=80, right=100)
                        cp = cell.paragraphs[0]
                        cp.paragraph_format.space_after = Pt(2)
                        _format_run(cp.add_run(), f"•  {bullet}", font_name, spacing_cfg["bullet_size"], text_rgb)
                    doc.add_paragraph().paragraph_format.space_after = Pt(2)
                else:
                    for bullet in bullets:
                        bl_p = doc.add_paragraph(style="List Bullet")
                        _format_run(bl_p.add_run(), str(bullet), font_name, spacing_cfg["bullet_size"], text_rgb)
                        bl_p.paragraph_format.space_after = Pt(3.5)

            def _emit_table() -> None:
                table_data = sec.get("table")
                if not table_data or not isinstance(table_data, list):
                    return
                num_rows = len(table_data)
                num_cols = max(len(row) for row in table_data) if num_rows > 0 else 0
                if num_rows == 0 or num_cols == 0:
                    return

                tbl = doc.add_table(rows=num_rows, cols=num_cols)
                tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
                _set_table_borders(tbl, border_hex)

                hdr_bg = theme_cfg["table_header_bg"]
                hdr_text_rgb = RGBColor(*hex_to_rgb(theme_cfg["table_header_text"]))
                alt_bg = theme_cfg["table_row_alt"]
                card_bg = theme_cfg["card_bg"]

                for r_idx, row in enumerate(table_data):
                    is_hdr = r_idx == 0
                    row_bg = hdr_bg if is_hdr else (alt_bg if r_idx % 2 == 1 else card_bg)
                    for c_idx, cell_value in enumerate(row):
                        if c_idx < num_cols:
                            cell = tbl.cell(r_idx, c_idx)
                            _set_cell_background(cell, row_bg)
                            _set_cell_margins(cell, top=110, bottom=110, left=140, right=140)
                            cell_p = cell.paragraphs[0]
                            cell_p.paragraph_format.space_after = Pt(0)
                            if is_hdr:
                                _format_run(cell_p.add_run(), str(cell_value), font_name, 10, hdr_text_rgb, bold=True)
                            else:
                                _format_run(cell_p.add_run(), str(cell_value), font_name, 9.5, text_rgb)

                doc.add_paragraph().paragraph_format.space_before = Pt(6)

            def _emit_callout() -> None:
                callout_obj = sec.get("callout")
                if not callout_obj:
                    return
                if isinstance(callout_obj, dict):
                    c_type = str(callout_obj.get("type", "info")).strip().lower()
                    c_title = str(callout_obj.get("title") or c_type.upper()).strip()
                    c_text = str(callout_obj.get("text") or "").strip()
                else:
                    c_type = "info"
                    c_title = "NOTE"
                    c_text = str(callout_obj).strip()

                c_tbl = doc.add_table(rows=1, cols=1)
                c_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
                cell = c_tbl.cell(0, 0)
                cell.width = Inches(6.6)
                _set_cell_background(cell, theme_cfg.get("card_bg", "#F8FAFC"))
                _set_cell_margins(cell, top=140, bottom=140, left=200, right=160)
                _set_callout_borders(c_tbl, theme_cfg.get("primary_color", "#1E40AF"), border_hex)

                cp = cell.paragraphs[0]
                cp.paragraph_format.space_after = Pt(3)
                _format_run(cp.add_run(), c_title, font_name, 10, prim_rgb, bold=True)
                bp = cell.add_paragraph()
                bp.paragraph_format.space_after = Pt(0)
                _format_run(bp.add_run(), c_text, font_name, 10, text_rgb)
                doc.add_paragraph().paragraph_format.space_after = Pt(2)

            def _emit_code() -> None:
                code_obj = sec.get("code")
                if not code_obj:
                    return
                if isinstance(code_obj, dict):
                    lang = str(code_obj.get("language") or "code").strip().upper()
                    content = str(code_obj.get("content") or "").rstrip()
                else:
                    lang = "CODE"
                    content = str(code_obj or "").rstrip()

                c_tbl = doc.add_table(rows=1, cols=1)
                c_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
                cell = c_tbl.cell(0, 0)
                cell.width = Inches(6.6)
                _set_cell_background(cell, theme_cfg.get("card_bg", "#F8FAFC"))
                _set_cell_margins(cell, top=120, bottom=120, left=160, right=160)
                _set_card_borders(c_tbl, border_hex)

                lp = cell.paragraphs[0]
                lp.paragraph_format.space_after = Pt(4)
                _format_run(lp.add_run(), lang, font_name, 8, sub_rgb, bold=True)
                cp = cell.add_paragraph()
                cp.paragraph_format.space_after = Pt(0)
                _format_run(cp.add_run(), content, "Consolas", 9, text_rgb)
                doc.add_paragraph().paragraph_format.space_after = Pt(2)

            def _emit_chart() -> None:
                chart_cfg = sec.get("chart")
                chart_path = sec.get("chart_path") or sec.get("image_path")
                if chart_cfg and isinstance(chart_cfg, dict):
                    try:
                        if "labels" in chart_cfg and "values" in chart_cfg:
                            from creator.charts import make_chart
                            chart_path = make_chart(
                                kind=chart_cfg.get("kind", chart_cfg.get("type", "bar")),
                                labels=chart_cfg.get("labels", []),
                                values=chart_cfg.get("values", []),
                                title=chart_cfg.get("title", f"{heading or 'Chart'}"),
                                theme=theme_cfg["name"],
                                out_dir=out_dir,
                            )
                        else:
                            chart_path = generate_chart(
                                chart_type=chart_cfg.get("type", chart_cfg.get("kind", "bar")),
                                data=chart_cfg.get("data", {}),
                                title=chart_cfg.get("title", f"{heading or 'Chart'}"),
                                theme=theme_cfg["name"],
                                out_dir=out_dir,
                            )
                    except Exception:
                        chart_path = None
                elif chart_cfg and isinstance(chart_cfg, str) and os.path.exists(chart_cfg):
                    chart_path = chart_cfg

                if chart_path and os.path.exists(chart_path):
                    try:
                        pic_p = doc.add_paragraph()
                        pic_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                        pic_p.paragraph_format.space_before = Pt(6)
                        pic_p.paragraph_format.space_after = Pt(6)
                        pic_p.add_run().add_picture(chart_path, width=Inches(5.5))
                    except Exception:
                        pass

            def _emit_citations() -> None:
                citations = sec.get("citations")
                if citations and isinstance(citations, list):
                    for c_idx, cit in enumerate(citations, start=1):
                        if isinstance(cit, dict):
                            cid = cit.get("id", c_idx)
                            ctext = str(cit.get("text", "")).strip()
                            curl = str(cit.get("url", "")).strip()
                            line = f"[{cid}] {ctext}" + (f" — {curl}" if curl else "")
                        else:
                            line = f"[{c_idx}] {cit}"
                        cp = doc.add_paragraph()
                        cp.paragraph_format.space_after = Pt(2)
                        _format_run(cp.add_run(), line, font_name, 8.5, sub_rgb, italic=True)

            if layout == "metrics_hero":
                _emit_metrics()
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
            else:
                _emit_prose()
                _emit_metrics()
                _emit_bullets()
                _emit_callout()
                _emit_code()
                _emit_table()
                _emit_chart()

            _emit_citations()

            if sec.get("page_break_after"):
                doc.add_page_break()

        doc.save(str(out_path))
        resolved_path = str(out_path.resolve())

        if auto_open:
            try:
                if hasattr(os, "startfile"):
                    os.startfile(resolved_path)
            except Exception:
                pass

        return resolved_path

    except Exception as exc:
        raise RuntimeError(f"make_docx failed for '{title}': {exc}") from exc
