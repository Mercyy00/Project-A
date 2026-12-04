"""Domain context manager for Project JARVIS (VAJRA).

Manages bounded conversation history, persistent memory hydration, and
adaptive system prompt construction.
"""

from __future__ import annotations

import logging
import os
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


class ContextManager:
    """Manages conversation history window, compaction, and system prompt assembly."""

    def __init__(
        self,
        system_prompt: str,
        max_history_entries: Optional[int] = None,
        load_memory: bool = False,
    ) -> None:
        """Initialize ContextManager with system prompt and history bounds."""
        self.system_prompt: str = system_prompt
        self.max_history_entries: int = (
            max_history_entries
            if max_history_entries is not None
            else int(os.getenv("MAX_HISTORY_ENTRIES", "8"))
        )
        self.history: List[Dict[str, str]] = []
        if load_memory:
            self.load_memory_history()

    def load_memory_history(self) -> None:
        """Load recent conversation turns from persistent SQLite memory."""
        try:
            import asyncio
            from memory.storage import MemoryManager

            mm = MemoryManager()
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None
            if loop and loop.is_running():
                return

            recent = asyncio.run(mm.get_recent_history(limit=min(6, self.max_history_entries)))
            for row in recent:
                role = "model" if row.get("role") == "assistant" else "user"
                content = row.get("content", "")
                if content:
                    self.history.append({"role": role, "content": content[:500]})
            self.compact_history()
        except Exception as exc:
            logger.debug("Skipping memory history load: %s", exc)

    def get_effective_system_prompt(self) -> str:
        """Construct dynamic system instruction with learned preferences and live desktop state."""
        prompt = self.system_prompt
        try:
            from memory.manager import preference_manager

            adaptive = preference_manager.get_adaptive_prompt_context()
            if adaptive:
                prompt = f"{prompt}\n\n{adaptive}"
        except Exception:
            pass
        try:
            from tools.desktop_state import DesktopStateMonitor

            live_ctx = DesktopStateMonitor.get_instance().format_live_context_prompt(scan_uia=False)
            if live_ctx:
                prompt = f"{prompt}\n\n{live_ctx}"
        except Exception:
            pass
        return prompt

    def append_turn(self, user_content: str, model_content: str) -> None:
        """Append a completed user/model turn pair and compact if needed."""
        self.history.append({"role": "user", "content": user_content})
        self.history.append({"role": "model", "content": model_content})
        self.compact_history()

    def compact_history(
        self,
        keep_last: Optional[int] = None,
        max_entries: Optional[int] = None,
    ) -> int:
        """Trim conversation history to a bounded window and return pruned count."""
        limit = (
            max_entries
            if max_entries is not None
            else (keep_last if keep_last is not None else self.max_history_entries)
        )
        if limit <= 0:
            pruned = len(self.history)
            self.history.clear()
            return pruned
        if len(self.history) > limit:
            pruned = len(self.history) - limit
            self.history[:] = self.history[-limit:]
            return pruned
        return 0

    def reset(self) -> None:
        """Clear all in-memory conversation history."""
        self.history.clear()

    def get_history(self) -> List[Dict[str, str]]:
        """Return a shallow copy of the current conversation history."""
        return list(self.history)
