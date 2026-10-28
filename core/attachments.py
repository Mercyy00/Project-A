"""Attachment helpers: turn uploaded files into Gemini-ready parts."""
from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import List, Optional, Union

from google.genai import types

MAX_INLINE_BYTES: int = 20 * 1024 * 1024
MAX_TEXT_CHARS: int = 30_000
TEXT_EXT: set[str] = {
    ".txt", ".md", ".csv", ".json", ".py", ".js", ".html", ".css",
    ".java", ".cs", ".sql", ".xml", ".yaml", ".yml", ".log", ".ini",
}
MIME_FIX: dict[str, str] = {
    ".m4a": "audio/mp4",
    ".opus": "audio/ogg",
    ".webp": "image/webp",
    ".heic": "image/heic",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".pdf": "application/pdf",
}


def _mime(path: Path) -> str:
    """Guess or map the MIME type of a given file path.

    Args:
        path: Path to the target file.

    Returns:
        MIME type string (e.g., 'image/jpeg', 'application/pdf').
    """
    return (
        MIME_FIX.get(path.suffix.lower())
        or mimetypes.guess_type(path.name)[0]
        or "application/octet-stream"
    )


def extract_text(path: Path) -> Optional[str]:
    """Extract plain text from office documents and text files; None if unsupported.

    Args:
        path: Path to the local file.

    Returns:
        Extracted plain text content or None if file format is unsupported.
    """
    ext = path.suffix.lower()
    try:
        if ext in TEXT_EXT:
            return path.read_text(encoding="utf-8", errors="replace")
        if ext == ".docx":
            import docx

            d = docx.Document(str(path))
            rows = [p.text for p in d.paragraphs]
            for t in d.tables:
                rows += [" | ".join(c.text for c in r.cells) for r in t.rows]
            return "\n".join(rows)
        if ext == ".pptx":
            from pptx import Presentation

            out = []
            for i, slide in enumerate(Presentation(str(path)).slides, 1):
                out.append(f"--- Slide {i} ---")
                out += [s.text_frame.text for s in slide.shapes if s.has_text_frame]
            return "\n".join(out)
        if ext in (".xlsx", ".xlsm"):
            try:
                import openpyxl

                wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
                out = []
                for ws in wb.worksheets:
                    out.append(f"--- Sheet {ws.title} ---")
                    for row in ws.iter_rows(values_only=True):
                        out.append(" | ".join("" if v is None else str(v) for v in row))
                return "\n".join(out)
            except ImportError:
                return f"[Could not read {path.name}: openpyxl is not installed]"
    except Exception as exc:
        return f"[Could not read {path.name}: {exc}]"
    return None


def build_parts(text: str, paths: List[str]) -> List[Union[str, types.Part]]:
    """Build the message parts list: prompt text + one part per attachment.

    Args:
        text: Prompt or directive text.
        paths: List of string file paths to attached files.

    Returns:
        List containing strings and google.genai types.Part objects.
    """
    parts: List[Union[str, types.Part]] = [text]
    for raw in paths:
        p = Path(raw)
        if not p.is_file():
            parts.append(f"[Attachment missing: {p.name}]")
            continue
        mime = _mime(p)
        native = mime.startswith(("image/", "audio/", "video/")) or mime == "application/pdf"
        if native:
            if p.stat().st_size > MAX_INLINE_BYTES:
                parts.append(f"[{p.name} is too large to analyze (max 20 MB)]")
            else:
                parts.append(types.Part.from_bytes(data=p.read_bytes(), mime_type=mime))
            continue
        body = extract_text(p)
        if body is None:
            parts.append(f"[Unsupported file type: {p.name}]")
        else:
            parts.append(f"[Attached file: {p.name}]\n{body[:MAX_TEXT_CHARS]}")
    return parts
