"""Authoritative Voice Subsystem Public API for Project JARVIS (VAJRA).

All interfaces (`main.py`, `ui/`, `core/`) should consume voice capabilities
through `voice/` rather than duplicating audio, STT, TTS, or echo logic.
"""

from __future__ import annotations

from voice.audio_devices import (
    DEFAULT_LABEL,
    DEFAULT_VALUE,
    list_devices as list_audio_devices,
    measure_input,
    play_tone,
    prefetch as prefetch_audio_devices,
    resolve as resolve_audio_device,
)
from voice.echo import EchoGuard
from voice.gemini_live import GeminiLiveEngine
from voice.lang import detect_language

__all__ = [
    "DEFAULT_LABEL",
    "DEFAULT_VALUE",
    "EchoGuard",
    "GeminiLiveEngine",
    "detect_language",
    "list_audio_devices",
    "measure_input",
    "play_tone",
    "prefetch_audio_devices",
    "resolve_audio_device",
]
