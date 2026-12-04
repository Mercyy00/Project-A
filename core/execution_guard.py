"""Centralized tool execution timeout policy and idempotency store.

Provides:
- `TimeoutPolicy`: per-tool timeout limits, cancellation, and safe thread termination.
- `IdempotencyStore`: unique execution IDs, SQLite-persisted execution states,
  and idempotency-key deduplication for external actions.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import hashlib
import json
import logging
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Callable, Dict, Optional
import uuid

from tools.base import ToolResult

logger = logging.getLogger(__name__)


class TimeoutPolicy:
    """Centralized per-tool execution timeout policy."""

    DEFAULT_TIMEOUT_SECONDS: float = 30.0

    _TOOL_TIMEOUTS: Dict[str, float] = {
        "get_system_stats": 5.0,
        "battery": 5.0,
        "list_windows": 8.0,
        "clipboard_read": 5.0,
        "clipboard_write": 5.0,
        "set_volume": 5.0,
        "set_brightness": 5.0,
        "open_app": 15.0,
        "close_app": 10.0,
        "check_app_status": 8.0,
        "read_file": 15.0,
        "write_file": 15.0,
        "edit_file": 15.0,
        "list_directory": 15.0,
        "search_web": 45.0,
        "scrape_webpage": 45.0,
        "web_research_report": 180.0,
        "research_and_report": 180.0,
        "create_document": 90.0,
        "create_pdf": 90.0,
        "create_docx": 90.0,
        "create_pptx": 90.0,
        "run_command": 45.0,
        "run_python": 45.0,
        "dev_agent": 120.0,
        "gui_agent": 60.0,
    }

    def __init__(self, overrides: Optional[Dict[str, float]] = None) -> None:
        self._timeouts: Dict[str, float] = dict(self._TOOL_TIMEOUTS)
        if overrides:
            self._timeouts.update(overrides)

    def get_timeout(self, tool_name: str) -> float:
        """Return the configured timeout in seconds for `tool_name`."""
        return self._timeouts.get(tool_name, self.DEFAULT_TIMEOUT_SECONDS)

    def set_timeout(self, tool_name: str, seconds: float) -> None:
        """Configure a custom timeout limit for `tool_name`."""
        if seconds <= 0:
            raise ValueError("Timeout seconds must be positive.")
        self._timeouts[tool_name] = float(seconds)

    def run_with_timeout(
        self,
        tool_name: str,
        fn: Callable[..., ToolResult],
        call_args: Dict[str, Any],
        execution_id: str,
        timeout_seconds: Optional[float] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> ToolResult:
        """Execute `fn(**call_args)` under the centralized timeout & cancellation policy."""
        if cancel_event is not None and cancel_event.is_set():
            return ToolResult(
                success=False,
                data=None,
                message=f"Execution of '{tool_name}' was cancelled before start.",
                error_code="CANCELLED",
                execution_id=execution_id,
                retryable=True,
            )

        limit = timeout_seconds if timeout_seconds is not None else self.get_timeout(tool_name)
        started = time.monotonic()
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"tool-{tool_name[:12]}")
        future = pool.submit(fn, **call_args)
        try:
            result = future.result(timeout=limit)
            elapsed_ms = round((time.monotonic() - started) * 1000, 2)
            if isinstance(result, ToolResult):
                meta = dict(result.metadata or {})
                meta.setdefault("elapsed_ms", elapsed_ms)
                meta.setdefault("timeout_seconds", limit)
                return result.model_copy(
                    update={"execution_id": execution_id, "metadata": meta}
                )
            return ToolResult(
                success=True,
                data=result,
                message=f"Tool '{tool_name}' completed.",
                execution_id=execution_id,
                metadata={"elapsed_ms": elapsed_ms, "timeout_seconds": limit},
            )
        except FuturesTimeoutError:
            future.cancel()
            logger.warning("Tool '%s' timed out after %.1fs (exec=%s)", tool_name, limit, execution_id)
            return ToolResult(
                success=False,
                data=None,
                message=f"Tool '{tool_name}' timed out after {limit:.1f}s.",
                error_code="TIMEOUT",
                execution_id=execution_id,
                retryable=True,
                metadata={"timeout_seconds": limit},
            )
        finally:
            pool.shutdown(wait=False, cancel_futures=True)


class IdempotencyStore:
    """SQLite-persisted execution state and idempotency key store."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self._db_path: Path = db_path or (Path("logs") / "execution_idempotency.db")
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=5.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tool_executions (
                    execution_id TEXT PRIMARY KEY,
                    idempotency_key TEXT,
                    tool_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    result_json TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_tool_exec_idem_key
                ON tool_executions(idempotency_key)
                """
            )

    @staticmethod
    def build_key(tool_name: str, args: Dict[str, Any], explicit_key: Optional[str] = None) -> str:
        """Build a deterministic idempotency key for a tool invocation."""
        if explicit_key:
            return f"{tool_name}:{explicit_key}"
        canonical = json.dumps({"tool": tool_name, "args": args}, sort_keys=True, default=str)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]
        return f"{tool_name}:{digest}"

    @staticmethod
    def new_execution_id() -> str:
        """Generate a unique execution identifier."""
        return uuid.uuid4().hex

    def get_completed(self, idempotency_key: str) -> Optional[ToolResult]:
        """Return a previously completed ToolResult for `idempotency_key`, if any."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT result_json FROM tool_executions
                WHERE idempotency_key = ? AND status = 'completed'
                ORDER BY updated_at DESC LIMIT 1
                """,
                (idempotency_key,),
            ).fetchone()
        if not row or not row[0]:
            return None
        try:
            payload = json.loads(row[0])
            res = ToolResult.model_validate(payload)
            meta = dict(res.metadata or {})
            meta["idempotent_replay"] = True
            return res.model_copy(update={"metadata": meta})
        except Exception:
            return None

    def record_start(
        self,
        execution_id: str,
        tool_name: str,
        idempotency_key: Optional[str] = None,
    ) -> None:
        """Persist a `pending` execution record."""
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO tool_executions
                (execution_id, idempotency_key, tool_name, status, result_json, created_at, updated_at)
                VALUES (?, ?, ?, 'pending', NULL, ?, ?)
                """,
                (execution_id, idempotency_key, tool_name, now, now),
            )

    def record_result(self, execution_id: str, result: ToolResult) -> None:
        """Persist the final `completed` or `failed` execution state."""
        status = "completed" if result.success else "failed"
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE tool_executions
                SET status = ?, result_json = ?, updated_at = ?
                WHERE execution_id = ?
                """,
                (status, result.model_dump_json(), now, execution_id),
            )

    def get_state(self, execution_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve persisted execution metadata by `execution_id`."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT execution_id, idempotency_key, tool_name, status, created_at, updated_at
                FROM tool_executions WHERE execution_id = ?
                """,
                (execution_id,),
            ).fetchone()
        if not row:
            return None
        return {
            "execution_id": row[0],
            "idempotency_key": row[1],
            "tool_name": row[2],
            "status": row[3],
            "created_at": row[4],
            "updated_at": row[5],
        }


default_timeout_policy = TimeoutPolicy()
default_idempotency_store = IdempotencyStore()
