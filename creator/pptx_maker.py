"""Themed PowerPoint PPTX Maker using python-pptx.

Generates clean 16:9 widescreen presentation decks with:
- Title slide with cover variant styling (no forced branding unless requested)
- Content-aware slide layouts via LayoutEngine (2-column bullets, KPI cards,
  callout boxes, code panels, tables, charts)
- Automatic bullet splitting (at most 6 bullets per slide)
- Slide numbers in footer
- Devanagari font support
"""

from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from creator.chart_maker import generate_chart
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
    return clean[:50] or "presentation"


def _apply_slide_background(slide: Any, bg_hex: str) -> None:
    """Apply a solid background color to a presentation slide."""
    background = slide.background
    fill = background.fill
    fill.solid()
    r, g, b = hex_to_rgb(bg_hex)
    fill.fore_color.rgb = RGBColor(r, g, b)


def _chunk_list(items: List[Any], chunk_size: int = 6) -> List[List[Any]]:
    """Split a list into chunks of maximum size chunk_size."""
    if not items:
        return []
    return [items[i : i + chunk_size] for i in range(0, len(items), chunk_size)]


def _pick_font(text: str, default_font: str) -> str:
    """Pick appropriate font family, falling back to Devanagari if needed."""
    if contains_devanagari(text):
        return "Noto Sans Devanagari"
    return default_font


def _add_slide_footer(
    slide: Any,
    footer_label: str,
    slide_num: int,
    font_name: str,
    color_rgb: RGBColor,
    sub_rgb: RGBColor,
) -> None:
    """Add clean left footer label and right slide number."""
    f_box = slide.shapes.add_textbox(Inches(1.0), Inches(6.85), Inches(9.5), Inches(0.35))
    f_p = f_box.text_frame.paragraphs[0]
    f_p.text = footer_label
    f_p.font.name = _pick_font(footer_label, font_name)
    f_p.font.size = Pt(11)
    f_p.font.color.rgb = sub_rgb

    n_box = slide.shapes.add_textbox(Inches(10.8), Inches(6.85), Inches(1.533), Inches(0.35))
    n_p = n_box.text_frame.paragraphs[0]
    n_p.text = str(slide_num)
    n_p.font.name = font_name
    n_p.font.size = Pt(11)
    n_p.font.color.rgb = color_rgb
    n_p.alignment = PP_ALIGN.RIGHT


