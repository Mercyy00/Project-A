"""Regression tests for opt-in vision consent and capture indicator lifecycle."""
from __future__ import annotations

import pytest
from PIL import Image

from vision.privacy import VisionPrivacyGuard, vision_privacy_guard
from vision.screen import describe_screen
from vision.camera import analyze_camera_image


def test_vision_consent_is_denied_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VISION_PAUSED", "0")
    guard = VisionPrivacyGuard()
    allowed, reason = guard.can_capture()
    assert allowed is False
    assert "explicit user consent" in (reason or "").lower()


def test_vision_consent_can_be_granted_and_revoked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VISION_PAUSED", "0")
    guard = VisionPrivacyGuard()
    guard.grant_consent("screen")
    assert guard.can_capture() == (True, None)
    assert guard.can_capture(scope="camera")[0] is False
    guard.revoke_consent("screen")
    assert guard.can_capture()[0] is False


def test_pause_overrides_one_operation_consent(monkeypatch: pytest.MonkeyPatch) -> None:
    guard = VisionPrivacyGuard()
    monkeypatch.setenv("VISION_PAUSED", "1")
    allowed, reason = guard.can_capture(consent_granted=True)
    assert allowed is False
    assert "paused" in (reason or "").lower()


def test_capture_indicator_clears_after_capture_session(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VISION_PAUSED", "0")
    guard = VisionPrivacyGuard()
    guard.grant_consent("screen")
    events: list[tuple[bool, str]] = []
    guard.register_indicator(lambda active, source: events.append((active, source)))

    guard.begin_capture("screen")
    assert guard.capture_active is True
    guard.end_capture("screen")

    assert events == [(True, "screen"), (False, "screen")]
    assert guard.capture_active is False


def test_existing_screenshot_cannot_bypass_missing_consent(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setenv("VISION_PAUSED", "0")
    image_path = tmp_path / "existing.png"
    Image.new("RGB", (8, 8), "white").save(image_path)

    vision_privacy_guard.revoke_consent("screen")
    with pytest.raises(PermissionError, match="explicit user consent"):
        describe_screen("Describe this image", screenshot_path=str(image_path))


def test_camera_analysis_requires_explicit_consent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VISION_PAUSED", "0")
    vision_privacy_guard.revoke_consent("camera")
    result = analyze_camera_image(image_b64="not-used-without-consent")
    assert result["success"] is False
    assert "explicit user consent" in result["error"].lower()


def test_screen_consent_does_not_grant_camera_consent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VISION_PAUSED", "0")
    guard = VisionPrivacyGuard()
    guard.grant_consent("screen")
    assert guard.can_capture(scope="screen")[0] is True
    assert guard.can_capture(scope="camera")[0] is False
    assert guard.can_capture(consent_granted=True, scope="camera") == (True, None)


def test_screen_capture_indicator_is_cleared_when_capture_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vision import screen

    monkeypatch.setenv("VISION_PAUSED", "0")
    vision_privacy_guard.grant_consent("screen")
    events: list[tuple[bool, str]] = []
    monkeypatch.setattr(vision_privacy_guard, "_indicator_listeners", [])
    vision_privacy_guard.register_indicator(lambda active, source: events.append((active, source)))

    class BrokenCapture:
        def __enter__(self):
            raise OSError("simulated capture failure")
        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(screen, "_ensure_desktop_access", lambda: None)
    monkeypatch.setattr(screen.mss, "MSS", BrokenCapture)
    with pytest.raises(RuntimeError, match="Failed to capture screenshot"):
        screen.take_screenshot()

    assert events[-2:] == [(True, "screen"), (False, "screen")]
    assert vision_privacy_guard.capture_active is False
    vision_privacy_guard.revoke_consent("screen")


def test_screen_consent_cannot_authorize_camera_analysis(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VISION_PAUSED", "0")
    vision_privacy_guard.grant_consent("screen")
    vision_privacy_guard.revoke_consent("camera")
    result = analyze_camera_image(image_b64="not-used-without-camera-consent")
    assert result["success"] is False
    assert "explicit user consent" in result["error"].lower()
    vision_privacy_guard.revoke_consent("screen")
