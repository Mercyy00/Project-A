"""Chat, live-voice, upload, and WebSocket broadcast service helpers."""

from __future__ import annotations

import asyncio
import datetime
import json
import logging
import os
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional

from fastapi import WebSocket

from memory.storage import MemoryManager
from ui.services.app_launcher import try_launch_system_app
from ui.services.intent_parsers import (
    current_user_state,
    detect_user_intro,
    get_deep_system_specs,
    is_time_or_date_query,
    parse_antigravity_intent,
    parse_browser_intent,
    parse_compose_message_intent,
    parse_dev_agent_intent,
    parse_file_manager_intent,
    parse_google_workspace_intent,
    parse_memory_intent,
    parse_mission_intent,
    parse_note_or_reminder,
    parse_protocol_intent,
    parse_research_report_intent,
    parse_semantic_memory_intent,
    parse_skill_learner_intent,
    parse_vision_mode_intent,
    parse_watchdog_intent,
    parse_whatsapp_intent,
    parse_youtube_intent,
    parse_youtube_music_intent,
)
from ui.services.response_formatter import format_clean_chat_response, normalize_command

logger = logging.getLogger(__name__)

memory_manager = MemoryManager()
_response_cache: Dict[str, str] = {}
_live_voice_engine: Optional[Any] = None
_live_voice_task: Optional[asyncio.Task[None]] = None
_live_voice_owner: Optional[WebSocket] = None
_active_hud_websockets: set[WebSocket] = set()

UPLOAD_DIR: Path = (Path("workspace") / "uploads").resolve()
MAX_UPLOAD_BYTES: int = 25 * 1024 * 1024
BLOCKED_EXT: set[str] = {".exe", ".bat", ".cmd", ".ps1", ".msi", ".dll", ".scr", ".vbs", ".js.exe"}


def cleanup_old_uploads(max_age_seconds: int = 86400) -> None:
    """Clean up uploaded attachment files older than 24 hours on server boot."""
    try:
        if not UPLOAD_DIR.exists():
            return
        now = time.time()
        for item in UPLOAD_DIR.iterdir():
            if item.is_file():
                try:
                    if (now - item.stat().st_mtime) > max_age_seconds:
                        item.unlink(missing_ok=True)
                except Exception:
                    pass
    except Exception:
        pass


def _valid_attachments(items: list) -> List[str]:
    """Only accept paths that resolve inside workspace/uploads/."""
    ok: List[str] = []
    for it in items or []:
        raw = it.get("path", "") if isinstance(it, dict) else str(it)
        p = Path(str(raw)).resolve()
        if p.is_file() and UPLOAD_DIR in p.parents:
            ok.append(str(p))
    return ok

async def _broadcast_hud_proactive_alert(alert_data: Dict[str, Any]) -> None:
    """Broadcasts proactive alerts from scheduler/watchdog to connected HUD WebSockets."""
    dead_sockets = []
    for ws in list(_active_hud_websockets):
        try:
            await ws.send_json({
                "type": "proactive_alert",
                "title": alert_data.get("title", "Proactive Alert"),
                "message": alert_data.get("message", ""),
                "level": alert_data.get("level", "warning"),
                "category": alert_data.get("category", "hardware"),
                "time": alert_data.get("formatted_time", ""),
            })
        except Exception:
            dead_sockets.append(ws)
    for ws in dead_sockets:
        _active_hud_websockets.discard(ws)


async def _broadcast_mission_update(mission_data: Dict[str, Any]) -> None:
    """Broadcast background mission progress and completion events to HUD WebSockets."""
    dead_sockets = []
    for ws in list(_active_hud_websockets):
        try:
            await ws.send_json({
                "type": "mission_update",
                "mission": mission_data,
            })
        except Exception:
            dead_sockets.append(ws)
    for ws in dead_sockets:
        _active_hud_websockets.discard(ws)


async def _broadcast_protocol_event(event_data: Dict[str, Any]) -> None:
    """Broadcast VAJRA Presentation Protocol transitions to all connected HUD WebSockets."""
    dead_sockets = []
    for ws in list(_active_hud_websockets):
        try:
            await ws.send_json(event_data)
        except Exception:
            dead_sockets.append(ws)
    for ws in dead_sockets:
        _active_hud_websockets.discard(ws)

