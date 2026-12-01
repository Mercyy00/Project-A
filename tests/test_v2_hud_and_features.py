"""Tests for JARVIS v2.0.0 Obsidian & Champagne-Gold HUD and autonomous features."""

from __future__ import annotations

import base64
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from core.missions import MissionRunner
from memory.storage import MemoryManager
from tools.registry import TOOL_REGISTRY, auto_load_module_tools
from ui.server import app
from vision.camera import analyze_camera_image, capture_webcam_frame
from vision.tools import AnalyzeCameraTool

client = TestClient(app)


def _sample_png_b64() -> str:
    """Create a minimal base64 PNG data URL for camera vision tests."""
    img = Image.new("RGB", (32, 32), color=(230, 194, 128))
    buf = BytesIO()
    img.save(buf, format="PNG")
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def test_obsidian_gold_hud_and_splash_branding() -> None:
    """Verify the HUD and Electron splash screen serve v2.0.0 Obsidian-Gold styling."""
    res = client.get("/")
    assert res.status_code == 200
    html = res.text
    assert "v2.0.0" in html
    assert "#050507" in html
    assert "#e6c280" in html
    assert "Hello <span class=\"gold-name\" id=\"heroUserName\">Jayesh</span>" in html
    assert "What would you like to do today?" in html
    assert "System Status" in html
    assert "Quick Actions" in html
    assert "silkWavesCanvas" in html
    assert "globeCanvas" in html
    assert "action: 'voice_start'" in html
    assert "action: 'voice_stop'" in html
    assert "action: 'chat'" in html
    assert "data.type === 'voice_status'" in html
    assert "data.type === 'voice_turn'" in html

    splash = Path("desktop/splash.html").read_text(encoding="utf-8")
    assert "#050507" in splash
    assert "#e6c280" in splash
    assert "v2.0.0" in splash


def test_tools_endpoint_lists_live_registry_with_camera() -> None:
    """GET /api/tools must expose categorized live tools including analyze_camera."""
    auto_load_module_tools()
    assert "analyze_camera" in TOOL_REGISTRY

    res = client.get("/api/tools")
    assert res.status_code == 200
    tools = res.json()
    assert isinstance(tools, list)
    assert len(tools) >= 5
    ids = {t["id"] for t in tools}
    assert "analyze_camera" in ids
    assert all("category" in t and "icon" in t and "description" in t for t in tools)


def test_briefing_and_memory_overview_endpoints() -> None:
    """Verify startup briefing and aggregated memory overview endpoints."""
    brief = client.get("/api/briefing")
    assert brief.status_code == 200
    bdata = brief.json()
    assert "greeting" in bdata
    assert "Jayesh" in bdata["greeting"]
    assert "telemetry" in bdata
    assert isinstance(bdata["highlights"], list)

    mem = client.get("/api/memory/overview")
    assert mem.status_code == 200
    mdata = mem.json()
    assert "notes" in mdata
    assert "skills" in mdata
    assert "vector_stats" in mdata


@pytest.mark.asyncio
async def test_memory_delete_note(tmp_path: Path) -> None:
    """Verify deleting a note removes it cleanly from SQLite storage."""
    db_file = tmp_path / "test_notes.db"
    mgr = MemoryManager(db_path=str(db_file))
    note_id = await mgr.add_note("Test Title", "Test Body")
    assert note_id > 0

    deleted = await mgr.delete_note(note_id)
    assert deleted is True
    assert await mgr.delete_note(note_id) is False
    notes = await mgr.list_notes()
    assert all(n["id"] != note_id for n in notes)


