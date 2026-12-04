"""System, telemetry, tools, files, briefing, missions, camera, clipboard, and HUD static routes."""

from __future__ import annotations

import asyncio
import datetime
import logging
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import uuid
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse
import psutil
from pydantic import BaseModel, Field

from memory.db import check_db_health
from tools.safety import is_path_safe
from ui.services.auth import require_privileged_auth, require_read_auth
from ui.services.chat_service import (
    BLOCKED_EXT,
    MAX_UPLOAD_BYTES,
    UPLOAD_DIR,
    memory_manager,
)
from ui.services.upload_security import validate_and_quarantine_upload

logger = logging.getLogger(__name__)
router = APIRouter()

_OPEN_FILE_ALLOWLIST: set[str] = {
    ".pdf", ".txt", ".md", ".png", ".jpg", ".jpeg", ".docx", ".xlsx", ".pptx", ".csv"
}
_ORG_CATEGORY_MAP: Dict[str, Tuple[str, ...]] = {
    "Documents": (".pdf", ".docx", ".doc", ".pptx", ".ppt", ".txt", ".md", ".rtf"),
    "Spreadsheets_Data": (".xlsx", ".xls", ".csv", ".json", ".xml"),
    "Images": (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"),
    "Media": (".mp3", ".wav", ".ogg", ".mp4", ".mov", ".mkv"),
    "Archives": (".zip", ".tar", ".gz", ".7z", ".rar"),
}


def _category_for_ext(ext: str) -> str:
    low = ext.lower()
    for folder_name, exts in _ORG_CATEGORY_MAP.items():
        if low in exts:
            return folder_name
    return ""
UI_DIR = Path(__file__).resolve().parent.parent
INDEX_HTML = UI_DIR / "index.html"


@router.post("/api/upload", dependencies=[Depends(require_privileged_auth)])
async def upload_file(file: UploadFile = File(...)) -> Dict[str, Any]:
    """Validate MIME/signature/size and quarantine uploaded attachments."""
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File too large (max 25 MB)")
    res = validate_and_quarantine_upload(
        filename=file.filename or "upload.bin",
        content_type=file.content_type or "application/octet-stream",
        data=data,
    )
    return {
        "name": res["original_name"],
        "internal_name": res["internal_name"],
        "path": res["path"],
        "size": res["size"],
        "mime": res["mime_type"],
        "quarantined": res["quarantined"],
        "sha256": res["sha256"],
    }


def _serve_authenticated_file(base_dir: Path, file_path: str) -> FileResponse:
    """Serve a private file only after path-safety validation (auth enforced by router)."""
    base_resolved = base_dir.resolve()
    candidate = (base_resolved / file_path).resolve()
    if not str(candidate).startswith(str(base_resolved)) or not is_path_safe(str(candidate)):
        raise HTTPException(status_code=403, detail="Access denied.")
    if not candidate.exists() or not candidate.is_file():
        raise HTTPException(status_code=404, detail="File not found.")
    return FileResponse(str(candidate))


@router.get("/api/files/{area}/{file_path:path}", dependencies=[Depends(require_read_auth)])
async def download_private_file(area: str, file_path: str) -> FileResponse:
    """Authenticated download endpoint for private workspace and temp_vision files."""
    roots = {"workspace": Path("workspace"), "temp_vision": Path("temp_vision")}
    base = roots.get(area)
    if base is None:
        raise HTTPException(status_code=404, detail="Unknown file area.")
    return _serve_authenticated_file(base, file_path)


@router.get("/workspace/{file_path:path}", dependencies=[Depends(require_read_auth)])
async def get_workspace_file(file_path: str) -> FileResponse:
    """Authenticated replacement for static /workspace mount."""
    return _serve_authenticated_file(Path("workspace"), file_path)


@router.get("/temp_vision/{file_path:path}", dependencies=[Depends(require_read_auth)])
async def get_temp_vision_file(file_path: str) -> FileResponse:
    """Authenticated replacement for static /temp_vision mount."""
    return _serve_authenticated_file(Path("temp_vision"), file_path)


@router.get("/health", status_code=status.HTTP_200_OK)
async def health_check() -> Dict[str, str]:
    """Healthcheck endpoint reporting server and database connection status."""
    try:
        is_connected = await check_db_health()
        if not is_connected:
            await init_db()
            is_connected = await check_db_health()

        if is_connected:
            return {"status": "healthy", "db": "connected"}

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "degraded", "db": "disconnected"},
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Health check failed: {str(exc)}",
        ) from exc


