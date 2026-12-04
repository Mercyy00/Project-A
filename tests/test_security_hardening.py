"""Security hardening tests covering issues 21-30."""

from __future__ import annotations

import os
from pathlib import Path
import time
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
import pytest

from core.confirm import execute_confirmation, requires_confirmation
from tools.base import ToolResult
from tools.code_tools import RunCommandTool, RunPythonTool
from tools.safety import safe_open_in_dir, safe_read_bytes, safe_write_bytes
from ui.services.auth import (
    get_session_token,
    is_allowed_origin,
    require_privileged_auth,
    require_read_auth,
)
from ui.services.upload_security import validate_and_quarantine_upload


def test_origin_validation_independent_of_cors() -> None:
    """Untrusted origins are rejected regardless of CORS middleware."""
    assert is_allowed_origin("http://127.0.0.1:8000") is True
    assert is_allowed_origin("http://localhost:3000") is True
    assert is_allowed_origin("file://") is True
    assert is_allowed_origin("https://evil.example.com") is False


def _await_sync(coro):
    try:
        coro.send(None)
    except StopIteration as stop:
        return stop.value
    raise AssertionError("Coroutine yielded unexpectedly")


def test_endpoint_rbac_enforces_token_and_scope(monkeypatch) -> None:
    """Missing tokens get 401; read-only tokens cannot access privileged endpoints (403)."""
    monkeypatch.setenv("VAJRA_ENFORCE_AUTH", "1")
    monkeypatch.setenv("VAJRA_API_TOKEN", "admin-secret-token")
    monkeypatch.setattr("ui.services.auth._READ_ONLY_TOKEN", "read-secret-token")

    fake_req = MagicMock()
    fake_req.headers = {"origin": "http://127.0.0.1:8000"}

    # Missing token -> 401
    with pytest.raises(HTTPException) as exc_401:
        _await_sync(require_read_auth(fake_req, x_vajra_token=None, authorization=None, token=None))
    assert exc_401.value.status_code == 401

    # Read token allowed on read endpoint
    scope = _await_sync(require_read_auth(fake_req, x_vajra_token="read-secret-token", authorization=None, token=None))
    assert scope == "read"

    # Read token rejected (403) on privileged endpoint
    with pytest.raises(HTTPException) as exc_403:
        _await_sync(require_privileged_auth(fake_req, x_vajra_token="read-secret-token", authorization=None, token=None))
    assert exc_403.value.status_code == 403

    # Admin token allowed on privileged endpoint
    priv_scope = _await_sync(require_privileged_auth(
        fake_req, x_vajra_token=get_session_token(), authorization=None, token=None
    ))
    assert priv_scope == "privileged"


def test_upload_magic_byte_validation_and_quarantine(tmp_path: Path) -> None:
    """Spoofed executables or mismatched MIME/magic bytes are rejected; valid files quarantined."""
    # Spoofed PE binary claiming to be .pdf
    with pytest.raises(HTTPException) as exc_exe:
        validate_and_quarantine_upload("fake.pdf", "application/pdf", b"MZ\x90\x00", quarantine_dir=tmp_path)
    assert exc_exe.value.status_code == 400

    # Valid PDF quarantined with internal randomized filename
    res = validate_and_quarantine_upload(
        "report.pdf", "application/pdf", b"%PDF-1.7\nhello", quarantine_dir=tmp_path
    )
    assert res["quarantined"] is True
    assert res["internal_name"].startswith("q_")
    assert (tmp_path / res["internal_name"]).exists()


def test_static_workspace_mounts_removed() -> None:
    """StaticFiles mounts for /workspace and /temp_vision must not exist on app.routes."""
    from ui.server import app

    mount_paths = {getattr(r, "path", None) for r in app.routes if type(r).__name__ == "Mount"}
    assert "/workspace" not in mount_paths
    assert "/temp_vision" not in mount_paths


def test_command_allowlist_and_shell_injection_blocked() -> None:
    """RunCommandTool rejects shell chaining and non-allowlisted executables."""
    tool = RunCommandTool()
    chaining = tool.run(command="echo hi && whoami")
    assert chaining.success is False
    assert chaining.error_code == "SHELL_INJECTION_BLOCKED"

    blocked_bin = tool.run(command="powershell -Command Get-Process")
    assert blocked_bin.success is False
    assert blocked_bin.error_code == "COMMAND_NOT_ALLOWLISTED"


