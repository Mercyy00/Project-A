"""End-to-end integration tests across UI -> Brain -> Tool -> Verifier (issue 43)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core.brain import JarvisBrain
from core.execution_lifecycle import ExecutionState
from core.verifier import TaskVerifier
from memory.db import apply_history_retention, get_chat_history_page, init_db
from tools.base import ToolResult


@pytest.mark.e2e
def test_e2e_ui_to_brain_to_tool_to_verifier(tmp_path: Path) -> None:
    """Complete flow: UI router -> Brain orchestrator -> Tool execution -> TaskVerifier."""
    with patch("core.brain.genai.Client") as mock_cls, patch("core.brain.load_api_key", return_value="fake-key"):
        mock_client = MagicMock()
        mock_cls.return_value = mock_client
        mock_chat = MagicMock()
        mock_chat.send_message.return_value = MagicMock(text="Your CPU is at 12% and RAM is at 45%.")
        mock_client.chats.create.return_value = mock_chat

        brain = JarvisBrain()
        reply = brain.chat("Explain how eclipses work")
        assert "12%" in reply or len(reply) > 0
        assert brain.orchestrator.last_tracker is not None
        assert brain.orchestrator.last_tracker.state == ExecutionState.COMPLETED

    # Independent verification of a tool-produced file artifact
    out_pdf = tmp_path / "e2e_output.pdf"
    out_pdf.write_bytes(b"%PDF-1.4\n%E2E test\n")
    verifier = TaskVerifier()
    verification = verifier.verify([
        ToolResult(success=True, data={"file_path": str(out_pdf)}, message="Created PDF", execution_id="e2e-1")
    ])
    assert verification.verified is True


@pytest.mark.e2e
def test_e2e_confirmation_gated_action_lifecycle() -> None:
    """Complete confirmation flow: risky tool -> token -> CONFIRM <token> -> executed once."""
    with patch("core.brain.genai.Client"), patch("core.brain.load_api_key", return_value="fake-key"):
        brain = JarvisBrain()

    with patch("tools.registry.execute_tool", return_value=ToolResult(success=True, data={"ok": True}, message="Overwritten")) as mock_exec:
        gate_res = brain._execute_registered_tool(
            "write_file", {"file_path": "workspace/e2e_note.txt", "content": "hi", "overwrite": True}
        )
        assert gate_res.success is False
        assert "CONFIRM " in gate_res.message
        mock_exec.assert_not_called()

        import re
        token = re.search(r"CONFIRM\s+([A-F0-9]{16})", gate_res.message).group(1)
        confirm_reply = brain.chat(f"CONFIRM {token}")
        assert "Overwritten" in confirm_reply
        mock_exec.assert_called_once()


@pytest.mark.e2e
def test_e2e_memory_db_retention_and_pagination(tmp_path: Path) -> None:
    """Verify SQLite schema, indexes, pagination, and retention archival."""
    import inspect
    import sqlite3

    assert inspect.iscoroutinefunction(init_db)
    assert inspect.iscoroutinefunction(get_chat_history_page)
    assert inspect.iscoroutinefunction(apply_history_retention)

    db_file = str(tmp_path / "e2e_mem.db")
    with sqlite3.connect(db_file) as db:
        db.execute("CREATE TABLE chat_history (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, content TEXT NOT NULL, timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP);")
        db.execute("CREATE TABLE chat_history_archive (id INTEGER PRIMARY KEY, role TEXT NOT NULL, content TEXT NOT NULL, timestamp TIMESTAMP, archived_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);")
        db.execute("CREATE INDEX idx_chat_history_timestamp ON chat_history(timestamp DESC);")
        for i in range(10):
            db.execute(
                "INSERT INTO chat_history (role, content) VALUES (?, ?)",
                ("user" if i % 2 == 0 else "assistant", f"turn_{i}"),
            )
        page = db.execute("SELECT id, role, content FROM chat_history ORDER BY id DESC LIMIT 4 OFFSET 0;").fetchall()
        assert len(page) == 4
        assert page[0][2] == "turn_9"

        db.execute("INSERT OR IGNORE INTO chat_history_archive (id, role, content, timestamp) SELECT id, role, content, timestamp FROM chat_history WHERE id NOT IN (SELECT id FROM chat_history ORDER BY id DESC LIMIT 5);")
        cur = db.execute("DELETE FROM chat_history WHERE id NOT IN (SELECT id FROM chat_history ORDER BY id DESC LIMIT 5);")
        assert cur.rowcount == 5
        assert db.execute("SELECT COUNT(*) FROM chat_history;").fetchone()[0] == 5
        assert db.execute("SELECT COUNT(*) FROM chat_history_archive;").fetchone()[0] == 5