def make_pptx(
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
    """Build a themed, layout-adaptive PowerPoint presentation deck (16:9)."""
    try:
        theme_cfg = resolve_theme_and_typography(theme, doc_type=doc_type or "presentation_deck")
        target_dir = Path(out_dir)
        target_dir.mkdir(parents=True, exist_ok=True)

        safe_name = _sanitize_filename(title)
        out_path = target_dir / f"{safe_name}_{theme_cfg['name']}.pptx"

        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        blank_layout = prs.slide_layouts[6]

        font_name = theme_cfg.get("font_family_name", "Arial")
        bg_hex = theme_cfg.get("bg_color", "#FFFFFF")
        prim_rgb = RGBColor(*hex_to_rgb(theme_cfg["primary_color"]))
        sec_rgb = RGBColor(*hex_to_rgb(theme_cfg["secondary_color"]))
        text_rgb = RGBColor(*hex_to_rgb(theme_cfg["text_color"]))
        accent_rgb = RGBColor(*hex_to_rgb(theme_cfg["accent_color"]))
        sub_rgb = RGBColor(*hex_to_rgb(theme_cfg.get("subtitle_color", "#64748B")))
        card_bg_rgb = RGBColor(*hex_to_rgb(theme_cfg.get("card_bg", "#F8FAFC")))
        border_rgb = RGBColor(*hex_to_rgb(theme_cfg.get("border_color", "#CBD5E1")))

        clean_author = (author or "").strip()
        if branding and not clean_author:
            clean_author = "Project JARVIS"

        footer_label = footer_text or (f"JARVIS  •  {title[:40]}" if branding else title[:50])
        slide_counter = 0

        # -------------------------------------------------------------
        # 1. Title Slide (Optional)
        # -------------------------------------------------------------
        if cover_page:
            slide_counter += 1
            title_slide = prs.slides.add_slide(blank_layout)
            _apply_slide_background(title_slide, bg_hex)

            top_stripe = title_slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.16)
            )
            top_stripe.fill.solid()
            top_stripe.fill.fore_color.rgb = prim_rgb
            top_stripe.line.fill.background()

            accent_bar = title_slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, Inches(1.2), Inches(1.9), Inches(0.14), Inches(3.4)
            )
            accent_bar.fill.solid()
            accent_bar.fill.fore_color.rgb = accent_rgb
            accent_bar.line.fill.background()

            t_box = title_slide.shapes.add_textbox(Inches(1.6), Inches(1.9), Inches(10.5), Inches(3.6))
            tf = t_box.text_frame
            tf.word_wrap = True

            p_main = tf.paragraphs[0]
            p_main.text = title
            p_main.font.name = _pick_font(title, font_name)
            p_main.font.size = Pt(40)
            p_main.font.bold = True
            p_main.font.color.rgb = prim_rgb
            p_main.space_after = Pt(14)

            if subtitle and subtitle.strip():
                p_sub = tf.add_paragraph()
                p_sub.text = subtitle.strip()
                p_sub.font.name = _pick_font(subtitle, font_name)
                p_sub.font.size = Pt(20)
                p_sub.font.color.rgb = sec_rgb
                p_sub.space_after = Pt(14)

            if clean_author:
                p_author = tf.add_paragraph()
                p_author.text = clean_author
                p_author.font.name = _pick_font(clean_author, font_name)
                p_author.font.size = Pt(18)
                p_author.font.color.rgb = sub_rgb

        # -------------------------------------------------------------
        # 2. Content Slides
        # -------------------------------------------------------------
        layout_engine = LayoutEngine()
        planned_sections = layout_engine.plan_document_layouts(sections, doc_type=doc_type or "presentation_deck")

        for sec in planned_sections:
            heading = sec.get("heading", "Topic Overview")
            body_text = sec.get("text", "")
            bullets = sec.get("bullets", [])
            table_data = sec.get("table")
            metrics = sec.get("metrics") or sec.get("bento_cards")
            callout = sec.get("callout")
            code_obj = sec.get("code")
            layout = sec.get("layout", "standard")

            bullet_chunks = _chunk_list(bullets, chunk_size=6)
            if not bullet_chunks:
                bullet_chunks = [[]]

            for chunk_idx, chunk in enumerate(bullet_chunks):
                slide_counter += 1
                slide = prs.slides.add_slide(blank_layout)
                _apply_slide_background(slide, bg_hex)

                h_box = slide.shapes.add_textbox(Inches(1.0), Inches(0.65), Inches(11.333), Inches(1.0))
                h_tf = h_box.text_frame
                h_tf.word_wrap = True
                h_p = h_tf.paragraphs[0]

                slide_title = heading if chunk_idx == 0 else f"{heading} (Cont.)"
                h_p.text = slide_title
                h_p.font.name = _pick_font(slide_title, font_name)
                h_p.font.size = Pt(30)
                h_p.font.bold = True
                h_p.font.color.rgb = prim_rgb

                hdr_line = slide.shapes.add_shape(
                    MSO_SHAPE.RECTANGLE, Inches(1.0), Inches(1.75), Inches(11.333), Inches(0.035)
                )
                hdr_line.fill.solid()
                hdr_line.fill.fore_color.rgb = sec_rgb
                hdr_line.line.fill.background()

                # Two-column layout when callout or code accompanies text on first slide
                has_side_panel = chunk_idx == 0 and (callout or code_obj) and (body_text or chunk)
                if has_side_panel:
                    b_box = slide.shapes.add_textbox(Inches(1.0), Inches(2.05), Inches(6.1), Inches(4.5))
                else:
                    b_box = slide.shapes.add_textbox(Inches(1.0), Inches(2.05), Inches(11.333), Inches(4.55))

                b_tf = b_box.text_frame
                b_tf.word_wrap = True
                first_para = True

                if body_text and chunk_idx == 0:
                    b_p = b_tf.paragraphs[0]
                    first_para = False
                    b_p.text = body_text
                    b_p.font.name = _pick_font(body_text, font_name)
                    b_p.font.size = Pt(18.5)
                    b_p.font.color.rgb = text_rgb
                    b_p.space_after = Pt(14)

                # If 4-6 short bullets and no side panel, render as crisp 2-column grid
                if (
                    not has_side_panel
                    and not body_text
                    and layout in ("multi_column", "standard")
                    and 4 <= len(chunk) <= 6
                    and all(len(str(x)) <= 95 for x in chunk)
                ):
                    mid = (len(chunk) + 1) // 2
                    left_box = slide.shapes.add_textbox(Inches(1.0), Inches(2.15), Inches(5.4), Inches(4.4))
                    right_box = slide.shapes.add_textbox(Inches(6.9), Inches(2.15), Inches(5.4), Inches(4.4))
                    for target_box, sub_chunk in ((left_box, chunk[:mid]), (right_box, chunk[mid:])):
                        tf_c = target_box.text_frame
                        tf_c.word_wrap = True
                        for i_b, b_item in enumerate(sub_chunk):
                            p_item = tf_c.paragraphs[0] if i_b == 0 else tf_c.add_paragraph()
                            p_item.text = f"•  {b_item}"
                            p_item.font.name = _pick_font(str(b_item), font_name)
                            p_item.font.size = Pt(18)
                            p_item.font.color.rgb = text_rgb
                            p_item.space_after = Pt(12)
                else:
                    for b_item in chunk:
                        p_item = b_tf.paragraphs[0] if first_para else b_tf.add_paragraph()
                        first_para = False
                        p_item.text = f"•  {b_item}"
                        p_item.font.name = _pick_font(str(b_item), font_name)
                        p_item.font.size = Pt(18)
                        p_item.font.color.rgb = text_rgb
                        p_item.space_after = Pt(10)

                if has_side_panel:
                    panel = slide.shapes.add_shape(
                        MSO_SHAPE.ROUNDED_RECTANGLE, Inches(7.45), Inches(2.1), Inches(4.88), Inches(4.35)
                    )
                    panel.fill.solid()
                    panel.fill.fore_color.rgb = card_bg_rgb
                    panel.line.color.rgb = prim_rgb if callout else border_rgb
                    panel.line.width = Pt(1.5)
                    ptf = panel.text_frame
                    ptf.word_wrap = True
                    ptf.margin_left = Inches(0.25)
                    ptf.margin_right = Inches(0.25)
                    ptf.margin_top = Inches(0.22)

                    if callout:
                        c_title = str(callout.get("title") or callout.get("type", "NOTE")).upper() if isinstance(callout, dict) else "NOTE"
                        c_text = str(callout.get("text") or "") if isinstance(callout, dict) else str(callout)
                        p0 = ptf.paragraphs[0]
                        p0.text = c_title
                        p0.font.name = font_name
                        p0.font.size = Pt(14)
                        p0.font.bold = True
                        p0.font.color.rgb = prim_rgb
                        p0.space_after = Pt(8)
                        p1 = ptf.add_paragraph()
                        p1.text = c_text
                        p1.font.name = _pick_font(c_text, font_name)
                        p1.font.size = Pt(16)
                        p1.font.color.rgb = text_rgb
                    elif code_obj:
                        c_lang = str(code_obj.get("language") or "CODE").upper() if isinstance(code_obj, dict) else "CODE"
                        c_body = str(code_obj.get("content") or "") if isinstance(code_obj, dict) else str(code_obj)
                        p0 = ptf.paragraphs[0]
                        p0.text = c_lang
                        p0.font.name = font_name
                        p0.font.size = Pt(12)
                        p0.font.bold = True
                        p0.font.color.rgb = sub_rgb
                        p0.space_after = Pt(6)
                        p1 = ptf.add_paragraph()
                        p1.text = c_body[:450]
                        p1.font.name = "Consolas"
                        p1.font.size = Pt(12)
                        p1.font.color.rgb = text_rgb

                _add_slide_footer(slide, footer_label, slide_counter, font_name, sec_rgb, sub_rgb)

            # Bento Grid Metric Callout Slide
            if metrics and isinstance(metrics, list) and len(metrics) > 0:
                slide_counter += 1
                m_slide = prs.slides.add_slide(blank_layout)
                _apply_slide_background(m_slide, bg_hex)

                mh_box = m_slide.shapes.add_textbox(Inches(1.0), Inches(0.65), Inches(11.333), Inches(1.0))
                mh_p = mh_box.text_frame.paragraphs[0]
                mh_p.text = f"{heading} — Key Metrics"
                mh_p.font.name = _pick_font(heading, font_name)
                mh_p.font.size = Pt(30)
                mh_p.font.bold = True
                mh_p.font.color.rgb = prim_rgb

                card_w, card_h = Inches(5.4), Inches(1.8)
                gap_x, gap_y = Inches(0.533), Inches(0.4)
                start_x, start_y = Inches(1.0), Inches(2.15)

                for m_idx, m_item in enumerate(metrics[:4]):
                    r_i, c_i = m_idx // 2, m_idx % 2
                    x = start_x + c_i * (card_w + gap_x)
                    y = start_y + r_i * (card_h + gap_y)

                    c_shape = m_slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, card_w, card_h)
                    c_shape.fill.solid()
                    c_shape.fill.fore_color.rgb = card_bg_rgb
                    c_shape.line.color.rgb = prim_rgb
                    c_shape.line.width = Pt(1.5)

                    c_tf = c_shape.text_frame
                    c_tf.word_wrap = True
                    c_tf.margin_top = Inches(0.2)
                    c_tf.margin_left = Inches(0.3)

                    val_str = str(m_item.get("value", ""))
                    lbl_str = str(m_item.get("label", m_item.get("title", "")))

                    vp = c_tf.paragraphs[0]
                    vp.text = val_str
                    vp.font.name = _pick_font(val_str, font_name)
                    vp.font.size = Pt(32)
                    vp.font.bold = True
                    vp.font.color.rgb = prim_rgb
                    vp.space_after = Pt(4)

                    lp = c_tf.add_paragraph()
                    lp.text = lbl_str
                    lp.font.name = _pick_font(lbl_str, font_name)
                    lp.font.size = Pt(16)
                    lp.font.color.rgb = sub_rgb

                _add_slide_footer(m_slide, footer_label, slide_counter, font_name, sec_rgb, sub_rgb)

            # Table slide
            if table_data and isinstance(table_data, list) and len(table_data) > 0:
                slide_counter += 1
                t_slide = prs.slides.add_slide(blank_layout)
                _apply_slide_background(t_slide, bg_hex)

                th_box = t_slide.shapes.add_textbox(Inches(1.0), Inches(0.65), Inches(11.333), Inches(1.0))
                th_tf = th_box.text_frame
                th_tf.word_wrap = True
                th_p = th_tf.paragraphs[0]
                th_p.text = f"{heading} — Data"
                th_p.font.name = _pick_font(heading, font_name)
                th_p.font.size = Pt(30)
                th_p.font.bold = True
                th_p.font.color.rgb = prim_rgb

                num_rows = len(table_data)
                num_cols = max(len(r) for r in table_data) if num_rows > 0 else 1
                table_shape = t_slide.shapes.add_table(
                    num_rows, num_cols, Inches(1.0), Inches(2.05), Inches(11.333), Inches(4.3)
                )
                tbl = table_shape.table
                hdr_bg_rgb = RGBColor(*hex_to_rgb(theme_cfg.get("table_header_bg", "#1E40AF")))
                hdr_txt_rgb = RGBColor(*hex_to_rgb(theme_cfg.get("table_header_text", "#FFFFFF")))
                row_alt_rgb = RGBColor(*hex_to_rgb(theme_cfg.get("table_row_alt", "#F1F5F9")))

                for r_idx, row in enumerate(table_data):
                    for c_idx, cell_value in enumerate(row):
                        cell = tbl.cell(r_idx, c_idx)
                        cell.text = str(cell_value)
                        cell_p = cell.text_frame.paragraphs[0]
                        cell_p.font.name = _pick_font(str(cell_value), font_name)
                        if r_idx == 0:
                            cell.fill.solid()
                            cell.fill.fore_color.rgb = hdr_bg_rgb
                            cell_p.font.size = Pt(18)
                            cell_p.font.bold = True
                            cell_p.font.color.rgb = hdr_txt_rgb
                        else:
                            if r_idx % 2 == 1:
                                cell.fill.solid()
                                cell.fill.fore_color.rgb = row_alt_rgb
                            cell_p.font.size = Pt(16)
                            cell_p.font.color.rgb = text_rgb

                _add_slide_footer(t_slide, footer_label, slide_counter, font_name, sec_rgb, sub_rgb)

            # Chart slide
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
                            title=chart_cfg.get("title", f"{heading}"),
                            theme=theme_cfg["name"],
                            out_dir=out_dir,
                        )
                    else:
                        chart_path = generate_chart(
                            chart_type=chart_cfg.get("type", chart_cfg.get("kind", "bar")),
                            data=chart_cfg.get("data", {}),
                            title=chart_cfg.get("title", f"{heading}"),
                            theme=theme_cfg["name"],
                            out_dir=out_dir,
                        )
                except Exception:
                    chart_path = None
            elif chart_cfg and isinstance(chart_cfg, str) and os.path.exists(chart_cfg):
                chart_path = chart_cfg

            if chart_path and os.path.exists(chart_path):
                slide_counter += 1
                c_slide = prs.slides.add_slide(blank_layout)
                _apply_slide_background(c_slide, bg_hex)

                ch_box = c_slide.shapes.add_textbox(Inches(1.0), Inches(0.65), Inches(11.333), Inches(1.0))
                ch_tf = ch_box.text_frame
                ch_tf.word_wrap = True
                ch_p = ch_tf.paragraphs[0]
                ch_p.text = f"{heading} — Visual"
                ch_p.font.name = _pick_font(heading, font_name)
                ch_p.font.size = Pt(30)
                ch_p.font.bold = True
                ch_p.font.color.rgb = prim_rgb

                hdr_line = c_slide.shapes.add_shape(
                    MSO_SHAPE.RECTANGLE, Inches(1.0), Inches(1.75), Inches(11.333), Inches(0.035)
                )
                hdr_line.fill.solid()
                hdr_line.fill.fore_color.rgb = sec_rgb
                hdr_line.line.fill.background()

                c_slide.shapes.add_picture(chart_path, Inches(2.666), Inches(2.05), width=Inches(8.0))
                _add_slide_footer(c_slide, footer_label, slide_counter, font_name, sec_rgb, sub_rgb)

        # -------------------------------------------------------------
        # 3. Closing Slide
        # -------------------------------------------------------------
        thank_slide = prs.slides.add_slide(blank_layout)
        _apply_slide_background(thank_slide, bg_hex)

        ty_box = thank_slide.shapes.add_textbox(Inches(1.5), Inches(2.4), Inches(10.333), Inches(2.8))
        ty_tf = ty_box.text_frame
        ty_tf.word_wrap = True

        ty_p1 = ty_tf.paragraphs[0]
        ty_p1.text = "Thank You"
        ty_p1.font.name = font_name
        ty_p1.font.size = Pt(46)
        ty_p1.font.bold = True
        ty_p1.font.color.rgb = prim_rgb
        ty_p1.alignment = PP_ALIGN.CENTER
        ty_p1.space_after = Pt(16)

        ty_p2 = ty_tf.add_paragraph()
        ty_p2.text = "Questions & Discussion | Project JARVIS" if branding else "Questions & Discussion"
        ty_p2.font.name = font_name
        ty_p2.font.size = Pt(22)
        ty_p2.font.color.rgb = sec_rgb
        ty_p2.alignment = PP_ALIGN.CENTER

        prs.save(str(out_path))
        resolved_path = str(out_path.resolve())

        if auto_open:
            try:
                if hasattr(os, "startfile"):
                    os.startfile(resolved_path)
            except Exception:
                pass

        return resolved_path

    except Exception as exc:
        raise RuntimeError(f"make_pptx failed for '{title}': {exc}") from exc
