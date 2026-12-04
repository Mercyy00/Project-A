"""FastAPI Backend Server for VAJRA (Project JARVIS).

Assembles the FastAPI application from modular routers (`ui/routers/`) and
service layers (`ui/services/`), configures CORS, static mounts, lifespan
hooks, and reads the canonical project version from `VERSION`.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path
import subprocess
from typing import AsyncGenerator

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from memory.db import init_db
from ui.routers.chat_router import router as chat_router
from ui.routers.config_router import router as config_router
from ui.routers.memory_router import router as memory_router
from ui.routers.protocol_router import router as protocol_router
from ui.routers.system_router import _read_clipboard_text_sync, router as system_router
from ui.routers.voice_router import router as voice_router
from ui.services.app_launcher import (
    AppLaunchResult,
    deep_search_user_files,
    find_dynamic_app_in_system,
    find_user_file_or_folder,
    get_running_user_processes,
    try_launch_system_app,
)
from ui.services.chat_service import (
    _broadcast_hud_proactive_alert,
    _broadcast_mission_update,
    _broadcast_protocol_event,
    _generate_response,
    cleanup_old_uploads,
    memory_manager,
)
from ui.services.intent_parsers import (
    current_user_state,
    detect_user_intro,
    get_deep_system_specs,
    is_time_or_date_query,
    parse_antigravity_intent,
    parse_browser_intent,
    parse_compose_message_intent,
    parse_dev_agent_intent,
    parse_file_manager_intent,
    parse_google_workspace_intent,
    parse_memory_intent,
    parse_note_or_reminder,
    parse_protocol_intent,
    parse_research_report_intent,
    parse_semantic_memory_intent,
    parse_skill_learner_intent,
    parse_watchdog_intent,
    parse_whatsapp_intent,
    parse_youtube_intent,
    parse_youtube_music_intent,
)
from ui.services.response_formatter import (
    format_clean_chat_response,
    normalize_command,
    strip_unnecessary_filler,
)

load_dotenv()
logger = logging.getLogger(__name__)


def _read_project_version() -> str:
    """Read the canonical project version from the root VERSION file."""
    version_file = Path(__file__).resolve().parent.parent / "VERSION"
    if version_file.exists():
        text = version_file.read_text(encoding="utf-8").strip()
        if text:
            return text
    return "1.0.0"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Initialize SQLite DB, cleanup old uploads, and start background services."""
    await init_db()
    cleanup_old_uploads()
    try:
        import asyncio
        from core.hardware_watchdog import HardwareWatchdog
        from core.missions import MissionRunner
        from core.protocol import VajraProtocolDirector
        from core.scheduler import JarvisScheduler
        from tools.mission_tool import register_ui_action_listener
        from ui.services.chat_service import _active_hud_websockets

        loop = asyncio.get_running_loop()

        def _on_ui_action(event: dict) -> None:
            async def _send_all() -> None:
                for ws in list(_active_hud_websockets):
                    try:
                        await ws.send_json(event)
                    except Exception:
                        pass
            asyncio.run_coroutine_threadsafe(_send_all(), loop)

        register_ui_action_listener(_on_ui_action)

        def _on_watchdog_alert(alert_dict: dict) -> None:
            asyncio.run_coroutine_threadsafe(_broadcast_hud_proactive_alert(alert_dict), loop)

        def _on_mission_event(event: dict) -> None:
            asyncio.run_coroutine_threadsafe(_broadcast_mission_update(event), loop)

        def _on_protocol_event(event: dict) -> None:
            asyncio.run_coroutine_threadsafe(_broadcast_protocol_event(event), loop)

        HardwareWatchdog.get_instance().start_background_monitoring(
            interval_seconds=60.0,
            on_alert=_on_watchdog_alert,
        )
        JarvisScheduler.get_instance().start(on_trigger=_on_watchdog_alert)
        MissionRunner.get_instance().register_listener(_on_mission_event)
        VajraProtocolDirector.get_instance().register_listener(_on_protocol_event)
    except Exception as sched_err:
        logger.debug("Failed to start background scheduler/watchdog: %s", sched_err)

    yield

    try:
        from core.hardware_watchdog import HardwareWatchdog
        from core.scheduler import JarvisScheduler

        HardwareWatchdog.get_instance().stop_background_monitoring()
        JarvisScheduler.get_instance().stop()
    except Exception:
        pass


app = FastAPI(
    title="VAJRA Assistant Backend (Project JARVIS)",
    description="REST and WebSocket backend for VAJRA AI Assistant",
    version=_read_project_version(),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:3000",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

workspace_dir = Path("workspace")
workspace_dir.mkdir(parents=True, exist_ok=True)

temp_vision_dir = Path("temp_vision")
temp_vision_dir.mkdir(parents=True, exist_ok=True)

app.include_router(system_router)
app.include_router(memory_router)
app.include_router(voice_router)
app.include_router(chat_router)
app.include_router(config_router)
app.include_router(protocol_router)


if __name__ == "__main__":
    import uvicorn

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("ui.server:app", host=host, port=port, reload=True)
