"""Document Templates Engine (Structural Skeletons — Zero Filler Content).

Provides clean, structural templates for Project Reports, Assignment Covers,
Resumes, and Application Letters without injecting hardcoded AI-slop prose
or fake metadata defaults.
"""

from datetime import datetime
import logging
from typing import Any, Dict, List, Optional

from creator.docx_maker import make_docx
from creator.pdf_maker import make_pdf

logger = logging.getLogger(__name__)


def project_report(
    title: str,
    author: str,
    chapters: List[Dict[str, Any]],
    theme: Any = "clean_light",
    out_dir: str = "workspace",
    kind: str = "pdf",
    auto_open: bool = False,
    header_text: Optional[str] = None,
    footer_text: Optional[str] = None,
    summary: Optional[str] = None,
    conclusion: Optional[str] = None,
    branding: bool = False,
    **kwargs: Any,
) -> str:
    """Build a structured academic or corporate project report from provided chapters.

    Templates define layout and structure only—no boilerplate filler paragraphs
    are injected unless explicitly provided via `summary` or `conclusion`.
    """
    try:
        sections: List[Dict[str, Any]] = []

        if summary and str(summary).strip():
            sections.append({
                "heading": "Executive Summary",
                "text": str(summary).strip(),
            })

        for ch_idx, ch in enumerate(chapters or [], start=1):
            if not isinstance(ch, dict):
                continue
            heading = ch.get("heading") or f"Section {ch_idx}"
            sec_entry: Dict[str, Any] = {
                "heading": heading,
                "text": ch.get("text", ""),
                "bullets": ch.get("bullets", []),
            }
            for opt_key in (
                "metrics",
                "table",
                "chart",
                "chart_path",
                "callout",
                "code",
                "citations",
                "layout",
                "page_break_after",
            ):
                if ch.get(opt_key) is not None:
                    sec_entry[opt_key] = ch[opt_key]
            sections.append(sec_entry)

        if conclusion and str(conclusion).strip():
            sections.append({
                "heading": "Conclusion",
                "text": str(conclusion).strip(),
            })

        if not sections:
            sections.append({
                "heading": title,
                "text": "No report chapters were provided.",
            })

        clean_author = (author or "").strip()
        subtitle = f"Prepared by {clean_author}" if clean_author else None
        f_text = footer_text or (f"{title[:40]}  •  {clean_author}" if clean_author else title[:45])
        h_text = header_text or title[:45]

        maker_kwargs = dict(
            title=title,
            sections=sections,
            theme=theme,
            out_dir=out_dir,
            subtitle=subtitle,
            auto_open=auto_open,
            cover_page=True,
            cover_variant="executive",
            doc_type="business_report",
            header_text=h_text,
            footer_text=f_text,
            author=clean_author or None,
            branding=branding,
        )
        if (kind or "pdf").strip().lower() == "docx":
            return make_docx(**maker_kwargs)
        return make_pdf(**maker_kwargs)

    except Exception as exc:
        logger.error("project_report template failed: %s", exc, exc_info=True)
        raise RuntimeError(f"Failed to generate project report: {exc}") from exc


def assignment_cover(
    subject: str,
    name: str,
    roll_no: str,
    title: str = "Assignment Submission",
    theme: Any = "clean_light",
    out_dir: str = "workspace",
    kind: str = "pdf",
    auto_open: bool = False,
    submission_date: Optional[str] = None,
    course_code: Optional[str] = None,
    assignment_no: Optional[str] = None,
    declaration: Optional[str] = None,
    branding: bool = False,
    **kwargs: Any,
) -> str:
    """Build a formal academic assignment cover document using only supplied metadata.

    Avoids fabricating fake course codes or assignment numbers when omitted.
    """
    try:
        sub_date = submission_date or datetime.now().strftime("%B %d, %Y")
        doc_title = f"{subject} — {title}"

        details_table: List[List[str]] = [
            ["Field", "Details"],
            ["Student Name", name],
            ["Roll Number", roll_no],
            ["Subject / Course", subject],
        ]
        if course_code and str(course_code).strip():
            details_table.append(["Course Code", str(course_code).strip()])
        if assignment_no and str(assignment_no).strip():
            details_table.append(["Assignment No", str(assignment_no).strip()])
        details_table.append(["Submission Date", sub_date])

        sections: List[Dict[str, Any]] = [
            {
                "heading": "Submission Details",
                "table": details_table,
            },
        ]

        if declaration and str(declaration).strip():
            sections.append({
                "heading": "Declaration",
                "text": str(declaration).strip(),
            })
        else:
            sections.append({
                "heading": "Declaration",
                "text": (
                    f"Submitted by {name} (Roll No: {roll_no}) for {subject} on {sub_date}."
                ),
            })

        subtitle = f"{subject}  •  {name} ({roll_no})"
        f_text = f"{subject}  •  {name} ({roll_no})"
        h_text = f"{subject} — {title}"

        maker_kwargs = dict(
            title=doc_title,
            sections=sections,
            theme=theme,
            out_dir=out_dir,
            subtitle=subtitle,
            auto_open=auto_open,
            cover_page=True,
            cover_variant="academic",
            doc_type="research_paper",
            header_text=h_text,
            footer_text=f_text,
            author=name,
            branding=branding,
        )
        if (kind or "pdf").strip().lower() == "docx":
            return make_docx(**maker_kwargs)
        return make_pdf(**maker_kwargs)

    except Exception as exc:
        logger.error("assignment_cover template failed: %s", exc, exc_info=True)
        raise RuntimeError(f"Failed to generate assignment cover: {exc}") from exc


