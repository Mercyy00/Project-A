"""Tests for VAJRA Presentation Protocol (Stark Mode)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from fastapi.testclient import TestClient
from pypdf import PdfReader

from core import protocol as proto_mod
from core.protocol import VajraProtocolDirector
from tools.registry import TOOL_REGISTRY, describe_tool_action
from ui.server import app, parse_protocol_intent


client = TestClient(app)


def test_vajra_protocol_tool_registered_and_described() -> None:
    """Verify vajra_protocol tool is registered and emits human HUD task labels."""
    assert "vajra_protocol" in TOOL_REGISTRY
    assert describe_tool_action("vajra_protocol", {"action": "start"}) == "Activating VAJRA Presentation Protocol..."
    assert describe_tool_action("vajra_protocol", {"action": "exit"}, completed=True) == "Exited VAJRA Protocol"


def test_protocol_intent_parsing() -> None:
    """Verify classroom & showcase voice/text triggers parse cleanly without false positives."""
    p1 = parse_protocol_intent("VAJRA, present yourself")
    assert p1 == {"action": "start", "audience": "everyone"}

    p2 = parse_protocol_intent("present yourself to the class")
    assert p2 == {"action": "start", "audience": "class"}

    p3 = parse_protocol_intent("Activate Stark Protocol")
    assert p3 is not None and p3["action"] == "start"

    p4 = parse_protocol_intent("exit protocol")
    assert p4 == {"action": "exit"}

    assert parse_protocol_intent("next slide") == {"action": "next"}
    assert parse_protocol_intent("previous slide") == {"action": "prev"}
    assert parse_protocol_intent("open chrome") is None
    assert parse_protocol_intent("hello VAJRA") is None


def test_protocol_director_builds_pdfs_and_navigates(tmp_path: Path, monkeypatch) -> None:
    """Verify VajraProtocolDirector creates real readable PDFs and notifies listeners cleanly."""
    monkeypatch.setattr(proto_mod, "PROTOCOL_DIR", tmp_path / "vajra_protocol")
    VajraProtocolDirector._instance = None
    director = VajraProtocolDirector.get_instance()

    events: List[Dict[str, Any]] = []
    director.register_listener(lambda ev: events.append(ev))

    state = director.activate(audience="class", presenter_name="Jayesh", rebuild=True)
    assert state["active"] is True
    assert state["total_chapters"] == 4
    assert state["current_index"] == 0
    assert "Indra" in state["greeting_script"]
    assert "Jayesh" in state["greeting_script"]

    for ch in state["chapters"]:
        pdf_file = Path(ch["pdf_path"])
        assert pdf_file.is_file()
        reader = PdfReader(str(pdf_file))
        assert len(reader.pages) >= 2

    s_next = director.next_chapter()
    assert s_next["current_index"] == 1
    s_jump = director.set_chapter(3)
    assert s_jump["current_index"] == 3
    s_prev = director.prev_chapter()
    assert s_prev["current_index"] == 2
    s_exit = director.exit()
    assert s_exit["active"] is False

    assert [e["type"] for e in events] == [
        "protocol_activate",
        "protocol_update",
        "protocol_update",
        "protocol_update",
        "protocol_exit",
    ]


def test_protocol_http_endpoints_and_hud_overlay(tmp_path: Path, monkeypatch) -> None:
    """Verify REST protocol lifecycle, secure PDF serving, and HUD stage markup."""
    monkeypatch.setattr(proto_mod, "PROTOCOL_DIR", tmp_path / "vajra_protocol_http")
    VajraProtocolDirector._instance = None

    start_res = client.post("/api/protocol/start", json={"audience": "class"})
    assert start_res.status_code == 200
    payload = start_res.json()
    assert payload["success"] is True
    chapters = payload["state"]["chapters"]
    assert len(chapters) == 4

    # Serve generated PDF via safe inline endpoint
    first_pdf = chapters[0]["pdf_filename"]
    pdf_res = client.get(f"/api/protocol/pdf/{first_pdf}")
    assert pdf_res.status_code == 200
    assert "application/pdf" in pdf_res.headers["content-type"]
    assert pdf_res.content[:4] == b"%PDF"

    # Reject invalid / traversal PDF requests
    bad_res = client.get("/api/protocol/pdf/not_there.pdf")
    assert bad_res.status_code == 404

    act_res = client.post("/api/protocol/action", json={"action": "next"})
    assert act_res.status_code == 200
    assert act_res.json()["state"]["current_index"] == 1

    exit_res = client.post("/api/protocol/action", json={"action": "exit"})
    assert exit_res.status_code == 200
    assert exit_res.json()["state"]["active"] is False

    # Verify HUD stage markup and strict no-emoji constraint
    hud = client.get("/")
    assert hud.status_code == 200
    html = hud.text
    assert 'id="protocolStageOverlay"' in html
    assert 'id="protocolModeBtn"' in html
    assert 'id="protocolPdfFrame"' in html
    assert "protocol_activate" in html
    assert all(ord(ch) <= 0x2600 for ch in html)
