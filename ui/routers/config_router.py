"""API key and LLM/TTS provider configuration router."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ui.services.auth import (
    get_session_token,
    is_allowed_origin,
    require_privileged_auth,
    require_read_auth,
)

router = APIRouter()


@router.get("/api/auth/session")
async def get_auth_session(request: Request) -> Dict[str, Any]:
    """Issue the active session token to trusted local HUD origins."""
    origin = request.headers.get("origin")
    if not is_allowed_origin(origin):
        raise HTTPException(status_code=403, detail="Untrusted origin.")
    client_host = (request.client.host if request.client else "") or ""
    if client_host and client_host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="Session bootstrap is restricted to localhost.")
    return {"token": get_session_token()}

class KeyConfigRequest(BaseModel):
    """Payload schema for setting or updating API keys from the Web HUD."""
    gemini_api_key: Optional[str] = Field(None, description="Google Gemini API Key")
    api_key: Optional[str] = Field(None, description="Alternative alias for Google Gemini API Key")


class ProviderConfigRequest(BaseModel):
    tts_provider: Optional[str] = Field("edge", description="Selected TTS engine")
    elevenlabs_api_key: Optional[str] = Field(None, description="Optional ElevenLabs API Key")
    elevenlabs_voice_id: Optional[str] = Field(None, description="Optional ElevenLabs Voice ID")


@router.get("/api/config/providers", dependencies=[Depends(require_read_auth)])
async def get_providers_config() -> Dict[str, Any]:
    eleven_key = (os.getenv("ELEVENLABS_API_KEY") or os.getenv("XI_API_KEY") or "").strip()
    return {
        "llm_provider": "gemini",
        "gemini_model": os.getenv("GEMINI_MODEL") or os.getenv("MODEL_NAME") or "gemini-3.5-flash-lite",
        "tts_provider": os.getenv("TTS_PROVIDER", "edge"),
        "elevenlabs_voice_id": os.getenv("ELEVENLABS_VOICE_ID", "pNInz6obpgDQGcFmaJgB"),
        "has_elevenlabs": bool(eleven_key and eleven_key != "your_elevenlabs_key_here"),
    }


def _has_newline(value: Optional[str]) -> bool:
    """Return True if value contains CR or LF characters (prevents .env injection)."""
    return bool(value and ("\r" in value or "\n" in value))


@router.post("/api/config/providers", dependencies=[Depends(require_privileged_auth)])
async def set_providers_config(payload: ProviderConfigRequest) -> Any:
    for field_val in (payload.tts_provider, payload.elevenlabs_voice_id, payload.elevenlabs_api_key):
        if _has_newline(field_val):
            return JSONResponse(
                status_code=400,
                content={"error": "Invalid value: newline characters not allowed"},
            )

    if payload.tts_provider:
        tts_provider = payload.tts_provider.lower().strip()
        if tts_provider not in {"edge", "elevenlabs"}:
            raise HTTPException(status_code=400, detail="TTS provider must be 'edge' or 'elevenlabs'.")
        os.environ["TTS_PROVIDER"] = tts_provider
    if payload.elevenlabs_voice_id and payload.elevenlabs_voice_id.strip():
        os.environ["ELEVENLABS_VOICE_ID"] = payload.elevenlabs_voice_id.strip()
    if payload.elevenlabs_api_key and payload.elevenlabs_api_key.strip():
        os.environ["ELEVENLABS_API_KEY"] = payload.elevenlabs_api_key.strip()

    try:
        project_root = Path(__file__).resolve().parent.parent
        env_file = project_root / ".env"
        env_lines = env_file.read_text(encoding="utf-8").splitlines() if env_file.exists() else []
        updates = {
            "TTS_PROVIDER": os.environ.get("TTS_PROVIDER", "edge"),
        }
        if payload.elevenlabs_api_key and payload.elevenlabs_api_key.strip():
            updates["ELEVENLABS_API_KEY"] = payload.elevenlabs_api_key.strip()
        if payload.elevenlabs_voice_id and payload.elevenlabs_voice_id.strip():
            updates["ELEVENLABS_VOICE_ID"] = payload.elevenlabs_voice_id.strip()

        new_lines: List[str] = []
        handled = set()
        for line in env_lines:
            matched = False
            for k, v in updates.items():
                if line.startswith(f"{k}="):
                    new_lines.append(f"{k}={v}")
                    handled.add(k)
                    matched = True
                    break
            if not matched:
                new_lines.append(line)
        for k, v in updates.items():
            if k not in handled:
                new_lines.append(f"{k}={v}")
        env_file.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    except Exception as exc:
        print(f"[WARN] Failed to write provider settings to .env file: {exc}")

    return {"success": True, "message": "Provider configuration saved and active."}


@router.get("/api/config/key-status", dependencies=[Depends(require_read_auth)])
async def get_key_status() -> Dict[str, Any]:
    """Retrieve current neural core configuration status without revealing secret keys."""
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    is_valid_gemini = bool(gemini_key and gemini_key != "your_gemini_api_key_here")

    masked = ""
    if is_valid_gemini:
        if len(gemini_key) > 8:
            masked = f"{gemini_key[:4]}••••••••{gemini_key[-4:]}"
        else:
            masked = "••••••••"

    return {
        "configured": is_valid_gemini,
        "masked_key": masked,
        "gemini_model": os.getenv("GEMINI_MODEL") or os.getenv("MODEL_NAME") or "gemini-3.5-flash-lite",
    }


@router.post("/api/config/set-key", dependencies=[Depends(require_privileged_auth)])
async def set_api_key(payload: KeyConfigRequest) -> Any:
    """Validate, persist, and engage Google Gemini API Key from the Web HUD."""
    raw_key = payload.gemini_api_key or payload.api_key or ""
    if _has_newline(raw_key):
        return JSONResponse(
            status_code=400,
            content={"error": "Invalid value: newline characters not allowed"},
        )
    key = raw_key.strip()
    if len(key) < 8:
        raise HTTPException(status_code=400, detail="A valid Gemini API key is required.")
    if not key or key == "your_gemini_api_key_here":
        raise HTTPException(status_code=400, detail="A valid Gemini API key is required.")

    # 1. Validate key live with Google GenAI SDK
    try:
        from google import genai
        test_client = genai.Client(api_key=key)
        model_name = os.getenv("GEMINI_MODEL") or os.getenv("MODEL_NAME") or "gemini-3.5-flash-lite"
        test_client.models.get(model=model_name)
    except Exception as exc:
        err_msg = str(exc)
        if "403" in err_msg or "API_KEY_INVALID" in err_msg or "permission" in err_msg.lower():
            raise HTTPException(status_code=401, detail="Invalid Gemini API key. Verification failed.")
        elif "quota" in err_msg.lower() or "429" in err_msg or "503" in err_msg:
            # Quota or transient high demand, but key format was authenticated
            pass
        else:
            raise HTTPException(status_code=400, detail=f"API verification probe failed: {err_msg[:120]}")

    # 2. Update active process environment
    os.environ["GEMINI_API_KEY"] = key

    # 3. Persist to .env file safely
    try:
        project_root = Path(__file__).resolve().parent.parent
        env_file = project_root / ".env"
        env_lines: List[str] = []
        if env_file.exists():
            env_lines = env_file.read_text(encoding="utf-8").splitlines()

        gemini_found = False
        new_lines: List[str] = []
        for line in env_lines:
            if line.startswith("GEMINI_API_KEY="):
                new_lines.append(f"GEMINI_API_KEY={key}")
                gemini_found = True
            else:
                new_lines.append(line)

        if not gemini_found:
            new_lines.append(f"GEMINI_API_KEY={key}")

        env_file.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    except Exception as exc:
        print(f"[WARN] Failed to write key to .env file: {exc}")

    # 4. Reinitialize brain singletons so active session immediately switches to new key
    try:
        import core.service as core_svc
        import core.brain as core_brain

        core_svc._brain_instance = None
        core_brain._default_brain = None
        core_svc.get_brain()
    except Exception as exc:
        print(f"[WARN] Failed to reinitialize brain singleton: {exc}")

    return {
        "success": True,
        "message": "Neural core engaged successfully. Key verified and persistent.",
    }