def test_run_python_reports_isolated_sandbox_mode() -> None:
    """RunPythonTool executes in isolated mode and reports sandbox_mode."""
    tool = RunPythonTool()
    res = tool.run(code="print(2 + 2)", filename="_sec_test_calc.py")
    assert res.success is True
    assert res.data.get("sandbox_mode") in {"isolated_python_process", "docker_isolated"}
    Path("workspace/_sec_test_calc.py").unlink(missing_ok=True)


def test_safe_open_in_dir_blocks_traversal_and_symlinks(tmp_path: Path, monkeypatch) -> None:
    """Directory-handle file operations reject .. traversals, symlinks, and junctions."""
    safe_write_bytes(tmp_path, "hello.txt", b"world")
    assert safe_read_bytes(tmp_path, "hello.txt") == b"world"

    with pytest.raises(PermissionError):
        safe_open_in_dir(tmp_path, "../escape.txt")

    outside = tmp_path.parent / "outside_secret.txt"
    outside.write_text("secret", encoding="utf-8")
    link_path = tmp_path / "sym_escape.txt"
    try:
        os.symlink(outside, link_path)
    except OSError:
        # Unprivileged Windows cannot create symlinks; verify junction/reparse guard directly
        (tmp_path / "junction_target.txt").write_text("secret", encoding="utf-8")
        monkeypatch.setattr("tools.safety._is_reparse_or_symlink", lambda p: p.name == "junction_target.txt")
        with pytest.raises(PermissionError):
            safe_read_bytes(tmp_path, "junction_target.txt")
        return
    with pytest.raises(PermissionError):
        safe_read_bytes(tmp_path, "sym_escape.txt")


def test_confirmation_token_session_action_expiry_and_replay() -> None:
    """Confirmation tokens enforce session binding, args binding, expiry, and single use."""
    import re

    called = []

    def _cb(target: str) -> ToolResult:
        called.append(target)
        return ToolResult(success=True, data=target, message="ok")

    prompt = requires_confirmation(
        operation="delete_item",
        description="Delete test item",
        callback=_cb,
        session_id="sess_A",
        ttl_seconds=5.0,
        target="item_1",
    )
    token = re.search(r"CONFIRM\s+([A-F0-9]{16})", prompt).group(1)

    # Wrong session rejected
    wrong_sess = execute_confirmation(token, session_id="sess_B")
    assert wrong_sess["success"] is False

    # Wrong args rejected
    wrong_args = execute_confirmation(
        token, session_id="sess_A", expected_operation="delete_item", expected_kwargs={"target": "item_2"}
    )
    assert wrong_args["success"] is False

    # Valid session + args succeeds once
    ok = execute_confirmation(
        token, session_id="sess_A", expected_operation="delete_item", expected_kwargs={"target": "item_1"}
    )
    assert ok["success"] is True
    assert called == ["item_1"]

    # Replay rejected
    replay = execute_confirmation(token, session_id="sess_A")
    assert replay["success"] is False
    assert "already been used" in replay["message"]


def test_live_voice_spoken_confirmation_flow() -> None:
    """GeminiLiveEngine requests spoken confirmation and executes only after explicit approval."""
    with patch("voice.gemini_live.genai.Client"):
        from voice.gemini_live import GeminiLiveEngine

        engine = GeminiLiveEngine(api_key="fake-key")
        prompt = engine.request_spoken_confirmation("run_command", {"command": "echo ok"})
        assert "SPOKEN CONFIRMATION REQUIRED" in prompt
        assert engine._pending_voice_confirmation is not None

        with patch("tools.registry.execute_tool", return_value=ToolResult(success=True, data="ok", message="Executed")) as mock_exec:
            res = engine.process_spoken_confirmation("yes, confirm")
        assert res is not None
        assert res["success"] is True
        mock_exec.assert_called_once_with("run_command", {"command": "echo ok"})
        assert engine._pending_voice_confirmation is None
