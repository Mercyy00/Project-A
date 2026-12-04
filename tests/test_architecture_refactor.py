"""Verification tests for the 10-issue architectural & modularization refactor."""

import ast
import json
from pathlib import Path
import pytest

import core.audio_devices
import voice.audio_devices
from core.confirmation_manager import ConfirmationManager
from core.context_manager import ContextManager
from core.interfaces import (
    ConfirmationPolicyPort,
    ContextManagerPort,
)
from tools.base import BaseTool, ToolResult
from tools.registry import validate_tool
from ui.server import app


def test_audio_devices_single_authoritative_implementation() -> None:
    """voice.audio_devices must re-export core.audio_devices without duplication."""
    assert voice.audio_devices.list_devices is core.audio_devices.list_devices
    assert voice.audio_devices.resolve is core.audio_devices.resolve
    assert voice.audio_devices.prefetch is core.audio_devices.prefetch


def test_unified_project_versioning() -> None:
    """VERSION, FastAPI app.version, and desktop/package.json must stay synchronized."""
    root_version = Path("VERSION").read_text(encoding="utf-8").strip()
    pkg_version = json.loads(Path("desktop/package.json").read_text(encoding="utf-8"))["version"]
    assert root_version == pkg_version
    assert app.version == root_version


def test_domain_services_satisfy_layer_interfaces() -> None:
    """Domain services must conform to core.interfaces Protocol contracts."""
    ctx = ContextManager(system_prompt="test")
    conf = ConfirmationManager()
    assert isinstance(ctx, ContextManagerPort)
    assert isinstance(conf, ConfirmationPolicyPort)


def test_confirmation_manager_evaluates_policies_declaratively() -> None:
    """ConfirmationManager must evaluate risky tool policies outside the brain."""
    conf = ConfirmationManager()
    safe_decision = conf.evaluate("get_system_stats", {})
    assert safe_decision.required is False

    overwrite_decision = conf.evaluate("write_file", {"file_path": "a.txt", "overwrite": True})
    assert overwrite_decision.required is True
    assert "Overwrite file" in (overwrite_decision.reason or "")


def test_validate_tool_enforces_base_tool_contract() -> None:
    """validate_tool must reject non-BaseTool and malformed tools."""
    with pytest.raises(TypeError):
        validate_tool("invalid")

    class GoodTool(BaseTool):
        name = "good_test_tool"
        description = "Valid test tool"

        def run(self, **kwargs) -> ToolResult:
            return ToolResult(success=True, data=None, message="ok")

    tool = GoodTool()
    assert validate_tool(tool) is tool


def test_discovered_tool_wrappers_use_the_central_execution_gateway() -> None:
    """Only the central gateway may call the raw registry executor."""
    source_path = Path("core/tool_executor.py")
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    direct_calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "execute_tool"
    ]
    assert len(direct_calls) == 1
    assert direct_calls[0].lineno == 61
