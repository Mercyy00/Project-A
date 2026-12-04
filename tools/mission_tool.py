"""Background Mission and Live Vision UI control tools for Project JARVIS (VAJRA)."""

from __future__ import annotations

import asyncio
from typing import Any, Callable, Dict, List, Optional

from tools.base import BaseTool, ToolResult

_UI_ACTION_LISTENERS: List[Callable[[Dict[str, Any]], Any]] = []


def register_ui_action_listener(callback: Callable[[Dict[str, Any]], Any]) -> None:
    """Register a HUD callback invoked when a tool emits a UI action."""
    if callback not in _UI_ACTION_LISTENERS:
        _UI_ACTION_LISTENERS.append(callback)


def emit_ui_action(action: str, **extra: Any) -> None:
    """Broadcast a `ui_action` event to all registered HUD listeners."""
    payload: Dict[str, Any] = {"type": "ui_action", "action": action, **extra}
    for cb in list(_UI_ACTION_LISTENERS):
        try:
            cb(payload)
        except Exception:
            pass


class StartMissionTool(BaseTool):
    """Queue a task into VAJRA's background Missions runner so progress appears in the Missions HUD."""

    name: str = "start_mission"
    description: str = (
        "Queues a task or research objective into the background Missions section so the user "
        "can monitor live progress while continuing to chat or talk."
    )

    def get_schema(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": {
                "type": "object",
                "properties": {
                    "prompt": {"type": "string", "description": "Full task or research instruction."},
                    "title": {"type": "string", "description": "Short mission title for the HUD."},
                },
                "required": ["prompt"],
            },
        }

    def run(self, prompt: str = "", title: str = "", **kwargs: Any) -> ToolResult:
        clean_prompt = (prompt or "").strip()
        if not clean_prompt:
            return ToolResult(success=False, data=None, message="A mission prompt is required.")
        from core.missions import MissionRunner

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        short_title = (title or "").strip() or (
            (clean_prompt[:44] + "...") if len(clean_prompt) > 47 else clean_prompt
        )
        mission = MissionRunner.get_instance().start_mission(
            prompt=clean_prompt,
            title=short_title,
            source="tool",
            loop=loop,
        )
        emit_ui_action("open_missions")
        return ToolResult(
            success=True,
            data={"mission": mission},
            message=f"Queued background mission '{mission['title']}' in the Missions section.",
        )


class OpenVisionModeTool(BaseTool):
    """Open or close VAJRA's Live Camera Vision mode in the HUD."""

    name: str = "open_vision_mode"
    description: str = (
        "Opens or closes the physical webcam Live Vision mode in the VAJRA HUD so VAJRA can "
        "access the camera and talk live about what is in the user's hand. Use this whenever "
        "the user asks to open vision mode, start live vision, open the camera, or look at their hand."
    )

    def get_schema(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": "'open_live_vision' (default) or 'stop_live_vision'.",
                    },
                },
                "required": [],
            },
        }

    def run(self, action: str = "open_live_vision", **kwargs: Any) -> ToolResult:
        act = (action or "open_live_vision").strip().lower()
        if act in ("close", "stop", "off", "stop_live_vision"):
            emit_ui_action("stop_live_vision")
            return ToolResult(success=True, data={"action": "stop_live_vision"}, message="Closed Live Vision mode.")
        emit_ui_action("open_live_vision")
        return ToolResult(
            success=True,
            data={"action": "open_live_vision"},
            message="Opened Live Vision mode in the HUD. Camera is active.",
        )


TOOLS: List[BaseTool] = [StartMissionTool(), OpenVisionModeTool()]
