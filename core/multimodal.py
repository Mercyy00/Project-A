"""Unified multimodal message schema for Project JARVIS (VAJRA).

Provides one common representation across text, audio, images, screenshots,
attachments, and documents with explicit metadata, permissions, and status.
"""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid
from pydantic import BaseModel, Field

from tools.safety import is_path_safe


class MultimodalContentType(str, Enum):
    """Supported multimodal content types."""

    TEXT = "text"
    AUDIO = "audio"
    IMAGE = "image"
    SCREENSHOT = "screenshot"
    ATTACHMENT = "attachment"
    DOCUMENT = "document"


class ProcessingStatus(str, Enum):
    """Lifecycle status of a multimodal message."""

    PENDING = "pending"
    VALIDATED = "validated"
    PROCESSING = "processing"
    COMPLETED = "completed"
    BLOCKED = "blocked"
    FAILED = "failed"


class MultimodalPermissions(BaseModel):
    """Explicit permission flags attached to a multimodal message."""

    allow_external_send: bool = Field(default=False)
    require_confirmation: bool = Field(default=False)
    vision_consent_granted: bool = Field(default=True)


class MultimodalPart(BaseModel):
    """A single typed content part inside a MultimodalMessage."""

    part_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    content_type: MultimodalContentType
    text: Optional[str] = None
    file_path: Optional[str] = None
    mime_type: Optional[str] = None
    size_bytes: Optional[int] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class MultimodalMessage(BaseModel):
    """Unified multimodal input envelope across all assistant interfaces."""

    message_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    source: str = Field(default="ui", description="ui | voice | cli | telegram | vision")
    parts: List[MultimodalPart] = Field(default_factory=list)
    permissions: MultimodalPermissions = Field(default_factory=MultimodalPermissions)
    status: ProcessingStatus = Field(default=ProcessingStatus.PENDING)
    error_message: Optional[str] = None


class MultimodalNormalizer:
    """Normalizes heterogeneous inputs into validated MultimodalMessage envelopes."""

    _EXT_TO_TYPE: Dict[str, MultimodalContentType] = {
        ".png": MultimodalContentType.IMAGE,
        ".jpg": MultimodalContentType.IMAGE,
        ".jpeg": MultimodalContentType.IMAGE,
        ".webp": MultimodalContentType.IMAGE,
        ".wav": MultimodalContentType.AUDIO,
        ".mp3": MultimodalContentType.AUDIO,
        ".ogg": MultimodalContentType.AUDIO,
        ".pdf": MultimodalContentType.DOCUMENT,
        ".docx": MultimodalContentType.DOCUMENT,
        ".pptx": MultimodalContentType.DOCUMENT,
        ".txt": MultimodalContentType.DOCUMENT,
        ".md": MultimodalContentType.DOCUMENT,
    }

    @classmethod
    def build(
        cls,
        text: Optional[str] = None,
        file_paths: Optional[List[str]] = None,
        source: str = "ui",
        is_screenshot: bool = False,
        permissions: Optional[MultimodalPermissions] = None,
    ) -> MultimodalMessage:
        """Build and validate a unified MultimodalMessage from text and/or files."""
        parts: List[MultimodalPart] = []
        if text and text.strip():
            parts.append(
                MultimodalPart(
                    content_type=MultimodalContentType.TEXT,
                    text=text.strip(),
                    mime_type="text/plain",
                )
            )

        for raw_path in (file_paths or []):
            p = Path(raw_path)
            if not is_path_safe(str(p)):
                return MultimodalMessage(
                    source=source,
                    parts=parts,
                    permissions=permissions or MultimodalPermissions(),
                    status=ProcessingStatus.BLOCKED,
                    error_message=f"Unsafe file path blocked: {raw_path}",
                )
            ext = p.suffix.lower()
            ctype = (
                MultimodalContentType.SCREENSHOT
                if is_screenshot
                else cls._EXT_TO_TYPE.get(ext, MultimodalContentType.ATTACHMENT)
            )
            size = p.stat().st_size if p.exists() and p.is_file() else None
            parts.append(
                MultimodalPart(
                    content_type=ctype,
                    file_path=str(p),
                    size_bytes=size,
                    metadata={"filename": p.name, "extension": ext},
                )
            )

        return MultimodalMessage(
            source=source,
            parts=parts,
            permissions=permissions or MultimodalPermissions(),
            status=ProcessingStatus.VALIDATED,
        )
