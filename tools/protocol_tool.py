"""VAJRA Protocol Presentation Tool.

Allows text Brain and Live Voice to trigger, navigate, or exit VAJRA
Presentation Mode ('Stark Protocols' / 'Vajra Protocol'), where VAJRA greets
the audience aloud, switches the HUD into full-stage dossier view, displays
the curated architectural PDFs, and narrates how it was engineered.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)


class VajraProtocolTool(BaseTool):
    """Trigger and control VAJRA Presentation Protocol (multi-PDF + voice stage)."""

    name: str = "vajra_protocol"
    description: str = (
        "Activates or controls VAJRA Presentation Protocol (Stark Protocols): automatically "
        "switches the HUD into full-screen showcase mode, generates/opens curated multi-page PDF "
        "dossiers about VAJRA's origin, Hindu mythological name, brain, voice, 79+ tools, and "
        "architecture, and narrates them aloud to the class or audience."
    )

    def run(
        self,
        action: str = "start",
        audience: str = "class",
        chapter_index: Optional[int] = None,
        rebuild: bool = False,
        **kwargs: Any,
    ) -> ToolResult:
        """Execute a VAJRA Protocol presentation command cleanly."""
        try:
            from core.protocol import VajraProtocolDirector

            director = VajraProtocolDirector.get_instance()
            act = str(action or "start").strip().lower()

            if act in ("start", "activate", "present", "launch", "open"):
                idx = int(chapter_index) if chapter_index is not None else 0
                state = director.activate(audience=audience or "class", chapter_index=idx, rebuild=bool(rebuild))
                ch = state["chapters"][state["current_index"]] if state["chapters"] else {}
                return ToolResult(
                    success=True,
                    data=state,
                    message=(
                        f"VAJRA Presentation Protocol activated for {state['audience']}. "
                        f"Showing {state['total_chapters']} showcase PDFs starting with '{ch.get('title', 'Origin')}'."
                    ),
                )

            if act in ("next", "next_slide", "next_chapter", "advance"):
                state = director.next_chapter()
                ch = state["chapters"][state["current_index"]] if state["chapters"] else {}
                return ToolResult(
                    success=True,
                    data=state,
                    message=f"Advanced VAJRA Protocol to {ch.get('badge', 'next chapter')}: {ch.get('title', '')}.",
                )

            if act in ("prev", "previous", "back", "prev_chapter", "previous_slide"):
                state = director.prev_chapter()
                ch = state["chapters"][state["current_index"]] if state["chapters"] else {}
                return ToolResult(
                    success=True,
                    data=state,
                    message=f"Returned VAJRA Protocol to {ch.get('badge', 'previous chapter')}: {ch.get('title', '')}.",
                )

            if act in ("jump", "chapter", "goto") and chapter_index is not None:
                state = director.set_chapter(int(chapter_index))
                ch = state["chapters"][state["current_index"]] if state["chapters"] else {}
                return ToolResult(
                    success=True,
                    data=state,
                    message=f"Switched VAJRA Protocol to {ch.get('title', '')}.",
                )

            if act in ("exit", "stop", "close", "deactivate", "end"):
                state = director.exit()
                return ToolResult(
                    success=True,
                    data=state,
                    message="VAJRA Presentation Protocol closed. Returning to main command HUD.",
                )

            if act == "status":
                state = director.get_state()
                return ToolResult(
                    success=True,
                    data=state,
                    message=f"VAJRA Protocol is {'ACTIVE' if state['active'] else 'idle'} ({state['total_chapters']} PDFs prepared).",
                )

            return ToolResult(success=False, data=None, message=f"Unknown protocol action '{action}'.")
        except Exception as exc:
            logger.exception("VajraProtocolTool failed: %s", exc)
            return ToolResult(success=False, data=None, message=f"VAJRA Protocol error: {exc}")

    def get_schema(self) -> Dict[str, Any]:
        """Return JSON schema for Gemini tool calling."""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": "Action to perform: 'start', 'next', 'previous', 'jump', 'status', or 'exit'.",
                    },
                    "audience": {
                        "type": "string",
                        "description": "Audience to greet (e.g. 'class', 'everyone', 'team', 'judges').",
                    },
                    "chapter_index": {
                        "type": "integer",
                        "description": "Optional 0-based chapter index (0 to 3) when jumping to a dossier.",
                    },
                    "rebuild": {
                        "type": "boolean",
                        "description": "If True, regenerate fresh showcase PDFs from scratch.",
                    },
                },
                "required": ["action"],
            },
        }


TOOLS: List[BaseTool] = [VajraProtocolTool()]