def resume(
    data: Dict[str, Any],
    theme: Any = "clean_light",
    out_dir: str = "workspace",
    kind: str = "pdf",
    auto_open: bool = False,
    branding: bool = False,
    **kwargs: Any,
) -> str:
    """Build a clean, compact curriculum vitae / resume from provided candidate data.

    Only renders sections present in `data` without injecting generic bio filler.
    """
    try:
        candidate_name = str(data.get("name") or "").strip()
        if not candidate_name:
            raise ValueError("Resume data must include candidate 'name'.")
        target_role = str(data.get("role") or data.get("title") or "").strip()

        sections: List[Dict[str, Any]] = []
        is_docx = (kind or "pdf").strip().lower() == "docx"

        contact = data.get("contact", {})
        if isinstance(contact, dict):
            c_lines = [f"{k.title()}: {v}" for k, v in contact.items() if v]
            c_text = "  •  ".join(c_lines)
        else:
            c_text = str(contact or "").strip()

        summary = str(data.get("summary") or "").strip()
        if summary or c_text:
            sections.append({
                "heading": "Summary" if summary else "Contact",
                "text": summary,
                "bullets": [c_text] if c_text else [],
            })

        skills = data.get("skills")
        if skills:
            if isinstance(skills, dict):
                skill_table = [["Category", "Skills"]]
                for cat, item in skills.items():
                    items_str = ", ".join(str(x) for x in item) if isinstance(item, list) else str(item)
                    skill_table.append([str(cat), items_str])
                sections.append({
                    "heading": "Skills",
                    "table": skill_table,
                })
            elif isinstance(skills, list):
                sections.append({
                    "heading": "Skills",
                    "bullets": [str(s) for s in skills],
                })

        exp_list = data.get("experience", [])
        if exp_list and isinstance(exp_list, list):
            exp_bullets: List[str] = []
            for item in exp_list:
                if not isinstance(item, dict):
                    continue
                role_str = str(item.get("role") or "").strip()
                comp_str = str(item.get("company") or "").strip()
                period_str = str(item.get("period") or "").strip()
                header_parts = [p for p in (role_str, comp_str) if p]
                header_line = " — ".join(header_parts)
                if period_str:
                    header_line = f"{header_line} ({period_str})" if header_line else period_str
                if header_line:
                    exp_bullets.append(header_line if is_docx else f"<b>{header_line}</b>")
                for b in item.get("bullets", []):
                    exp_bullets.append(f"  {b}" if is_docx else f"&ndash; {b}")

            if exp_bullets:
                sections.append({
                    "heading": "Experience",
                    "bullets": exp_bullets,
                })

        proj_list = data.get("projects", [])
        if proj_list and isinstance(proj_list, list):
            proj_bullets: List[str] = []
            for p in proj_list:
                if not isinstance(p, dict):
                    continue
                p_name = str(p.get("name") or "").strip()
                p_desc = str(p.get("description") or "").strip()
                p_tech = str(p.get("tech") or "").strip()
                if not (p_name or p_desc):
                    continue
                if is_docx:
                    p_line = f"{p_name}: {p_desc}".strip(": ") + (f" [{p_tech}]" if p_tech else "")
                else:
                    p_line = (f"<b>{p_name}</b>: {p_desc}" if p_name else p_desc) + (f" <i>[{p_tech}]</i>" if p_tech else "")
                proj_bullets.append(p_line)

            if proj_bullets:
                sections.append({
                    "heading": "Projects",
                    "bullets": proj_bullets,
                })

        edu_list = data.get("education", [])
        if edu_list and isinstance(edu_list, list):
            edu_table = [["Degree", "Institution", "Year", "Score"]]
            for edu in edu_list:
                if not isinstance(edu, dict):
                    continue
                edu_table.append([
                    str(edu.get("degree", "")),
                    str(edu.get("institution", "")),
                    str(edu.get("year", "")),
                    str(edu.get("grade", edu.get("score", ""))),
                ])
            if len(edu_table) > 1:
                sections.append({
                    "heading": "Education",
                    "table": edu_table,
                })

        if not sections:
            sections.append({"heading": "Profile", "text": candidate_name})

        f_text = f"{candidate_name}" + (f"  •  {target_role}" if target_role else "")
        h_text = candidate_name

        maker_kwargs = dict(
            title=candidate_name,
            sections=sections,
            theme=theme,
            out_dir=out_dir,
            subtitle=target_role or None,
            auto_open=auto_open,
            cover_page=False,
            cover_variant="minimal",
            doc_type="resume",
            header_text=h_text,
            footer_text=f_text,
            author=candidate_name,
            branding=branding,
        )
        if is_docx:
            return make_docx(**maker_kwargs)
        return make_pdf(**maker_kwargs)

    except Exception as exc:
        logger.error("resume template failed: %s", exc, exc_info=True)
        raise RuntimeError(f"Failed to generate resume: {exc}") from exc


