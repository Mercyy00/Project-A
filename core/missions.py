"""Asynchronous Background Mission Runner for Project JARVIS.

Allows JARVIS to execute multi-step research, document generation, or system
workflows asynchronously while keeping the main chat and voice loop responsive.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
import logging
import re
import threading
import uuid
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)


class MissionRunner:
    """Thread-safe manager for background JARVIS missions."""

    _instance: Optional["MissionRunner"] = None
    _singleton_lock = threading.Lock()

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._missions: Dict[str, Dict[str, Any]] = {}
        self._order: List[str] = []
        self._listeners: List[Callable[[Dict[str, Any]], Any]] = []

    @classmethod
    def get_instance(cls) -> "MissionRunner":
        """Return the singleton MissionRunner instance."""
        with cls._singleton_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def register_listener(self, callback: Callable[[Dict[str, Any]], Any]) -> None:
        """Register a listener invoked whenever a mission changes state."""
        with self._lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def _emit(self, mission_snapshot: Dict[str, Any]) -> None:
        """Dispatch mission snapshot to registered listeners safely."""
        with self._lock:
            listeners = list(self._listeners)
        for cb in listeners:
            try:
                cb(dict(mission_snapshot))
            except Exception as exc:
                logger.debug("Mission listener failed: %s", exc)

    def list_missions(self, limit: int = 20) -> List[Dict[str, Any]]:
        """Return most recent missions first."""
        with self._lock:
            ids = list(reversed(self._order[-limit:]))
            return [dict(self._missions[mid]) for mid in ids if mid in self._missions]

    def get_mission(self, mission_id: str) -> Optional[Dict[str, Any]]:
        """Fetch a single mission dictionary by ID."""
        with self._lock:
            m = self._missions.get(mission_id)
            return dict(m) if m else None

    def start_mission(
        self,
        prompt: str,
        title: Optional[str] = None,
        source: str = "hud",
        attachments: Optional[List[str]] = None,
        loop: Optional[asyncio.AbstractEventLoop] = None,
    ) -> Dict[str, Any]:
        """Queue and run a prompt in a daemon background thread.

        Args:
            prompt: Natural language task instruction.
            title: Short display title for the HUD card.
            source: Origin identifier ('hud', 'voice', 'telegram').
            attachments: Optional list of safe attachment file paths.
            loop: Optional asyncio loop on which to schedule listener callbacks.

        Returns:
            Initial mission metadata dictionary.
        """
        clean_prompt = (prompt or "").strip()
        if not clean_prompt:
            raise ValueError("Mission prompt cannot be empty.")

        mission_id = f"m_{uuid.uuid4().hex[:8]}"
        short_title = (title or clean_prompt[:56]).strip()
        now_str = datetime.now().strftime("%H:%M:%S")
        mission: Dict[str, Any] = {
            "id": mission_id,
            "title": short_title,
            "prompt": clean_prompt,
            "source": source,
            "status": "running",
            "progress": "Executing autonomously in background...",
            "result": "",
            "tool_steps": [],
            "file_path": None,
            "created_at": now_str,
            "completed_at": None,
        }
        with self._lock:
            self._missions[mission_id] = mission
            self._order.append(mission_id)
            if len(self._order) > 50:
                oldest = self._order.pop(0)
                self._missions.pop(oldest, None)

        self._dispatch_emit(mission, loop=loop)

        def _worker() -> None:
            try:
                from core.service import handle_text

                res = asyncio.run(
                    handle_text(
                        clean_prompt,
                        source=f"mission:{source}",
                        mode="normal",
                        attachments=attachments,
                    )
                )
                reply_text = str(res.get("text") or "Completed.").strip()
                steps = list(res.get("tool_steps") or [])

                m_file = re.search(
                    r"([A-Za-z]:\\[^ \n\r\t]+?\.(?:pdf|docx|pptx|html)|workspace[/\\][^ \n\r\t]+?\.(?:pdf|docx|pptx|html))",
                    reply_text,
                    re.IGNORECASE,
                )
                file_path = m_file.group(1).rstrip(".,;:") if m_file else None

                with self._lock:
                    cur = self._missions[mission_id]
                    cur["status"] = "completed"
                    cur["progress"] = "Completed"
                    cur["result"] = reply_text
                    cur["tool_steps"] = steps
                    cur["file_path"] = file_path
                    cur["completed_at"] = datetime.now().strftime("%H:%M:%S")
                    snap = dict(cur)
                self._dispatch_emit(snap, loop=loop)

            except Exception as exc:
                logger.exception("Background mission '%s' failed: %s", mission_id, exc)
                with self._lock:
                    cur = self._missions[mission_id]
                    cur["status"] = "failed"
                    cur["progress"] = "Failed"
                    cur["result"] = str(exc)
                    cur["completed_at"] = datetime.now().strftime("%H:%M:%S")
                    snap = dict(cur)
                self._dispatch_emit(snap, loop=loop)

        t = threading.Thread(target=_worker, name=f"jarvis-mission-{mission_id}", daemon=True)
        t.start()
        return dict(mission)

    def _dispatch_emit(
        self,
        snapshot: Dict[str, Any],
        loop: Optional[asyncio.AbstractEventLoop] = None,
    ) -> None:
        if loop and loop.is_running():
            loop.call_soon_threadsafe(self._emit, snapshot)
        else:
            self._emit(snapshot)