@router.get("/api/telemetry", dependencies=[Depends(require_read_auth)])
async def get_telemetry() -> Dict[str, Any]:
    """Call Abhijit's GetSystemStatsTool to verify module interop and return live stats."""
    try:
        from tools.system_tools import GetSystemStatsTool

        tool = GetSystemStatsTool()
        result = tool.run()
        stats = result.data or {}
        cpu = stats.get("cpu_percent") or stats.get("cpu_usage_percent") or 0.0
        memory = stats.get("ram_usage_percent") or stats.get("ram_used_pct") or 0.0
        battery = stats.get("battery_pct") if stats.get("battery_pct") is not None else 100
        return {
            "success": result.success,
            "data": result.data,
            "cpu": cpu,
            "memory": memory,
            "battery": battery,
            "cpu_percent": cpu,
            "ram_percent": memory,
            "message": result.message,
        }
    except Exception as exc:
        return {
            "success": False,
            "data": None,
            "cpu": 0.0,
            "memory": 0.0,
            "battery": 100,
            "message": f"Telemetry unavailable: {str(exc)}",
        }


def _categorize_tool(name: str, desc: str) -> Tuple[str, str]:
    """Infer a concise UI category and icon identifier for a registered tool."""
    lower = f"{name} {desc}".lower()
    if any(k in lower for k in ("camera", "screen", "vision", "ocr", "visual", "image")):
        return "Vision", "camera"
    if any(k in lower for k in ("pdf", "docx", "pptx", "document", "creator", "report", "website")):
        return "Creator", "doc"
    if any(k in lower for k in ("mail", "email", "whatsapp", "telegram", "message", "sms", "notify")):
        return "Comms", "message"
    if any(k in lower for k in ("memory", "note", "skill", "remember", "recall")):
        return "Memory", "memory"
    if any(k in lower for k in ("web", "search", "browser", "url", "weather", "news", "youtube")):
        return "Web", "search"
    if any(k in lower for k in ("system", "cpu", "ram", "battery", "volume", "brightness", "process", "stat")):
        return "System", "telemetry"
    if any(k in lower for k in ("open_app", "launch", "automation", "shell", "command", "file", "folder")):
        return "Automation", "terminal"
    return "Utility", "app"


@router.get("/api/tools", dependencies=[Depends(require_read_auth)])
async def get_tools() -> List[Dict[str, Any]]:
    """Return live catalog of registered JARVIS tools enriched with category and parameter metadata."""
    catalog: List[Dict[str, Any]] = []
    try:
        from tools.registry import TOOL_REGISTRY, auto_load_module_tools
        if len(TOOL_REGISTRY) < 5:
            auto_load_module_tools()
        for tool_name, tool_obj in sorted(TOOL_REGISTRY.items()):
            desc = getattr(tool_obj, "description", "") or f"Run {tool_name}"
            params = getattr(tool_obj, "parameters", None)
            category, icon = _categorize_tool(tool_name, desc)
            catalog.append({
                "id": tool_name,
                "name": tool_name.replace("_", " ").title(),
                "description": desc.strip(),
                "icon": icon,
                "category": category,
                "parameters": params if isinstance(params, dict) else {},
            })
    except Exception as exc:
        logger.debug("Failed to read TOOL_REGISTRY cleanly: %s", exc)

    if catalog:
        return catalog

    return [
        {
            "id": "open_app",
            "name": "Open Application",
            "description": "Launch any installed application",
            "icon": "app",
            "category": "Automation",
            "parameters": {},
        },
        {
            "id": "file_ops",
            "name": "File Operations",
            "description": "Read, write, delete files",
            "icon": "files",
            "category": "Automation",
            "parameters": {},
        },
        {
            "id": "system_info",
            "name": "System Info",
            "description": "Get CPU, RAM, battery, OS info",
            "icon": "telemetry",
            "category": "System",
            "parameters": {},
        },
        {
            "id": "web_search",
            "name": "Web Search",
            "description": "Search the internet for information",
            "icon": "search",
            "category": "Web",
            "parameters": {},
        },
        {
            "id": "analyze_camera",
            "name": "Camera Vision",
            "description": "See through the webcam and explain objects, notes, or code",
            "icon": "camera",
            "category": "Vision",
            "parameters": {},
        },
        {
            "id": "automation",
            "name": "Automation",
            "description": "Execute system commands (with confirmation)",
            "icon": "terminal",
            "category": "Automation",
            "parameters": {},
        },
    ]


