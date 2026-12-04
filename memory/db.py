"""Persistent SQLite database manager for Project Jarvis.

Handles connection pooling, schema initialization, and health checks
for notes and conversation history using aiosqlite and WAL mode.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Optional
import aiosqlite
from dotenv import load_dotenv

load_dotenv()

DEFAULT_DB_PATH = os.getenv("DATABASE_PATH", "memory/jarvis.db")


async def get_db_path(custom_path: Optional[str] = None) -> Path:
    """Resolve database file path and ensure parent directory exists."""
    target_path = Path(custom_path or DEFAULT_DB_PATH)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    return target_path


async def init_db(db_path: Optional[str] = None) -> None:
    """Initialize the SQLite database with WAL mode and required tables.

    Creates tables:
    - notes: id, title, content, created_at
    - chat_history: id, role, content, timestamp
    """
    path = await get_db_path(db_path)
    try:
        async with aiosqlite.connect(str(path)) as db:
            # Enable WAL (Write-Ahead Logging) mode for high performance concurrency
            await db.execute("PRAGMA journal_mode=WAL;")
            await db.execute("PRAGMA synchronous=NORMAL;")

            # Table for persistent user notes / tasks
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            )

            # Table for multi-turn conversation history
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS chat_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            # Archive table for expired/rotated conversation history
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS chat_history_archive (
                    id INTEGER PRIMARY KEY,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    timestamp TIMESTAMP,
                    archived_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            # Indexes for fast chronological queries, pagination, and retention pruning
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_chat_history_timestamp ON chat_history(timestamp DESC);"
            )
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_chat_history_role ON chat_history(role);"
            )
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_notes_created_at ON notes(created_at DESC);"
            )
            await db.commit()
    except Exception as exc:
        raise RuntimeError(f"Database initialization failed at '{path}': {exc}") from exc


async def get_db(db_path: Optional[str] = None) -> AsyncGenerator[aiosqlite.Connection, None]:
    """Async generator yielding an active aiosqlite connection."""
    path = await get_db_path(db_path)
    async with aiosqlite.connect(str(path)) as db:
        db.row_factory = aiosqlite.Row
        yield db


async def check_db_health(db_path: Optional[str] = None) -> bool:
    """Verify database accessibility and readiness."""
    try:
        path = await get_db_path(db_path)
        if not path.exists():
            return False
        async with aiosqlite.connect(str(path)) as db:
            async with db.execute("SELECT 1;") as cursor:
                row = await cursor.fetchone()
                return row is not None and row[0] == 1
    except Exception:
        return False


async def get_chat_history_page(
    limit: int = 50,
    offset: int = 0,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return a paginated slice of `chat_history` ordered newest-first."""
    path = await get_db_path(db_path)
    async with aiosqlite.connect(str(path)) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT id, role, content, timestamp FROM chat_history ORDER BY id DESC LIMIT ? OFFSET ?;",
            (max(1, limit), max(0, offset)),
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]


async def apply_history_retention(
    max_age_days: int = 30,
    max_rows: int = 5000,
    archive: bool = True,
    db_path: Optional[str] = None,
) -> int:
    """Archive and prune `chat_history` rows exceeding age or row-count limits."""
    path = await get_db_path(db_path)
    async with aiosqlite.connect(str(path)) as db:
        moved = 0
        if max_age_days > 0:
            if archive:
                await db.execute(
                    """
                    INSERT OR IGNORE INTO chat_history_archive (id, role, content, timestamp)
                    SELECT id, role, content, timestamp FROM chat_history
                    WHERE timestamp < datetime('now', ?);
                    """,
                    (f"-{int(max_age_days)} days",),
                )
            cur = await db.execute(
                "DELETE FROM chat_history WHERE timestamp < datetime('now', ?);",
                (f"-{int(max_age_days)} days",),
            )
            moved += cur.rowcount or 0

        if max_rows > 0:
            if archive:
                await db.execute(
                    """
                    INSERT OR IGNORE INTO chat_history_archive (id, role, content, timestamp)
                    SELECT id, role, content, timestamp FROM chat_history
                    WHERE id NOT IN (SELECT id FROM chat_history ORDER BY id DESC LIMIT ?);
                    """,
                    (int(max_rows),),
                )
            cur2 = await db.execute(
                "DELETE FROM chat_history WHERE id NOT IN (SELECT id FROM chat_history ORDER BY id DESC LIMIT ?);",
                (int(max_rows),),
            )
            moved += cur2.rowcount or 0

        await db.commit()
        return moved


async def run_db_maintenance(db_path: Optional[str] = None) -> None:
    """Run SQLite WAL checkpoint and query-planner optimization."""
    path = await get_db_path(db_path)
    async with aiosqlite.connect(str(path)) as db:
        await db.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        await db.execute("PRAGMA optimize;")
        await db.commit()