async def _run_auto_memory_hook(user_text: str, assistant_text: str) -> None:
    """Persist chat turns and extract save-worthy facts/notes in background."""
    try:
        if user_text:
            await memory_manager.save_interaction(role="user", content=user_text)
        if assistant_text:
            await memory_manager.save_interaction(role="assistant", content=assistant_text)
        from memory.auto_extractor import auto_update_memory
        mem_res = await auto_update_memory(
            user_text=user_text,
            assistant_text=assistant_text,
            memory_manager=memory_manager,
            use_llm=True,
        )
        if mem_res.get("updated"):
            for ws in list(_active_hud_websockets):
                try:
                    await ws.send_json({"type": "memory_updated", **mem_res})
                except Exception:
                    _active_hud_websockets.discard(ws)
    except Exception as exc:
        logger.debug("Auto-memory hook skipped: %s", exc)

async def _start_live_voice(websocket: WebSocket) -> None:
    """Start the same persistent Gemini Live Charon voice used by Mark-LVI."""
    global _live_voice_engine, _live_voice_task, _live_voice_owner
    if _live_voice_task is not None and not _live_voice_task.done():
        await websocket.send_json({
            "type": "voice_status",
            "status": "connected" if getattr(_live_voice_engine, "connected", False) else "connecting",
            "voice": getattr(_live_voice_engine, "voice_name", "Charon"),
            "message": "The Live voice session is already active.",
        })
        return

    try:
        from voice.gemini_live import GeminiLiveEngine

        loop = asyncio.get_running_loop()

        def emit_voice_event(event: Dict[str, str]) -> None:
            async def send_event() -> None:
                try:
                    await websocket.send_json(event)
                except Exception:
                    pass
            loop.call_soon_threadsafe(lambda: asyncio.create_task(send_event()))

        engine = GeminiLiveEngine(event_callback=emit_voice_event)
        _live_voice_engine = engine
        _live_voice_owner = websocket

        async def run_voice_session() -> None:
            global _live_voice_engine, _live_voice_task, _live_voice_owner
            try:
                await engine.run()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                emit_voice_event({
                    "type": "voice_status", "status": "error",
                    "message": str(exc)[:300],
                })
            finally:
                if _live_voice_engine is engine:
                    _live_voice_engine = None
                    _live_voice_task = None
                    _live_voice_owner = None

        _live_voice_task = asyncio.create_task(run_voice_session(), name="jarvis-gemini-live-voice")
        await websocket.send_json({
            "type": "voice_status", "status": "connecting", "voice": engine.voice_name,
            "message": "Connecting to Gemini Live voice…",
        })
    except Exception as exc:
        _live_voice_engine = None
        _live_voice_task = None
        _live_voice_owner = None
        await websocket.send_json({
            "type": "voice_status", "status": "error", "message": str(exc)[:300],
        })


async def _stop_live_voice(websocket: Optional[WebSocket] = None) -> None:
    """Stop the shared Live session and release its microphone and speaker streams."""
    global _live_voice_engine, _live_voice_task, _live_voice_owner
    engine, task = _live_voice_engine, _live_voice_task
    if engine is None and task is None:
        return
    if websocket is not None and _live_voice_owner not in (None, websocket):
        return
    if engine is not None:
        engine.stop()
    if task is not None and not task.done():
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    _live_voice_engine = None
    _live_voice_task = None
    _live_voice_owner = None