@router.post("/api/open-file", dependencies=[Depends(require_privileged_auth)])
async def api_open_file(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Open a file using the system default application.

    Only allows safe, document-type extensions to prevent arbitrary code execution.
    """
    file_path = str(payload.get("file_path", "")).strip()
    if not file_path:
        raise HTTPException(status_code=400, detail="file_path required")
    try:
        from tools.safety import is_path_safe
        target = Path(file_path).resolve()
        # Extension allowlist — block executables and scripts
        if target.suffix.lower() not in _OPEN_FILE_ALLOWLIST:
            raise HTTPException(
                status_code=403,
                detail=f"File type '{target.suffix}' is not permitted. Allowed: {sorted(_OPEN_FILE_ALLOWLIST)}"
            )
        # Path safety check via tools.safety.is_path_safe
        if not is_path_safe(str(target)):
            raise HTTPException(status_code=403, detail="Access to this path is not permitted.")
        if not target.exists():
            return {"success": False, "message": f"File does not exist: {file_path}"}
        if os.name == "nt":
            os.startfile(str(target))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])
        return {"success": True, "message": f"Opened {target.name}"}
    except HTTPException:
        raise
    except Exception as exc:
        return {"success": False, "message": f"Failed to open file: {exc}"}


class MissionRequest(BaseModel):
    """Payload schema to queue an asynchronous background mission."""

    prompt: str = Field(..., min_length=1, max_length=4000)
    title: Optional[str] = Field(None, max_length=120)
    attachments: List[str] = Field(default_factory=list)


class VisionConsentRequest(BaseModel):
    """Explicit user choice to allow or revoke session-scoped vision consent."""

    granted: bool
    scope: Literal["screen", "camera"] = "screen"


class CameraAnalyzeRequest(BaseModel):
    """Payload schema to analyze a webcam frame captured in the HUD or local camera."""

    prompt: str = Field(
        default="Identify the main objects, text, or scene clearly in 2-3 concise sentences.",
        min_length=1,
        max_length=1000,
    )
    image_b64: Optional[str] = None
    image_path: Optional[str] = None
    consent_granted: bool = Field(
        default=False,
        description="Explicit acknowledgement that the user granted camera permission in the HUD.",
    )


class OrganizeRequest(BaseModel):
    """Payload schema for automated file organization sentinel."""

    target: str = Field(default="workspace", description="Target folder: 'workspace' or 'downloads'")
    dry_run: bool = Field(default=False, description="Preview moves without modifying files")


def _build_briefing_greeting() -> Tuple[str, str]:
    """Return time-of-day greeting label and salutation for Jayesh."""
    hour = datetime.datetime.now().hour
    if 5 <= hour < 12:
        return "Good morning, Jayesh.", "Morning"
    if 12 <= hour < 17:
        return "Good afternoon, Jayesh.", "Afternoon"
    if 17 <= hour < 22:
        return "Good evening, Jayesh.", "Evening"
    return "Late night systems nominal, Jayesh.", "Night"


@router.get("/api/briefing", dependencies=[Depends(require_read_auth)])
async def get_briefing() -> Dict[str, Any]:
    """Build a proactive system, memory, and workspace readiness briefing."""
    greeting, time_label = _build_briefing_greeting()
    telemetry_summary: Dict[str, Any] = {"cpu": 0.0, "memory": 0.0, "battery": 100}
    try:
        from tools.system_tools import GetSystemStatsTool
        stats = GetSystemStatsTool().run().data or {}
        telemetry_summary = {
            "cpu": stats.get("cpu_percent") or stats.get("cpu_usage_percent") or 0.0,
            "memory": stats.get("ram_usage_percent") or stats.get("ram_used_pct") or 0.0,
            "battery": stats.get("battery_pct") if stats.get("battery_pct") is not None else 100,
        }
    except Exception:
        pass

    notes_count = 0
    recent_note_title = None
    try:
        notes = await memory_manager.list_notes(limit=5)
        notes_count = len(notes)
        if notes:
            recent_note_title = notes[0].get("title")
    except Exception:
        pass

    recent_docs: List[str] = []
    try:
        ws = Path("workspace")
        if ws.exists():
            doc_files = sorted(
                [p for p in ws.rglob("*") if p.is_file() and p.suffix.lower() in _OPEN_FILE_ALLOWLIST and "uploads" not in p.parts],
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )[:4]
            recent_docs = [p.name for p in doc_files]
    except Exception:
        pass

    missions_active = 0
    try:
        from core.missions import MissionRunner
        missions = MissionRunner.get_instance().list_missions(limit=20)
        missions_active = sum(1 for m in missions if m.get("status") in ("queued", "running"))
    except Exception:
        pass

    highlights: List[str] = [
        f"CPU at {round(float(telemetry_summary['cpu']))}%, RAM {round(float(telemetry_summary['memory']))}%.",
    ]
    if recent_note_title:
        highlights.append(f"Latest memory note: {recent_note_title}")
    if recent_docs:
        highlights.append(f"Recent files ready: {', '.join(recent_docs[:2])}")
    if missions_active:
        highlights.append(f"{missions_active} background mission(s) active.")

    return {
        "greeting": greeting,
        "time_label": time_label,
        "telemetry": telemetry_summary,
        "notes_count": notes_count,
        "recent_documents": recent_docs,
        "missions_active": missions_active,
        "highlights": highlights,
    }


@router.get("/api/missions", dependencies=[Depends(require_read_auth)])
async def list_missions(limit: int = Query(20, ge=1, le=100)) -> Dict[str, Any]:
    """Return recent and active background missions."""
    try:
        from core.missions import MissionRunner
        missions = MissionRunner.get_instance().list_missions(limit=limit)
        return {"missions": missions}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to list missions: {exc}") from exc


@router.post("/api/missions", dependencies=[Depends(require_privileged_auth)])
async def create_mission(req: MissionRequest) -> Dict[str, Any]:
    """Launch a non-blocking background JARVIS mission and broadcast live updates."""
    try:
        from core.missions import MissionRunner
        valid_att = _valid_attachments(req.attachments)
        mission = MissionRunner.get_instance().start_mission(
            prompt=req.prompt,
            title=req.title,
            source="hud_api",
            attachments=valid_att,
            loop=asyncio.get_running_loop(),
        )
        return {"success": True, "mission": mission}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to start mission: {exc}") from exc


@router.post("/api/vision/consent", dependencies=[Depends(require_privileged_auth)])
async def api_vision_consent(req: VisionConsentRequest) -> Dict[str, Any]:
    """Grant or revoke screen or camera consent for this running session."""
    from vision.privacy import vision_privacy_guard

    if req.granted:
        vision_privacy_guard.grant_consent(req.scope)
    else:
        vision_privacy_guard.revoke_consent(req.scope)
    return {
        "success": True,
        "scope": req.scope,
        "consent_granted": vision_privacy_guard.has_consent(req.scope),
    }


@router.post("/api/camera/analyze", dependencies=[Depends(require_privileged_auth)])
async def api_camera_analyze(req: CameraAnalyzeRequest) -> Dict[str, Any]:
    """Analyze a webcam snapshot uploaded from the HUD or captured locally via Gemini Vision."""
    try:
        if not req.consent_granted:
            raise HTTPException(
                status_code=403,
                detail="Camera analysis requires explicit user consent. Open the camera and grant browser permission first.",
            )
        if req.image_path:
            from tools.safety import is_path_safe
            if not is_path_safe(req.image_path):
                raise HTTPException(status_code=403, detail="Unsafe image_path supplied.")

        from vision.camera import analyze_camera_image
        result = await asyncio.to_thread(
            analyze_camera_image,
            prompt=req.prompt,
            image_path=req.image_path,
            image_b64=req.image_b64,
            consent_granted=req.consent_granted,
        )
        return result
    except HTTPException:
        raise
    except Exception as exc:
        return {"success": False, "analysis": "", "error": f"Camera analysis failed: {exc}"}


def _read_clipboard_text_sync() -> str:
    """Safely read plain text from the OS clipboard without crashing headless runs."""
    try:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        try:
            text = root.clipboard_get()
        except Exception:
            text = ""
        root.destroy()
        return str(text or "")
    except Exception:
        if os.name == "nt":
            try:
                out = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
                    capture_output=True,
                    text=True,
                    timeout=3,
                    check=False,
                )
                return out.stdout or ""
            except Exception:
                return ""
        return ""


def _classify_clipboard_content(text: str) -> Dict[str, Any]:
    """Detect clipboard content category and propose smart one-click actions."""
    stripped = text.strip()
    if not stripped:
        return {
            "has_content": False,
            "kind": "empty",
            "preview": "",
            "suggested_actions": [],
        }

    preview = stripped[:240] + ("..." if len(stripped) > 240 else "")
    actions: List[Dict[str, str]] = []
    kind = "text"

    if re.match(r"^https?://\S+$", stripped, re.IGNORECASE):
        kind = "url"
        actions = [
            {"label": "Summarize Link", "prompt": f"Summarize and inspect this URL: {stripped}"},
            {"label": "Save to Notes", "prompt": f"Save a note titled 'Bookmarked URL' with content: {stripped}"},
        ]
    elif "Traceback (most recent call last):" in stripped or re.search(r"\b(Error|Exception|SyntaxError|TypeError|ValueError):", stripped):
        kind = "error_log"
        actions = [
            {"label": "Debug Error", "prompt": f"Diagnose and fix this error:\n```\n{stripped[:1500]}\n```"},
            {"label": "Explain Cause", "prompt": f"Explain why this error occurs in simple terms:\n{stripped[:1200]}"},
        ]
    elif (stripped.startswith("{") and stripped.endswith("}")) or (stripped.startswith("[") and stripped.endswith("]")):
        kind = "json"
        actions = [
            {"label": "Explain JSON", "prompt": f"Explain and summarize this JSON structure:\n```json\n{stripped[:1500]}\n```"},
            {"label": "Convert to Table", "prompt": f"Convert this JSON data into a clean Markdown table:\n{stripped[:1500]}"},
        ]
    elif any(tok in stripped for tok in ("def ", "class ", "import ", "function ", "const ", "=>", "SELECT ")):
        kind = "code"
        actions = [
            {"label": "Review & Refactor", "prompt": f"Review this code snippet for bugs and improvements:\n```\n{stripped[:1500]}\n```"},
            {"label": "Explain Code", "prompt": f"Explain what this code does step by step:\n```\n{stripped[:1500]}\n```"},
        ]
    else:
        actions = [
            {"label": "Summarize Text", "prompt": f"Summarize this clearly into bullet points:\n{stripped[:1500]}"},
            {"label": "Turn Into PDF Report", "prompt": f"Create a clean PDF report based on this content:\n{stripped[:1500]}"},
        ]

    return {
        "has_content": True,
        "kind": kind,
        "length": len(stripped),
        "preview": preview,
        "suggested_actions": actions,
    }


@router.get("/api/clipboard/analyze", dependencies=[Depends(require_read_auth)])
async def api_clipboard_analyze() -> Dict[str, Any]:
    """Read the Windows clipboard and classify its content for contextual HUD actions."""
    srv = sys.modules.get("ui.server")
    reader = getattr(srv, "_read_clipboard_text_sync", _read_clipboard_text_sync) if srv else _read_clipboard_text_sync
    text = reader()
    return _classify_clipboard_content(text)


@router.post("/api/sentinel/organize", dependencies=[Depends(require_privileged_auth)])
async def api_sentinel_organize(req: OrganizeRequest) -> Dict[str, Any]:
    """Safely organize cluttered files in workspace/ or ~/Downloads into clean category folders."""
    target_key = req.target.strip().lower()
    if target_key == "workspace":
        base_dir = Path("workspace").resolve()
        dest_root = base_dir / "organized"
    elif target_key == "downloads":
        base_dir = (Path.home() / "Downloads").resolve()
        dest_root = base_dir / "Organized"
    else:
        raise HTTPException(status_code=400, detail="target must be 'workspace' or 'downloads'")

    if not base_dir.exists() or not base_dir.is_dir():
        return {"success": True, "moved": [], "count": 0, "message": f"{base_dir} does not exist yet."}

    try:
        from tools.safety import is_path_safe
        if target_key == "workspace" and not is_path_safe(str(base_dir)):
            raise HTTPException(status_code=403, detail="Workspace path rejected by safety guard.")

        moved: List[Dict[str, str]] = []
        for item in base_dir.iterdir():
            if not item.is_file() or item.is_symlink() or item.name.startswith("."):
                continue
            category = _category_for_ext(item.suffix)
            if not category:
                continue
            target_dir = dest_root / category
            dest_path = target_dir / item.name
            if dest_path.exists():
                stem = item.stem
                dest_path = target_dir / f"{stem}_{int(time.time())}{item.suffix}"

            if not req.dry_run:
                target_dir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(item), str(dest_path))

            moved.append({"file": item.name, "category": category, "destination": str(dest_path)})

        action_word = "Would organize" if req.dry_run else "Organized"
        return {
            "success": True,
            "dry_run": req.dry_run,
            "target": target_key,
            "count": len(moved),
            "moved": moved,
            "message": f"{action_word} {len(moved)} file(s) in {target_key}.",
        }
    except HTTPException:
        raise
    except Exception as exc:
        return {"success": False, "moved": [], "count": 0, "message": f"Organization failed: {exc}"}


@router.get("/", response_class=HTMLResponse)
async def serve_hud() -> HTMLResponse:
    """Serve the futuristic Jarvis Web HUD client interface with embedded session token."""
    if INDEX_HTML.exists():
        from ui.services.auth import get_session_token

        html = INDEX_HTML.read_text(encoding="utf-8")
        meta = f'<meta name="vajra-session-token" content="{get_session_token()}">'
        html = html.replace("<head>", f"<head>\n  {meta}", 1)
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})
    raise HTTPException(status_code=404, detail="HUD index.html not found")


@router.get("/manifest.json")
async def serve_manifest() -> FileResponse:
    manifest_file = UI_DIR / "manifest.json"
    if manifest_file.exists():
        return FileResponse(manifest_file, media_type="application/manifest+json")
    raise HTTPException(status_code=404, detail="manifest.json not found")


@router.get("/sw.js")
async def serve_sw() -> FileResponse:
    sw_file = UI_DIR / "sw.js"
    if sw_file.exists():
        return FileResponse(sw_file, media_type="application/javascript")
    raise HTTPException(status_code=404, detail="sw.js not found")


@router.get("/icon.svg")
async def serve_icon() -> FileResponse:
    icon_file = UI_DIR / "icon.svg"
    if icon_file.exists():
        return FileResponse(icon_file, media_type="image/svg+xml")
    raise HTTPException(status_code=404, detail="icon.svg not found")