def application_letter(
    data: Dict[str, Any],
    theme: Any = "clean_light",
    out_dir: str = "workspace",
    kind: str = "pdf",
    auto_open: bool = False,
    branding: bool = False,
    **kwargs: Any,
) -> str:
    """Build a formal business or job application letter using supplied paragraphs."""
    try:
        app_name = str(data.get("applicant_name") or "").strip() or "Applicant"
        app_contact = str(data.get("applicant_contact") or "").strip()
        rec_name = str(data.get("recipient_name") or "").strip() or "Hiring Manager"
        rec_title = str(data.get("recipient_title") or "").strip()
        comp_name = str(data.get("company_name") or "").strip()
        letter_date = str(data.get("date") or "").strip() or datetime.now().strftime("%B %d, %Y")
        subject = str(data.get("subject") or "").strip() or "Application"
        salutation = str(data.get("salutation") or "").strip() or f"Dear {rec_name},"
        sign_off = str(data.get("sign_off") or "").strip() or "Sincerely,"
        is_docx = (kind or "pdf").strip().lower() == "docx"

        raw_body = data.get("body_paragraphs")
        if isinstance(raw_body, str):
            body_paragraphs = [p.strip() for p in raw_body.split("\n\n") if p.strip()]
        elif isinstance(raw_body, list):
            body_paragraphs = [str(p).strip() for p in raw_body if str(p).strip()]
        else:
            body_paragraphs = []

        if not body_paragraphs:
            body_paragraphs = [
                f"[Body text for '{subject}' addressed to {rec_name}"
                + (f" at {comp_name}" if comp_name else "")
                + " was not provided.]"
            ]

        sections: List[Dict[str, Any]] = []
        to_lines = "\n".join(x for x in (rec_name, rec_title, comp_name) if x)
        from_lines = "\n".join(x for x in (app_name, app_contact) if x)

        letter_meta = [
            ["Date", letter_date],
            ["To", to_lines],
            ["From", from_lines],
            ["Subject", subject],
        ]
        sections.append({
            "heading": f"Re: {subject}",
            "text": f"{salutation}\n\n{body_paragraphs[0]}",
            "table": letter_meta,
        })

        for para in body_paragraphs[1:]:
            sections.append({
                "heading": "",
                "text": para,
            })

        contact_suffix = f"\n{app_contact}" if app_contact else ""
        sign_block = (
            f"{sign_off}\n\n{app_name}{contact_suffix}"
            if is_docx
            else f"{sign_off}\n\n<b>{app_name}</b>{contact_suffix}"
        )
        sections.append({
            "heading": "",
            "text": sign_block,
        })

        doc_title = f"Application — {app_name}"
        subtitle = f"{subject}" + (f"  •  {comp_name}" if comp_name else "")
        f_text = f"{app_name}" + (f"  •  {comp_name}" if comp_name else "")
        h_text = subject[:45]

        maker_kwargs = dict(
            title=doc_title,
            sections=sections,
            theme=theme,
            out_dir=out_dir,
            subtitle=subtitle,
            auto_open=auto_open,
            cover_page=False,
            cover_variant="editorial",
            doc_type="letter",
            header_text=h_text,
            footer_text=f_text,
            author=app_name,
            branding=branding,
        )
        if is_docx:
            return make_docx(**maker_kwargs)
        return make_pdf(**maker_kwargs)

    except Exception as exc:
        logger.error("application_letter template failed: %s", exc, exc_info=True)
        raise RuntimeError(f"Failed to generate application letter: {exc}") from exc
