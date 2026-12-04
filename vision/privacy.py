"""Vision privacy, consent, capture indicator, retention, and redaction guard."""

from __future__ import annotations

import os
from pathlib import Path
import re
import time
from typing import Callable, List, Optional
from pydantic import BaseModel, Field


class VisionPrivacyPolicy(BaseModel):
    """Configuration for screen/camera privacy and retention."""

    paused: bool = Field(default=False)
    require_consent: bool = Field(default=True)
    retention_seconds: float = Field(default=300.0, ge=10.0)
    max_retained_files: int = Field(default=10, ge=1)
    redact_sensitive_text: bool = Field(default=True)


_SENSITIVE_PATTERNS = (
    (re.compile(r"AIza[0-9A-Za-z\-_]{20,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"sk-[0-9A-Za-z]{20,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"eyJ[0-9A-Za-z_\-]+\.[0-9A-Za-z_\-]+\.[0-9A-Za-z_\-]+"), "[REDACTED_JWT]"),
    (re.compile(r"(?i)(password|passwd|secret|api_key|token)\s*[:=]\s*['\"]?([^\s'\"]{4,})"), r"\1=[REDACTED]"),
    (re.compile(r"\b(?:\d[ -]*?){13,16}\b"), "[REDACTED_NUMBER]"),
)


class VisionPrivacyGuard:
    """Enforces consent, pause state, capture indicators, redaction, and retention."""

    def __init__(self, policy: Optional[VisionPrivacyPolicy] = None) -> None:
        self.policy: VisionPrivacyPolicy = policy or VisionPrivacyPolicy()
        self._consent_granted: bool = True
        self._indicator_listeners: List[Callable[[bool, str], None]] = []
        self.capture_active: bool = False

    def is_paused(self) -> bool:
        """Return True if vision is paused by runtime toggle or `VISION_PAUSED=1`."""
        env_paused = os.getenv("VISION_PAUSED", "0").strip().lower() in {"1", "true", "yes", "on"}
        return self.policy.paused or env_paused

    def pause(self) -> None:
        """Pause all screen and camera captures."""
        self.policy.paused = True
        self.emit_indicator(False, "paused")

    def resume(self) -> None:
        """Resume screen and camera captures."""
        self.policy.paused = False

    def grant_consent(self) -> None:
        """Record explicit user consent for visual capture."""
        self._consent_granted = True

    def revoke_consent(self) -> None:
        """Revoke user consent for visual capture."""
        self._consent_granted = False
        self.emit_indicator(False, "consent_revoked")

    def has_consent(self) -> bool:
        """Return True if consent is granted or not required by policy."""
        return (not self.policy.require_consent) or self._consent_granted

    def can_capture(self) -> tuple[bool, Optional[str]]:
        """Check pause and consent gates before capturing any frame."""
        if self.is_paused():
            return False, "Vision capture is paused (VISION_PAUSED)."
        if not self.has_consent():
            return False, "Vision capture requires explicit user consent."
        return True, None

    def register_indicator(self, listener: Callable[[bool, str], None]) -> None:
        """Register a HUD/tray capture indicator callback `(active, source)`."""
        self._indicator_listeners.append(listener)

    def emit_indicator(self, active: bool, source: str = "screen") -> None:
        """Notify registered listeners when capture starts or stops."""
        self.capture_active = active
        for cb in self._indicator_listeners:
            try:
                cb(active, source)
            except Exception:
                pass

    def filter_sensitive_text(self, text: str) -> str:
        """Redact secrets, tokens, and sensitive numbers from extracted visual text."""
        if not text or not self.policy.redact_sensitive_text:
            return text
        out = text
        for pattern, replacement in _SENSITIVE_PATTERNS:
            out = pattern.sub(replacement, out)
        return out

    def enforce_retention(self, directory: Path) -> int:
        """Delete captured frames exceeding age or count retention limits."""
        if not directory.exists():
            return 0
        now = time.time()
        removed = 0
        files = [
            f for f in directory.iterdir()
            if f.is_file() and f.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
        ]
        files.sort(key=lambda f: f.stat().st_mtime)

        for f in list(files):
            if now - f.stat().st_mtime > self.policy.retention_seconds:
                f.unlink(missing_ok=True)
                files.remove(f)
                removed += 1

        while len(files) > self.policy.max_retained_files:
            oldest = files.pop(0)
            oldest.unlink(missing_ok=True)
            removed += 1
        return removed


vision_privacy_guard = VisionPrivacyGuard()
