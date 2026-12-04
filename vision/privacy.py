"""Vision privacy, consent, capture indicator, retention, and redaction guard."""

from __future__ import annotations

import os
from pathlib import Path
import re
import time
import threading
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
        # Consent is opt-in: importing the vision package never authorizes capture.
        self._consent_granted: dict[str, bool] = {"screen": False, "camera": False}
        self._indicator_listeners: List[Callable[[bool, str], None]] = []
        self.capture_active: bool = False
        self._indicator_lock = threading.RLock()
        self._active_captures = 0

    def is_paused(self) -> bool:
        """Return True if vision is paused by runtime toggle or `VISION_PAUSED=1`."""
        env_paused = os.getenv("VISION_PAUSED", "0").strip().lower() in {"1", "true", "yes", "on"}
        return self.policy.paused or env_paused

    def pause(self) -> None:
        """Pause all screen and camera captures."""
        self.policy.paused = True
        with self._indicator_lock:
            capture_in_progress = self._active_captures > 0
        if not capture_in_progress:
            self.emit_indicator(False, "paused")

    def resume(self) -> None:
        """Resume screen and camera captures."""
        self.policy.paused = False

    def grant_consent(self, scope: str = "screen") -> None:
        """Record explicit consent for one vision scope: `screen` or `camera`."""
        if scope not in self._consent_granted:
            raise ValueError("Consent scope must be 'screen' or 'camera'.")
        self._consent_granted[scope] = True

    def revoke_consent(self, scope: str = "screen") -> None:
        """Revoke consent for one vision scope without hiding an active capture."""
        if scope not in self._consent_granted:
            raise ValueError("Consent scope must be 'screen' or 'camera'.")
        self._consent_granted[scope] = False
        with self._indicator_lock:
            capture_in_progress = self._active_captures > 0
        if not capture_in_progress:
            self.emit_indicator(False, f"{scope}_consent_revoked")

    def has_consent(self, scope: str = "screen") -> bool:
        """Return True if consent is granted or not required for this scope."""
        if scope not in self._consent_granted:
            raise ValueError("Consent scope must be 'screen' or 'camera'.")
        return (not self.policy.require_consent) or self._consent_granted[scope]

    def can_capture(
        self, *, consent_granted: bool = False, scope: str = "screen"
    ) -> tuple[bool, Optional[str]]:
        """Check pause and consent gates before capturing or analyzing a frame.

        `consent_granted` is a one-operation acknowledgement supplied by a UI
        that has just obtained the user's permission (for example, browser
        camera permission). It does not persist consent for later operations.
        """
        if self.is_paused():
            return False, "Vision capture is paused by user privacy mode (VISION_PAUSED=1)."
        if not self.has_consent(scope) and not consent_granted:
            return False, "Vision capture requires explicit user consent."
        return True, None

    def begin_capture(self, source: str = "screen", *, consent_granted: bool = False) -> None:
        """Start a capture session and turn on the indicator for its lifetime."""
        scope = "camera" if source == "camera" else "screen"
        allowed, reason = self.can_capture(consent_granted=consent_granted, scope=scope)
        if not allowed:
            raise PermissionError(reason or "Vision capture is not permitted.")
        with self._indicator_lock:
            self._active_captures += 1
            first_capture = self._active_captures == 1
        if first_capture:
            self.emit_indicator(True, source)

    def end_capture(self, source: str = "screen") -> None:
        """End a capture session and clear the indicator after the last session."""
        with self._indicator_lock:
            self._active_captures = max(0, self._active_captures - 1)
            last_capture = self._active_captures == 0
        if last_capture:
            self.emit_indicator(False, source)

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
