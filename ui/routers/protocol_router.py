"""VAJRA Presentation Protocol REST router."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

router = APIRouter()

class ProtocolStartRequest(BaseModel):
    """Payload schema to start VAJRA Presentation Protocol (Stark Mode)."""

    audience: str = Field(default="class", max_length=60)
    chapter_index: int = Field(default=0, ge=0, le=10)
    rebuild: bool = False


class ProtocolActionRequest(BaseModel):
    """Payload schema to control an active VAJRA Protocol presentation."""

    action: str = Field(..., min_length=1, max_length=24)
    chapter_index: Optional[int] = Field(None, ge=0, le=10)


@router.get("/api/protocol/state")
async def get_vajra_protocol_state(prepare: bool = False) -> Dict[str, Any]:
    """Return current VAJRA Presentation Protocol state and optionally ensure PDF dossiers."""
    from core.protocol import VajraProtocolDirector

    director = VajraProtocolDirector.get_instance()
    if prepare and not director.get_state().get("chapters"):
        await asyncio.to_thread(director.ensure_dossiers, False)
    return director.get_state()


@router.post("/api/protocol/start")
async def start_vajra_protocol(req: ProtocolStartRequest = ProtocolStartRequest()) -> Dict[str, Any]:
    """Build curated showcase PDFs and activate full-stage VAJRA Presentation Protocol."""
    from core.protocol import VajraProtocolDirector

    director = VajraProtocolDirector.get_instance()
    presenter = current_user_state["name"] if current_user_state.get("is_known") else None
    state = await asyncio.to_thread(
        director.activate,
        audience=req.audience,
        presenter_name=presenter,
        chapter_index=req.chapter_index,
        rebuild=req.rebuild,
    )
    await _broadcast_protocol_event({"type": "protocol_activate", "state": state})
    return {"success": True, "state": state}


@router.post("/api/protocol/action")
async def control_vajra_protocol(req: ProtocolActionRequest) -> Dict[str, Any]:
    """Navigate or exit an active VAJRA Presentation Protocol session."""
    from core.protocol import VajraProtocolDirector

    director = VajraProtocolDirector.get_instance()
    act = req.action.strip().lower()
    if act in ("next", "next_slide", "next_chapter"):
        state = await asyncio.to_thread(director.next_chapter)
        await _broadcast_protocol_event({"type": "protocol_update", "state": state})
    elif act in ("prev", "previous", "back", "previous_slide", "prev_chapter"):
        state = await asyncio.to_thread(director.prev_chapter)
        await _broadcast_protocol_event({"type": "protocol_update", "state": state})
    elif act in ("jump", "goto", "chapter") and req.chapter_index is not None:
        state = await asyncio.to_thread(director.set_chapter, req.chapter_index)
        await _broadcast_protocol_event({"type": "protocol_update", "state": state})
    elif act in ("exit", "stop", "close"):
        state = await asyncio.to_thread(director.exit)
        await _broadcast_protocol_event({"type": "protocol_exit", "state": state})
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported protocol action '{req.action}'")
    return {"success": True, "state": state}


@router.get("/api/protocol/pdf/{filename}")
async def serve_vajra_protocol_pdf(filename: str) -> FileResponse:
    """Serve generated VAJRA Protocol PDF dossiers strictly from workspace/vajra_protocol."""
    from core.protocol import PROTOCOL_DIR

    safe_name = Path(filename).name
    if not safe_name.lower().endswith(".pdf") or safe_name != filename:
        raise HTTPException(status_code=400, detail="Invalid protocol PDF filename")
    base_dir = PROTOCOL_DIR.resolve()
    target = (base_dir / safe_name).resolve()
    if not target.is_relative_to(base_dir) or not target.is_file():
        raise HTTPException(status_code=404, detail="Protocol PDF not found")
    return FileResponse(
        str(target),
        media_type="application/pdf",
        headers={
            "Cache-Control": "no-cache",
            "Content-Disposition": f'inline; filename="{safe_name}"',
        },
    )