def test_camera_vision_tool_and_api_with_mock_genai() -> None:
    """Verify physical camera analysis decodes HUD base64 snapshots without hardware."""
    mock_client = MagicMock()
    mock_resp = MagicMock()
    mock_resp.text = "A golden test swatch with crisp edges."
    mock_client.models.generate_content.return_value = mock_resp

    with patch.dict("os.environ", {"GEMINI_API_KEY": "AIza_mock_test_key"}), \
         patch("google.genai.Client", return_value=mock_client):
        res = client.post(
            "/api/camera/analyze",
            json={"prompt": "Describe this frame", "image_b64": _sample_png_b64()},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert "golden test swatch" in data["analysis"]

        # Direct function + BaseTool invocation
        tool = AnalyzeCameraTool()
        tool_res = tool.run(prompt="Check camera", image_path=data["image_path"])
        assert tool_res.success is True
        assert "golden test swatch" in tool_res.message

        # Clean up saved temp snap
        saved = Path(data["image_path"])
        if saved.exists():
            saved.unlink()


def test_camera_missing_hardware_fails_cleanly() -> None:
    """capture_webcam_frame and analyze_camera_image must fail cleanly without OpenCV/hardware."""
    err_res = analyze_camera_image(image_b64="not_valid_base64!!!")
    assert err_res["success"] is False
    assert "Failed to decode" in (err_res.get("error") or "")

    with patch.dict("sys.modules", {"cv2": None}):
        with pytest.raises(RuntimeError):
            capture_webcam_frame()


def test_mission_runner_and_api_endpoints() -> None:
    """Verify background missions launch immediately and complete via mocked core service."""
    import time

    runner = MissionRunner.get_instance()
    events = []
    runner.register_listener(lambda m: events.append((m["id"], m["status"])))

    async def _fake_handle_text(prompt, **kwargs):
        return {"text": "Researched topic cleanly.", "tool_steps": [], "file_path": None}

    with patch("core.service.handle_text", side_effect=_fake_handle_text):
        res = client.post(
            "/api/missions",
            json={"prompt": "Research solar battery storage", "title": "Solar Study"},
        )
        assert res.status_code == 200
        payload = res.json()
        assert payload["success"] is True
        mission_id = payload["mission"]["id"]

        # Wait briefly for daemon worker to finish cleanly while patch is active
        for _ in range(20):
            m = runner.get_mission(mission_id)
            if m and m.get("status") == "completed":
                break
            time.sleep(0.05)

        listed = client.get("/api/missions")
        assert listed.status_code == 200
        ids = [m["id"] for m in listed.json()["missions"]]
        assert mission_id in ids
        finished = runner.get_mission(mission_id)
        assert finished is not None
        assert finished["status"] == "completed"


def test_clipboard_sentinel_and_organizer_dry_run() -> None:
    """Verify clipboard classification and workspace organizer dry-run safety."""
    with patch("ui.server._read_clipboard_text_sync", return_value="https://github.com/Mercyy00/Project-A"):
        res = client.get("/api/clipboard/analyze")
        assert res.status_code == 200
        data = res.json()
        assert data["has_content"] is True
        assert data["kind"] == "url"
        assert len(data["suggested_actions"]) >= 1

    org = client.post("/api/sentinel/organize", json={"target": "workspace", "dry_run": True})
    assert org.status_code == 200
    odata = org.json()
    assert odata["success"] is True
    assert odata["dry_run"] is True


def test_real_time_app_status_focus_and_protected_close() -> None:
    """Verify OpenAppTool detects already-open apps, CheckAppStatusTool works, and CloseAppTool protects OS procs."""
    from tools.desktop_state import is_app_running
    from tools.system_tools import CheckAppStatusTool, CloseAppTool, OpenAppTool

    fake_wins = [
        {"hwnd": 101, "pid": 4242, "exe": "antigravity.exe", "title": "Project - A - Antigravity", "is_active": True, "is_minimized": False, "is_browser": False}
    ]
    with patch("tools.desktop_state.list_live_windows", return_value=fake_wins), \
         patch("tools.desktop_state.psutil.process_iter", return_value=[]):
        st = is_app_running("antigravity")
        assert st["running"] is True
        assert st["window_open"] is True
        assert 4242 in st["pids"]

        check_res = CheckAppStatusTool().run(app_name="antigravity")
        assert check_res.success is True
        assert "currently open" in check_res.message

        with patch("tools.desktop_state.focus_app_windows", return_value=True):
            open_res = OpenAppTool().run(app_name="antigravity")
            assert open_res.success is True
            assert open_res.data.get("already_open") is True

    # Protected OS process must be refused
    close_res = CloseAppTool().run(app_name="explorer.exe")
    assert close_res.success is False
    assert "protected" in close_res.message.lower()


def test_browser_tab_tracking_and_auto_close_browser_when_all_tabs_closed() -> None:
    """Verify open/closed tab tracking and automatic browser close when last tab is closed."""
    from tools.browser_tools import BrowserControlTool
    from tools.desktop_state import DesktopStateMonitor

    monitor = DesktopStateMonitor()
    monitor.record_tab_opened("GitHub - Project A", url="https://github.com/Mercyy00/Project-A")
    monitor.record_tab_opened("YouTube", url="https://youtube.com")

    closed = monitor.record_tab_closed("YouTube")
    assert closed is not None and closed["title"] == "YouTube"
    restored = monitor.record_tab_reopened()
    assert restored is not None and restored["title"] == "YouTube"

    # Simulate BrowserControlTool close_tab when only 1 tab remains -> browser closes cleanly
    tool = BrowserControlTool()
    states = iter([
        {"browser_open": True, "open_tabs": [{"title": "GitHub", "browser": "chrome.exe", "hwnd": 55, "active": True}], "closed_tabs": [], "active_tab": "GitHub", "open_count": 1, "closed_count": 0},
        {"browser_open": True, "open_tabs": [], "closed_tabs": [{"title": "GitHub"}], "active_tab": None, "open_count": 0, "closed_count": 1},
        {"browser_open": False, "open_tabs": [], "closed_tabs": [{"title": "GitHub"}], "active_tab": None, "open_count": 0, "closed_count": 1},
    ])
    mock_mon = MagicMock()
    mock_mon.refresh_browser_state.side_effect = lambda scan_uia=True: next(states)
    mock_mon.record_tab_closed.return_value = {"title": "GitHub"}

    with patch("tools.desktop_state.DesktopStateMonitor.get_instance", return_value=mock_mon), \
         patch.object(BrowserControlTool, "_focus_browser_window", return_value=True), \
         patch.object(BrowserControlTool, "_send_hotkey", return_value=True), \
         patch.object(BrowserControlTool, "_close_browser_windows", return_value=True) as mock_close_win:
        res = tool.run(action="close_tab")
        assert res.success is True
        assert res.data["browser_closed"] is True
        mock_close_win.assert_called_once()


def test_hud_live_hearing_pill_and_scrollbar_fix() -> None:
    """Verify voice live hearing caption renders outside textarea placeholder without OS scrollbar."""
    res = client.get("/")
    assert res.status_code == 200
    html = res.text
    assert 'id="liveHearingPill"' in html
    assert "setLiveHearingCaption" in html
    assert "promptInput.placeholder = data.text" not in html
    assert "check_app_status" in TOOL_REGISTRY
    assert "close_app" in TOOL_REGISTRY


def test_scraper_strips_ui_slop_arxiv_metadata_and_raw_latex() -> None:
    """Verify web scraper removes Grokipedia/arXiv UI clutter, metadata tables, fake charts, and LaTeX debris."""
    from creator.report_builder import extract_clean_page, synthesize_research_sections

    noisy_html = """
    <html><head><title>Quantum Error Correction</title></head><body>
      <p>Spotted something off? Help us get it right. Your edit is saved on this device.</p>
      <p>arXivLabs is a framework that allows collaborators to develop features directly on our website.</p>
      <p>Surface codes encode logical qubits in subsets of \\(n\\)-bit strings \\subseteq \\{0, 1\\}^n with distance d.</p>
      <table>
        <tr><th>Comments:</th><td>29 pages, 10 figures</td></tr>
        <tr><th>Subjects:</th><td>Quantum Physics (quant-ph)</td></tr>
      </table>
    </body></html>
    """
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.content = noisy_html.encode("utf-8")
    with patch("requests.get", return_value=mock_resp):
        parsed = extract_clean_page("https://arxiv.org/abs/1907.11157")

    assert "Spotted something off" not in parsed["text"]
    assert "arXivLabs" not in parsed["text"]
    assert "⊆" in parsed["text"]
    assert "\\(" not in parsed["text"]
    assert parsed["tables"] == []  # Sidebar metadata table must be filtered out

    # No fake len(text)//20 bar chart
    summary, sections, metrics, charts = synthesize_research_sections(
        "Quantum Error Correction",
        {
            "topic": "Quantum Error Correction",
            "sources": [
                {
                    "source_id": 1,
                    "title": "Surface Codes Review",
                    "url": "https://example.com/surface",
                    "snippet": "Surface codes protect logical qubits.",
                    "text": parsed["text"],
                    "retrieved_at": "2026-12-01",
                    "tables": [],
                }
            ],
        },
    )
    assert charts is None
    assert "Quantum Error Correction" in summary


def test_obsidian_gold_styles_across_pdf_docx_pptx_and_large_100_page_pdf(tmp_path: Path) -> None:
    """Verify obsidian_gold works across PDF/DOCX/PPTX and make_pdf scales cleanly beyond 100 pages with TOC."""
    from pypdf import PdfReader
    from creator.outline import select_theme_for_topic
    from creator.pdf_maker import make_pdf
    from creator.docx_maker import make_docx
    from creator.pptx_maker import make_pptx

    assert select_theme_for_topic("Quantum Error Correction") == "tech_innovation"
    assert select_theme_for_topic("Design an obsidian gold portfolio presentation") == "obsidian_gold"

    # Build a 60-chapter monograph -> must cleanly render 100+ PDF pages with Table of Contents & zero crashes
    para = (
        "Quantum stabilizer codes detect bit-flip and phase-flip syndromes using auxiliary ancilla measurements "
        "arranged on a two-dimensional topological lattice without collapsing the encoded logical superposition state. "
    ) * 14
    long_sections = [
        {
            "heading": f"Chapter {i}: Fault-Tolerant Lattice Surgery Architecture",
            "text": f"{para}\n\n{para}",
            "bullets": [
                f"Logical cycle error rate threshold ~0.8% for module {i}",
                "Magic state distillation overhead reduction via T-factory pipelining",
            ],
        }
        for i in range(1, 56)
    ]
    pdf_path = make_pdf(
        title="Fault-Tolerant Quantum Systems Monograph",
        sections=long_sections,
        theme="obsidian_gold",
        out_dir=str(tmp_path),
        auto_open=False,
        doc_type="research_paper",
    )
    reader = PdfReader(pdf_path)
    assert len(reader.pages) >= 100
    first_two = (reader.pages[0].extract_text() or "") + (reader.pages[1].extract_text() or "")
    assert "Table of Contents" in first_two or "IN THIS DOCUMENT" in first_two
    assert "STYLE: Clean Light" not in first_two

    docx_path = make_docx(
        title="Quantum Strategy Spec",
        sections=long_sections[:6],
        theme="obsidian_gold",
        out_dir=str(tmp_path),
        auto_open=False,
    )
    pptx_path = make_pptx(
        title="Quantum Briefing Deck",
        sections=long_sections[:4],
        theme="obsidian_gold",
        out_dir=str(tmp_path),
        auto_open=False,
    )
    assert Path(docx_path).exists()
    assert Path(pptx_path).exists()


def test_brain_document_prompt_parses_120_pages_and_obsidian_gold_style() -> None:
    """Verify brain routes multi-hundred page & custom styled PDF requests accurately."""
    from core.brain import JarvisBrain
    from tools.base import ToolResult

    brain = JarvisBrain()
    with patch("tools.registry.execute_tool", return_value=ToolResult(
        success=True,
        data={"file_path": "workspace/quantum.pdf"},
        message="Created.",
    )) as exec_mock:
        reply = brain.chat("Create a 120 pages PDF about Quantum Computing in obsidian gold style")

    assert "workspace/quantum.pdf" in reply
    call_args = exec_mock.call_args[0]
    assert call_args[0] == "create_document"
    payload = call_args[1]
    assert payload["pages"] == 120
    assert payload["depth"] == "detailed"
    assert payload["theme"] == "obsidian_gold"


@pytest.mark.asyncio
async def test_auto_memory_extractor_persists_facts_and_notes(tmp_path: Path) -> None:
    """Verify save-worthy personal/project facts & deadlines auto-save cleanly without duplicating trivial msgs."""
    from memory.auto_extractor import auto_update_memory
    from memory.manager import PreferenceManager

    prefs = PreferenceManager(storage_path=tmp_path / "prefs.json")
    mgr = MemoryManager(db_path=str(tmp_path / "auto_mem.db"))

    with patch("memory.manager.preference_manager", prefs):
        # 1. Trivial command must NOT pollute memory
        triv = await auto_update_memory("open chrome", "Opening Chrome.", memory_manager=mgr, use_llm=False)
        assert triv["updated"] is False

        # 2. Save-worthy user info must auto-extract facts + note
        res = await auto_update_memory(
            "My mentor is Prof. Sharma and my exam is on Friday morning. Remember that we use FastAPI for the backend.",
            "Understood, noted.",
            memory_manager=mgr,
            use_llm=False,
        )
        assert res["updated"] is True
        all_facts = prefs.get_all_facts()
        assert "mentor_or_guide" in all_facts
        assert "Prof. Sharma" in all_facts["mentor_or_guide"]
        assert "latest_schedule" in all_facts
        notes = await mgr.list_notes()
        assert len(notes) >= 1


def test_ui_has_zero_emojis_and_persistent_state_globe() -> None:
    """Verify ui/index.html contains zero emoji characters and keeps the morphing state globe visible in chat."""
    res = client.get("/")
    assert res.status_code == 200
    html = res.text

    # No Unicode emojis / pictographs
    assert all(ord(ch) <= 0x2600 for ch in html)

    # Persistent globe stays visible with state indicators even when .has-messages is active
    assert 'id="orbStatePill"' in html
    assert 'data-state="listening"' in html
    assert 'data-state="thinking"' in html
    assert 'data-state="executing_tool"' in html
    assert 'data-state="speaking"' in html
    assert "max-height: 0" not in html.split(".chat-view-body.has-messages .globe-section")[1][:180]
    assert 'id="factsGrid"' in html


def test_specific_tool_task_descriptions_and_progress_hook() -> None:
    """Verify tool execution produces specific human-readable task status strings."""
    from tools.registry import describe_tool_action, execute_tool, set_tool_progress_listener

    assert describe_tool_action("open_app", {"app_name": "antigravity"}) == "Opening antigravity..."
    assert describe_tool_action("check_app_status", {"app_name": "antigravity"}, completed=True) == "Checked antigravity status"
    assert describe_tool_action("browser_control", {"action": "close_tab"}) == "Closing active browser tab..."
    assert describe_tool_action("create_document", {"topic": "Quantum Computing", "kind": "pdf"}) == "Creating PDF: Quantum Computing..."
    assert describe_tool_action("analyze_camera") == "Analyzing webcam frame..."

    captured = []
    set_tool_progress_listener(lambda name, args, done: captured.append((name, done, describe_tool_action(name, args, completed=done))))
    try:
        res = execute_tool("get_system_stats", {})
        assert res.success is True
    finally:
        set_tool_progress_listener(None)

    assert ("get_system_stats", False, "Reading CPU, RAM & battery...") in captured
    assert ("get_system_stats", True, "Checked system stats") in captured


def test_human_message_composer_offline_and_llm(monkeypatch) -> None:
    """Verify rough words expand into natural human messages (offline + Gemini JSON modes)."""
    from messaging.composer import compose_human_message, infer_message_tone, looks_like_rough_notes

    assert looks_like_rough_notes("late 20 min traffic sorry") is True
    assert looks_like_rough_notes("Hey, how are you doing today?") is False
    assert infer_message_tone("leave tomorrow", recipient="Prof Sharma", channel="whatsapp") == "polite formal"

    # Offline fallback without GEMINI_API_KEY
    monkeypatch.setenv("GEMINI_API_KEY", "")
    casual = compose_human_message("late 20 min traffic sorry", recipient="Aryan", channel="whatsapp")
    assert casual["success"] is True
    assert casual["used_llm"] is False
    assert "Aryan" in casual["message"]
    assert "sorry" in casual["message"].lower() or "delay" in casual["message"].lower()

    email_draft = compose_human_message("sick leave tomorrow fever", recipient="HR", channel="email")
    assert email_draft["success"] is True
    assert email_draft["subject"]
    assert "Dear HR" in email_draft["message"]

    # Mocked Gemini JSON composer
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-123")
    fake_resp = MagicMock()
    fake_resp.text = '{"message": "Hey Aryan, stuck in heavy traffic right now — really sorry, I will be about 20 minutes late!", "subject": ""}'
    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = fake_resp
    with patch("google.genai.Client", return_value=fake_client):
        llm_res = compose_human_message("late 20 min traffic sorry", recipient="Aryan", channel="whatsapp")
    assert llm_res["success"] is True
    assert llm_res["used_llm"] is True
    assert "stuck in heavy traffic" in llm_res["message"]


def test_compose_message_tool_registry_preview_and_send(monkeypatch) -> None:
    """Verify compose_and_send_message tool is registered, previews drafts, and sends cleanly."""
    from tools.base import ToolResult
    from tools.registry import TOOL_REGISTRY, describe_tool_action

    assert "compose_and_send_message" in TOOL_REGISTRY
    assert describe_tool_action("compose_and_send_message", {"recipient": "Aryan", "send": True}) == "Writing human message for Aryan..."

    tool = TOOL_REGISTRY["compose_and_send_message"]
    monkeypatch.setenv("GEMINI_API_KEY", "")

    # 1. Draft preview only (send=False) should NOT invoke WhatsAppTool
    with patch("tools.whatsapp_tool.WhatsAppTool.send_message") as mock_wa:
        preview = tool.run(rough_notes="late 20 min traffic sorry", recipient="Aryan", channel="whatsapp", send=False)
        assert preview.success is True
        assert preview.data["sent"] is False
        assert "Aryan" in preview.data["drafted_message"]
        mock_wa.assert_not_called()

    # 2. Send immediately (send=True) over WhatsApp & Telegram
    with patch("tools.whatsapp_tool.WhatsAppTool.send_message", return_value=ToolResult(success=True, message="Sent")) as mock_wa:
        sent_wa = tool.run(rough_notes="late 20 min traffic sorry", recipient="Aryan", channel="whatsapp", send=True)
        assert sent_wa.success is True
        assert sent_wa.data["sent"] is True
        mock_wa.assert_called_once()
        sent_text = mock_wa.call_args.args[0]
        assert len(sent_text) > len("late 20 min traffic sorry")

    with patch("messaging.tools.send_telegram", return_value=True) as mock_tg:
        sent_tg = tool.run(rough_notes="Hey Aryan, on my way now!", channel="telegram", already_drafted=True, send=True)
        assert sent_tg.success is True
        mock_tg.assert_called_once_with("Hey Aryan, on my way now!")


def test_server_compose_and_whatsapp_intent_routing() -> None:
    """Verify server parses draft/compose prompts cleanly without breaking WhatsApp file sharing."""
    from ui.server import parse_compose_message_intent, parse_whatsapp_intent

    draft = parse_compose_message_intent("draft a message to Aryan: late 20 min traffic sorry")
    assert draft is not None
    assert draft["action"] == "compose"
    assert draft["recipient"] == "Aryan"
    assert draft["channel"] == "whatsapp"
    assert draft["send"] is False

    polite_send = parse_compose_message_intent("write a polite message to Prof Sharma saying leave tomorrow fever and send it")
    assert polite_send is not None
    assert polite_send["recipient"] == "Prof Sharma"
    assert polite_send["tone"] == "polite"
    assert polite_send["send"] is True
    assert "leave tomorrow fever" in polite_send["rough_notes"]

    email_draft = parse_compose_message_intent("compose an email to hr@acme.com about sick leave tomorrow")
    assert email_draft is not None
    assert email_draft["channel"] == "email"
    assert email_draft["recipient"] == "hr@acme.com"
    assert email_draft["send"] is False

    assert parse_compose_message_intent("send it") == {"action": "send_pending"}

    # Preserve WhatsApp intents cleanly
    assert parse_compose_message_intent("share file report.pdf with Aryan on whatsapp") is None
    wa_file = parse_whatsapp_intent("share file report.pdf with Aryan on whatsapp")
    assert wa_file is not None and wa_file["action"] == "send_file"
    assert parse_compose_message_intent("send message to Aryan: hello") is None
    assert parse_whatsapp_intent("send message to Aryan: hello") == {"action": "send", "contact": "Aryan", "message": "hello"}


@pytest.mark.asyncio
async def test_vajra_brand_identity_across_hud_and_server() -> None:
    """Verify user-facing branding cleanly presents VAJRA (Hindu mythology identity)."""
    from core.brain import DEFAULT_SYSTEM_PROMPT
    from ui.server import _generate_response

    assert "VAJRA" in DEFAULT_SYSTEM_PROMPT
    assert "Indra" in DEFAULT_SYSTEM_PROMPT

    res = client.get("/")
    assert res.status_code == 200
    assert "VAJRA v2.0.0" in res.text
    assert '<span class="brand-title">VAJRA</span>' in res.text
    assert Path("VAJRA.bat").exists()

    greet = await _generate_response("Hey VAJRA", session_user={"name": "User", "is_known": False})
    assert "VAJRA is online" in greet

    who = await _generate_response("Who are you?", session_user={"name": "User", "is_known": False})
    assert "VAJRA" in who
    assert "Indra" in who






