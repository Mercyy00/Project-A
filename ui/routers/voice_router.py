"""Text-to-Speech and Speech-to-Text REST router."""

from __future__ import annotations

import logging
import os
from pathlib import Path
import time
import uuid

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/api/tts")
async def get_neural_tts(
    text: str = Query(..., min_length=1, description="Text to synthesize to speech"),
    lang: Optional[str] = Query(None, description="Language code: en, hi, or mr"),
) -> FileResponse:
    """Generate and stream high-fidelity Microsoft Edge Neural TTS audio (.mp3).

    Provides crystal-clear, loud, natural neural speech in English (GuyNeural/PrabhatNeural),
    Hindi (MadhurNeural), or Marathi (ManoharNeural) directly to the Web HUD.
    """
    try:
        clean_text = re.sub(r"```[\s\S]*?```", "Code block output attached.", text)
        clean_text = re.sub(r"https?://\S+", "link", clean_text)
        clean_text = re.sub(r"[*_#`~>\[\]]", "", clean_text).strip()
        if not clean_text:
            raise HTTPException(status_code=400, detail="Empty text after sanitization")

        # Attempt high-fidelity generation via voice.tts speaker
        try:
            from voice.tts import get_speaker
            speaker = get_speaker()
            audio_path = await speaker.speak_to_file_async(clean_text, lang=lang)
            if audio_path and os.path.isfile(audio_path):
                return FileResponse(
                    audio_path,
                    media_type="audio/mpeg",
                    headers={
                        "Cache-Control": "no-cache",
                        "Content-Disposition": "inline; filename=speech.mp3",
                    },
                )
        except Exception as speaker_err:
            print(f"[INFO] voice.tts speaker fallback: {speaker_err}")

        # Direct edge-tts fallback
        import edge_tts
        temp_dir = Path("temp_audio")
        temp_dir.mkdir(parents=True, exist_ok=True)
        file_name = f"speech_{int(time.time() * 1000)}.mp3"
        out_path = temp_dir / file_name

        voice = "en-IN-PrabhatNeural"
        if lang == "hi" or any("\u0900" <= c <= "\u097F" for c in clean_text):
            voice = "hi-IN-MadhurNeural"
        elif lang == "mr":
            voice = "mr-IN-ManoharNeural"

        communicate = edge_tts.Communicate(clean_text, voice)
        await communicate.save(str(out_path))

        if out_path.is_file():
            return FileResponse(
                str(out_path.resolve()),
                media_type="audio/mpeg",
                headers={
                    "Cache-Control": "no-cache",
                    "Content-Disposition": "inline; filename=speech.mp3",
                },
            )

        raise HTTPException(status_code=500, detail="Neural audio generation failed")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"TTS synthesis error: {str(exc)}",
        ) from exc


@router.post("/api/stt")
async def transcribe_audio_stream(request: Request, language: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Transcribe raw audio stream (WebM/WAV) using local faster-whisper STT."""
    try:
        from voice.stt import get_transcriber
        import tempfile

        audio_bytes = await request.body()
        if not audio_bytes or len(audio_bytes) < 64:
            raise HTTPException(status_code=400, detail="Audio buffer is empty")

        content_type = request.headers.get("content-type", "audio/webm").lower()
        if "wav" in content_type:
            suffix = ".wav"
        elif "mp3" in content_type:
            suffix = ".mp3"
        elif "mp4" in content_type or "m4a" in content_type:
            suffix = ".mp4"
        else:
            suffix = ".webm"

        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(audio_bytes)
            tmp_path = Path(tmp.name)

        try:
            transcriber = get_transcriber()
            language_hint = language if language in {"en", "hi", "mr"} else None
            result = transcriber.transcribe_file(tmp_path, language=language_hint)
            return {
                "success": True,
                "text": result.get("text", "").strip(),
                "language": result.get("language", "en"),
            }
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except Exception:
                    pass
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Whisper STT processing error: {str(exc)}",
        ) from exc
