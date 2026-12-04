"""Upload validation, magic-byte signature checking, and quarantine service."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Dict, Tuple
import uuid

from fastapi import HTTPException

QUARANTINE_DIR = Path("workspace") / "quarantine"

BLOCKED_EXTENSIONS = {
    ".exe", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse",
    ".msi", ".msp", ".dll", ".scr", ".sh", ".com", ".pif", ".hta",
}

# Extension -> (allowed MIME prefixes, max bytes, magic byte signatures)
_ALLOWED_SPECS: Dict[str, Tuple[Tuple[str, ...], int, Tuple[bytes, ...]]] = {
    ".pdf": (("application/pdf",), 25 * 1024 * 1024, (b"%PDF-",)),
    ".png": (("image/png",), 10 * 1024 * 1024, (b"\x89PNG\r\n\x1a\n",)),
    ".jpg": (("image/jpeg",), 10 * 1024 * 1024, (b"\xff\xd8\xff",)),
    ".jpeg": (("image/jpeg",), 10 * 1024 * 1024, (b"\xff\xd8\xff",)),
    ".webp": (("image/webp",), 10 * 1024 * 1024, (b"RIFF",)),
    ".docx": (("application/vnd.openxmlformats-officedocument", "application/zip"), 20 * 1024 * 1024, (b"PK\x03\x04",)),
    ".pptx": (("application/vnd.openxmlformats-officedocument", "application/zip"), 25 * 1024 * 1024, (b"PK\x03\x04",)),
    ".txt": (("text/plain", "application/octet-stream"), 5 * 1024 * 1024, ()),
    ".md": (("text/markdown", "text/plain", "application/octet-stream"), 5 * 1024 * 1024, ()),
    ".csv": (("text/csv", "text/plain", "application/vnd.ms-excel"), 5 * 1024 * 1024, ()),
    ".json": (("application/json", "text/plain"), 5 * 1024 * 1024, ()),
    ".py": (("text/x-python", "text/plain", "application/x-python-code"), 2 * 1024 * 1024, ()),
}

_DANGEROUS_SIGNATURES = (b"MZ", b"\x7fELF", b"#!")


def validate_and_quarantine_upload(
    filename: str,
    content_type: str,
    data: bytes,
    quarantine_dir: Path = QUARANTINE_DIR,
) -> Dict[str, Any]:
    """Validate extension, MIME type, magic bytes, and size; store in quarantine."""
    suffix = Path(filename or "").suffix.lower()
    if suffix in BLOCKED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="This file type is blocked for security.")

    spec = _ALLOWED_SPECS.get(suffix)
    if not spec:
        raise HTTPException(status_code=400, detail=f"Unsupported upload extension '{suffix}'.")

    allowed_mimes, max_bytes, signatures = spec
    if not data:
        raise HTTPException(status_code=400, detail="Empty file upload is not allowed.")
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds size limit ({max_bytes // (1024 * 1024)} MB) for '{suffix}'.",
        )

    norm_mime = (content_type or "application/octet-stream").split(";")[0].strip().lower()
    if norm_mime != "application/octet-stream" and not any(norm_mime.startswith(m) for m in allowed_mimes):
        raise HTTPException(
            status_code=400,
            detail=f"MIME type '{norm_mime}' does not match extension '{suffix}'.",
        )

    for bad_sig in _DANGEROUS_SIGNATURES:
        if data.startswith(bad_sig):
            raise HTTPException(status_code=400, detail="Executable file signature rejected.")

    if signatures:
        if not any(data.startswith(sig) for sig in signatures):
            raise HTTPException(
                status_code=400,
                detail=f"File signature does not match expected '{suffix}' format.",
            )
    else:
        # Text-based formats must decode cleanly as UTF-8 without NUL bytes
        if b"\x00" in data:
            raise HTTPException(status_code=400, detail="Binary NUL bytes rejected in text upload.")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="Text upload must be valid UTF-8.") from exc

    quarantine_dir.mkdir(parents=True, exist_ok=True)
    internal_name = f"q_{uuid.uuid4().hex}{suffix}"
    dest = quarantine_dir / internal_name
    dest.write_bytes(data)
    sha256 = hashlib.sha256(data).hexdigest()

    return {
        "ok": True,
        "quarantined": True,
        "path": str(dest).replace("\\", "/"),
        "internal_name": internal_name,
        "original_name": Path(filename or internal_name).name,
        "size": len(data),
        "mime_type": norm_mime,
        "sha256": sha256,
    }
