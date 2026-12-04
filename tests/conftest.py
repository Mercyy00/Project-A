"""Global pytest configuration and test environment isolation.

Ensures:
1. Headless/CI environments never fail pytest collection due to missing X11 DISPLAY
   or optional hardware/audio packages (`sounddevice`, `pyautogui`, `PyQt6`).
2. GUI-only and optional-dependency tests skip gracefully when unavailable.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from unittest.mock import MagicMock

import pytest

# Force offscreen Qt and headless-safe defaults before test modules import GUI libs
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("VISION_PAUSED", "1")
os.environ.setdefault("GEMINI_API_KEY", "test-ci-placeholder-key")


def _has_module(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


# On headless Linux/CI without DISPLAY, stub X11-dependent GUI modules during collection
if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
    for _gui_mod in ("pyautogui", "mouseinfo", "pyscreeze", "pygetwindow"):
        if _gui_mod not in sys.modules:
            sys.modules[_gui_mod] = MagicMock()


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Gracefully skip GUI or optional-dependency tests when environment lacks them."""
    has_display = bool(sys.platform == "win32" or os.environ.get("DISPLAY"))
    has_sounddevice = _has_module("sounddevice")

    for item in items:
        if "gui" in item.keywords and not has_display:
            item.add_marker(pytest.mark.skip(reason="GUI display unavailable in headless environment"))
        if "optional_deps" in item.keywords and not has_sounddevice:
            item.add_marker(pytest.mark.skip(reason="Optional audio dependency (sounddevice) not installed"))
