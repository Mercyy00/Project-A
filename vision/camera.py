"""Physical-World Camera Vision Module for Project JARVIS.

Supports analyzing webcam frames (via optional OpenCV capture or uploaded/WebRTC
snapshots from the Electron HUD) using Google Gemini multimodal vision.
"""

from __future__ import annotations

import base64
from datetime import datetime
import io
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from PIL import Image

load_dotenv()
logger = logging.getLogger(__name__)

TEMP_VISION_DIR = Path("temp_vision")


def capture_webcam_frame(
    out_dir: str = "temp_vision",
    camera_index: int = 0,
    *,
    consent_granted: bool = False,
) -> str:
    """Capture a single frame from a local webcam if OpenCV is installed.

    Raises:
        RuntimeError: If OpenCV is unavailable or no webcam device responds.
    """
    from vision.privacy import vision_privacy_guard
    allowed, reason = vision_privacy_guard.can_capture(consent_granted=consent_granted, scope="camera")
    if not allowed:
        raise PermissionError(reason or "Camera capture is not permitted.")

    vision_privacy_guard.begin_capture("camera", consent_granted=consent_granted)
    try:
        try:
            import cv2  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "Local OpenCV (cv2) is not installed. Use the HUD Camera capture button to snap via WebRTC."
            ) from exc

        cap = cv2.VideoCapture(camera_index)
        if not cap or not cap.isOpened():
            raise RuntimeError(f"Could not open webcam device index {camera_index}.")
        try:
            ret, frame = cap.read()
            if not ret or frame is None:
                raise RuntimeError("Webcam returned an empty frame.")
            target = Path(out_dir)
            target.mkdir(parents=True, exist_ok=True)
            out_path = target / f"camera_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.jpg"
            cv2.imwrite(str(out_path), frame)
            return str(out_path.resolve())
        finally:
            cap.release()
    finally:
        vision_privacy_guard.end_capture("camera")


def _save_b64_frame(image_b64: str, out_dir: str = "temp_vision") -> str:
    """Decode a base64 / data-URL image string and save it safely as JPEG."""
    raw = (image_b64 or "").strip()
    if "," in raw and raw.startswith("data:"):
        raw = raw.split(",", 1)[1]
    img_bytes = base64.b64decode(raw)
    img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    out_path = target / f"camera_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.jpg"
    img.save(out_path, format="JPEG", quality=90)
    return str(out_path.resolve())


def analyze_camera_image(
    prompt: str = "Identify and explain what is shown in front of the camera. Transcribe any handwriting, equations, or diagrams clearly.",
    image_path: Optional[str] = None,
    image_b64: Optional[str] = None,
    consent_granted: bool = False,
) -> Dict[str, Any]:
    """Analyze a physical-world image from webcam or HUD snapshot using Gemini Vision.

    Args:
        prompt: Question or extraction instruction for the model.
        image_path: Optional path to an existing image file.
        image_b64: Optional base64-encoded JPEG/PNG or data URL.
        consent_granted: One-operation user acknowledgement for an authorized camera capture.

    Returns:
        Dict containing 'success', 'analysis', 'image_path', and 'model'.
    """
    from vision.privacy import vision_privacy_guard
    allowed, reason = vision_privacy_guard.can_capture(consent_granted=consent_granted, scope="camera")
    if not allowed:
        return {
            "success": False,
            "analysis": "",
            "image_path": None,
            "model": "",
            "error": reason or "Camera analysis requires explicit user consent.",
        }

    saved_path: Optional[str] = None
    try:
        if image_b64:
            saved_path = _save_b64_frame(image_b64)
        elif image_path and Path(image_path).is_file():
            saved_path = str(Path(image_path).resolve())
        else:
            saved_path = capture_webcam_frame(consent_granted=consent_granted)
    except Exception as exc:
        logger.debug("Camera frame capture/decode failed: %s", exc)
        return {
            "success": False,
            "analysis": "",
            "image_path": saved_path,
            "model": "",
            "error": f"Failed to decode or capture camera image: {exc}",
        }

    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key or api_key == "your_gemini_api_key_here":
        return {
            "success": False,
            "analysis": "",
            "image_path": saved_path,
            "model": "",
            "error": "GEMINI_API_KEY is not configured for camera analysis.",
        }

    model_name = os.getenv("VISION_MODEL") or os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"

    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        with Image.open(saved_path) as img:
            img_copy = img.copy()

        clean_prompt = (prompt or "").strip() or (
            "Identify and explain what is shown in front of the camera."
        )
        response = client.models.generate_content(
            model=model_name,
            contents=[clean_prompt, img_copy],
        )
        answer = (getattr(response, "text", None) or "").strip() or "No visual details detected."
        return {
            "success": True,
            "analysis": answer,
            "image_path": saved_path,
            "model": model_name,
        }
    except Exception as exc:
        logger.exception("Camera Gemini Vision request failed: %s", exc)
        return {
            "success": False,
            "analysis": "",
            "image_path": saved_path,
            "model": model_name,
            "error": f"Camera vision request failed: {exc}",
        }