async def _generate_response(user_text: str, session_user: Optional[Dict[str, Any]] = None) -> str:
    """Intelligently process and answer user questions directly from UI backend,
    supporting dynamic user personalization, deep system inspection, persistent notes/reminders,
    and ultra-fast (<1.5s) AI query generation.
    """
    if session_user is None:
        session_user = current_user_state

    cleaned = user_text.lower().strip()
    norm = normalize_command(user_text)
    active_name = session_user.get("name", "User")

    vision_mode_intent = parse_vision_mode_intent(user_text)
    if vision_mode_intent:
        action = vision_mode_intent["action"]
        for ws in list(_active_hud_websockets):
            try:
                await ws.send_json({"type": "ui_action", "action": action})
            except Exception:
                pass
        if action == "open_live_vision":
            return "Opening Live Vision mode now, sir. Show me what is in your hand."
        return "Closing Live Vision mode."

    mission_intent = parse_mission_intent(user_text)
    if mission_intent:
        from core.missions import MissionRunner

        mission = MissionRunner.get_instance().start_mission(
            prompt=mission_intent["prompt"],
            title=mission_intent["title"],
            source="chat",
            loop=asyncio.get_running_loop(),
        )
        for ws in list(_active_hud_websockets):
            try:
                await ws.send_json({"type": "ui_action", "action": "open_missions"})
            except Exception:
                pass
        return f"Added to your Missions queue, sir: '{mission['title']}'. You can track its live progress in the Missions section."

    # 0. Pure greeting / Wake acknowledgment
    skill_intent = parse_skill_learner_intent(user_text)
    if skill_intent:
        from tools.skill_tool import SkillLearnerTool
        s_tool = SkillLearnerTool()
        act = skill_intent.get("action", "")
        if act == "capabilities":
            return skill_intent["message"]
        res = s_tool.run(**skill_intent)
        return res.message

    mem_intent = parse_memory_intent(user_text)
    if mem_intent:
        from tools.skill_tool import SkillLearnerTool
        s_tool = SkillLearnerTool()
        act = mem_intent.get("action", "")
        res = s_tool.run(**mem_intent)
        if act == "set_user_name":
            new_name = mem_intent.get("user_name", active_name)
            current_user_state["name"] = new_name
            current_user_state["is_known"] = True
        return res.message

    ytm_intent = parse_youtube_music_intent(user_text)
    if ytm_intent:
        from tools.youtube_music_tool import YouTubeMusicTool
        ytm_tool = YouTubeMusicTool()
        target = active_name if session_user.get("is_known") else "Sir"
        act = ytm_intent.get("action", "")
        if act == "capabilities":
            return ytm_intent["message"]
        res = ytm_tool.run(**ytm_intent)
        return f"{res.message}, {target}."

    yt_intent = parse_youtube_intent(user_text)
    if yt_intent:
        from tools.youtube_tool import YouTubeControlTool
        yt_tool = YouTubeControlTool()
        target = active_name if session_user.get("is_known") else "Sir"
        act = yt_intent.get("action", "")
        if act == "capabilities":
            return yt_intent["message"]
        res = yt_tool.run(**yt_intent)
        return f"{res.message}, {target}."

    fm_intent = parse_file_manager_intent(user_text)
    if fm_intent:
        from tools.file_manager_tool import FileManagerTool
        fm_tool = FileManagerTool()
        target = active_name if session_user.get("is_known") else "Sir"
        act = fm_intent.get("action", "")
        if act == "capabilities":
            return fm_intent["message"]
        res = fm_tool.run(**fm_intent)
        if not res.success:
            return f"File operation failed: {res.message}, {target}."
        return f"{res.message}\nAction complete, {target}."

    browser_intent = parse_browser_intent(user_text)
    if browser_intent:
        from tools.browser_tools import BrowserControlTool
        b_tool = BrowserControlTool()
        target = active_name if session_user.get("is_known") else "Sir"
        act = browser_intent.get("action", "")
        if act == "capabilities":
            return browser_intent["message"]
        res = b_tool.run(**browser_intent)
        if not res.success:
            return f"Browser action failed: {res.message}, {target}."
        return f"{res.message}, {target}."

    dev_intent = parse_dev_agent_intent(user_text)
    if dev_intent:
        from tools.dev_tools import DevAgentTool
        d_tool = DevAgentTool()
        target = active_name if session_user.get("is_known") else "Sir"
        act = dev_intent.get("action", "")
        if act == "capabilities":
            return dev_intent["message"]
        res = d_tool.run(**dev_intent)
        if not res.success:
            return f"Developer action failed: {res.message}, {target}."
        return f"{res.message}\nAction complete, {target}."

    anti_intent = parse_antigravity_intent(user_text)
    if anti_intent:
        from tools.antigravity_tools import AntigravityControlTool
        a_tool = AntigravityControlTool()
        target = active_name if session_user.get("is_known") else "Sir"
        act = anti_intent.get("action", "")
        if act == "capabilities":
            return anti_intent["message"]
        res = a_tool.run(**anti_intent)
        if not res.success:
            return f"Antigravity action failed: {res.message}, {target}."
        return f"{res.message}, {target}."

    wa_intent = parse_whatsapp_intent(user_text)
    if wa_intent:
        from tools.whatsapp_tool import WhatsAppTool
        wa_tool = WhatsAppTool()
        target = active_name if session_user.get("is_known") else "Sir"
        if wa_intent["action"] == "open":
            res = wa_tool.open_whatsapp()
            return f"WhatsApp opened and focused, {target}." if res.success else f"{res.message}, {target}."
        elif wa_intent["action"] == "search":
            contact = wa_intent["contact"]
            res = wa_tool.search_contact(contact)
            return f"Found '{contact}' and opened chat, {target}." if res.success else f"{res.message}, {target}."
        elif wa_intent["action"] == "send_file":
            res = wa_tool.send_file(
                file_path=wa_intent["file_path"],
                contact=wa_intent.get("contact"),
                caption=wa_intent.get("caption")
            )
            if not res.success:
                return f"Could not share file: {res.message}, {target}."
            return f"{res.message}\nFile shared successfully, {target}."
        else:
            res = wa_tool.send_message(wa_intent["message"], contact=wa_intent.get("contact"))
            if not res.success:
                return f"Could not send message: {res.message}, {target}."
            return f"{res.message}, {target}."

    res_intent = parse_research_report_intent(user_text)
    if res_intent:
        from tools.web_tools import WebResearchReportTool
        r_tool = WebResearchReportTool()
        target = active_name if session_user.get("is_known") else "Sir"
        res = r_tool.run(**res_intent)
        if not res.success:
            return f"Research report failed: {res.message}, {target}."
        return f"{res.message}\nExecutive research report compiled, {target}."

    work_intent = parse_google_workspace_intent(user_text)
    if work_intent:
        target = active_name if session_user.get("is_known") else "Sir"
        if work_intent.get("tool") == "calendar":
            from tools.google_workspace_tool import GoogleCalendarTool
            c_tool = GoogleCalendarTool()
            res = c_tool.run(action=work_intent.get("action", "whats_on_tomorrow"))
            if not res.success:
                return f"Calendar action failed: {res.message}, {target}."
            return f"{res.message}\nCalendar schedule ready, {target}."
        else:
            from tools.google_workspace_tool import GmailTool
            g_tool = GmailTool()
            res = g_tool.run(action=work_intent.get("action", "list_unread"), reply_body=work_intent.get("reply_body"))
            if not res.success:
                return f"Email action failed: {res.message}, {target}."
            return f"{res.message}\nEmail action completed, {target}."

    sem_intent = parse_semantic_memory_intent(user_text)
    if sem_intent:
        from tools.semantic_memory_tool import SemanticMemoryTool
        s_tool = SemanticMemoryTool()
        target = active_name if session_user.get("is_known") else "Sir"
        res = s_tool.run(**sem_intent)
        if not res.success:
            return f"Memory retrieval failed: {res.message}, {target}."
        return f"{res.message}\nMemory retrieval complete, {target}."

    proto_intent = parse_protocol_intent(user_text)
    if proto_intent:
        from core.protocol import VajraProtocolDirector

        director = VajraProtocolDirector.get_instance()
        p_act = proto_intent.get("action", "start")
        presenter = active_name if session_user.get("is_known") else None
        if p_act == "start":
            p_state = await asyncio.to_thread(director.activate, audience=proto_intent.get("audience") or "class", presenter_name=presenter)
            await _broadcast_protocol_event({"type": "protocol_activate", "state": p_state})
            return f"VAJRA Presentation Protocol activated for {p_state['audience']}. Showcasing {p_state['total_chapters']} architectural PDFs."
        if p_act == "next":
            p_state = await asyncio.to_thread(director.next_chapter)
            await _broadcast_protocol_event({"type": "protocol_update", "state": p_state})
            return "Advanced VAJRA Presentation Protocol to the next PDF dossier."
        if p_act == "prev":
            p_state = await asyncio.to_thread(director.prev_chapter)
            await _broadcast_protocol_event({"type": "protocol_update", "state": p_state})
            return "Returned VAJRA Presentation Protocol to the previous PDF dossier."
        if p_act == "jump":
            p_state = await asyncio.to_thread(director.set_chapter, proto_intent.get("chapter_index", 0))
            await _broadcast_protocol_event({"type": "protocol_update", "state": p_state})
            return "Switched VAJRA Presentation Protocol chapter."
        p_state = await asyncio.to_thread(director.exit)
        await _broadcast_protocol_event({"type": "protocol_exit", "state": p_state})
        return "VAJRA Presentation Protocol closed."

    watch_intent = parse_watchdog_intent(user_text)
    if watch_intent:
        from tools.guardian_tool import HardwareWatchdogTool
        w_tool = HardwareWatchdogTool()
        target = active_name if session_user.get("is_known") else "Sir"
        res = w_tool.run(**watch_intent)
        if not res.success:
            return f"Hardware check failed: {res.message}, {target}."
        return f"{res.message}\nHardware status verified, {target}."
    greeting_triggers = (
        "hey vajra", "hi vajra", "hello vajra", "vajra", "ok vajra",
        "namaste vajra", "namaskar vajra", "suno vajra", "bol vajra", "uth vajra",
        "hey jarvis", "hi jarvis", "hello jarvis", "jarvis", "ok jarvis",
        "hey", "hello", "hi", "are you there", "namaste", "namaskar",
        "namaste jarvis", "namaskar jarvis", "suno jarvis", "bol jarvis", "uth jarvis"
    )
    norm_words = norm.split()
    greeting_tokens = {"hey", "hi", "hello", "vajra", "jarvis", "namaste", "namaskar", "suno", "bol", "uth", "ok", "there"}
    is_pure_greeting = (
        norm in greeting_triggers
        or (norm_words and all(w in greeting_tokens for w in norm_words))
        or (norm_words and norm_words[0] in ("hey", "hi", "hello", "namaste", "namaskar") and len(norm_words) <= 3)
    )
    if is_pure_greeting:
        user_suffix = f", {active_name}" if session_user.get("is_known") else ", Sir"
        is_mr_hi = any("ऀ" <= c <= "ॿ" for c in user_text) or any(w in norm_words for w in ("namaste", "namaskar", "suno", "bol", "ahes", "ka"))
        if is_mr_hi:
            return "हो, मी ऐकतोय. सांगा काय करू?"
        return f"Greetings! VAJRA is online and standing by{user_suffix}. How may I assist you?"

    # 1. User Identity Introduction
    detected_name = detect_user_intro(user_text)
    if detected_name:
        session_user["name"] = detected_name
        session_user["is_known"] = True
        current_user_state["name"] = detected_name
        current_user_state["is_known"] = True
        return f"Hello {detected_name}! I have updated my user registers. I am now configured specifically for you. How can I assist you today?"

    # 2. Reset user
    if norm in ("reset user", "forget my name", "switch user", "change user", "reset profile"):
        session_user["name"] = "User"
        session_user["is_known"] = False
        current_user_state["name"] = "User"
        current_user_state["is_known"] = False
        return "I have cleared my user registers to default neutral mode. How may I assist you?"

    # 3. User Identity Query
    if any(k in norm for k in ("who am i", "what is my name", "do you know my name", "whats my name", "what s my name", "maza naav kay")):
        if session_user.get("is_known"):
            return f"You are recognized as {active_name} in my active session. All memory vaults and task logs are dedicated to you."
        return "I currently address you as Sir. If you would like me to address you by your name, simply tell me 'I am [your name]' and I will remember it."

    # 4. Fast-Path Conversational Greetings
    greetings = (
        "heyy vajra", "hey vajra", "hi vajra", "hello vajra", "vajra",
        "heyy jarvis", "hey jarvis", "hi jarvis", "hello jarvis", "hi", "hello",
        "hey", "jarvis", "are you there", "good morning", "good evening", "good afternoon",
        "namaste", "namaskar"
    )
    if norm in greetings or any(norm == g for g in greetings):
        if session_user.get("is_known"):
            return f"Greetings {active_name}! VAJRA is online, listening, and ready for your command."
        return "Greetings! VAJRA is online, listening, and ready for your command."

    # 5. Assistant Self-Identity & Capabilities
    if norm in (
        "who are you", "what are you", "who r u", "tell me about yourself",
        "introduce yourself", "tu kon ahes", "tu kon aahes", "what is your name",
        "whats your name"
    ):
        target = active_name if session_user.get("is_known") else "you"
        return (
            f"I am VAJRA — named after Indra's sacred thunderbolt in Hindu mythology — an autonomous desktop AI assistant configured for {target}. "
            "I manage your PC applications, hardware telemetry, notes & reminders, and answer questions with high-speed intelligence."
        )

    if norm in (
        "what can you do", "what are your capabilities", "what can u do",
        "tu kay karu shaktos", "help", "commands", "features", "what are your features"
    ):
        return (
            "Here is what I can do for you:\n"
            "• **Launch Apps:** 'Open Chrome', 'Open WhatsApp', 'Launch Calculator', 'Terminal'\n"
            "• **PC Diagnostics:** 'What are my system specs?', 'Check CPU & RAM usage'\n"
            "• **Notes & Reminders:** 'Take a note: [text]', 'Remind me to [task]', 'What are my notes?'\n"
            "• **AI Knowledge:** Ask me any technical, coding, or general knowledge question!"
        )

    if norm in ("how are you", "how are you doing", "how r u", "kasa ahes", "kasa ahes tu", "kase ahat"):
        target = active_name if session_user.get("is_known") else "Sir"
        return f"All quantum registers and neural core systems are operating at peak efficiency, {target}. How may I serve you?"

    # 6. Active Tasks Inspection
    if any(k in norm for k in ("show active tasks", "running apps", "what processes", "active tasks", "running processes")):
        procs = get_running_user_processes(limit=8)
        if procs:
            lines = [f"• **{p['name']}** (PID: {p['pid']}, RAM: {p['ram_mb']} MB)" for p in procs]
            return "Active PC Tasks / Running Applications:\n" + "\n".join(lines)
        return "No significant background user tasks detected on this machine."

    # 7. Device File Search
    if norm.startswith(("search file", "search files", "find file", "find files", "search pc")):
        q = re.sub(r"^(?:search|find)\s+(?:files|file|pc)?\s*(?:for)?\s*", "", user_text, flags=re.IGNORECASE).strip()
        if q:
            matches = deep_search_user_files(q, max_results=5)
            if matches:
                lines = [f"• **{m['name']}** ({m['size_kb']}) in *{m['location']}*\n  `{m['path']}`" for m in matches]
                return f"Device File Search Results for '{q}':\n" + "\n".join(lines)
            return f"No files matching '{q}' were found across Desktop, Downloads, Documents, or Workspace."

    # 8. Live Time / Date
    if is_time_or_date_query(norm):
        now = datetime.datetime.now()
        time_str = now.strftime("%I:%M %p").lstrip("0")
        date_str = now.strftime("%A, %B %d, %Y")
        norm_words = norm.split()
        has_date_word = any(w in norm_words for w in ("date", "day", "tarikh", "aajchi", "today"))
        has_time_word = any(w in norm_words for w in ("time", "clock", "vajle", "samay", "baje", "vel"))
        if has_time_word and not has_date_word:
            return f"The current time is {time_str}."
        elif has_date_word and not has_time_word:
            return f"Today is {date_str}."
        return f"The current time is {time_str} on {date_str}."

    # 9. Real Hardware Telemetry Specs
    if any(k in norm for k in ("system info", "check system specs", "laptop specs", "my specs", "hardware specs", "specs")):
        return get_deep_system_specs()

    # 10. Persistent Notes / Reminders
    kind, content = parse_note_or_reminder(user_text)
    if kind and content:
        try:
            prefix = "[REMINDER] " if kind == "reminder" else "[NOTE] "
            title = prefix + (content[:30] + "..." if len(content) > 30 else content)
            note_id = await memory_manager.add_note(title=title, content=content)
            return f"Understood. I have logged this {kind} to SQLite memory (Reference ID #{note_id}): '{content}'."
        except Exception as exc:
            return f"Logged your {kind}: '{content}'."

    # 11. Core Gemini brain
    try:
        from core.service import handle_text
        brain_res = await handle_text(user_text, source="ui_internal")
        if brain_res and brain_res.get("text"):
            return brain_res["text"]
    except Exception as exc:
        print(f"[WARN] Core Gemini request failed: {exc}")

    return "I couldn't reach the assistant service to answer that request, sir."
