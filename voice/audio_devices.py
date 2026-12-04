"""Compatibility re-export of core.audio_devices.

`core/audio_devices.py` is the single authoritative implementation for audio
device discovery, probing, caching, and volume helpers. This module re-exports
its public API so callers importing `voice.audio_devices` share the exact same
implementation and cache without code duplication.
"""

from core.audio_devices import (
    DEFAULT_LABEL,
    DEFAULT_VALUE,
    configure,
    get_output_volume,
    list_devices,
    measure_input,
    play_tone,
    prefetch,
    resolve,
    set_output_volume,
)

__all__ = [
    "DEFAULT_LABEL",
    "DEFAULT_VALUE",
    "configure",
    "get_output_volume",
    "list_devices",
    "measure_input",
    "play_tone",
    "prefetch",
    "resolve",
    "set_output_volume",
]
