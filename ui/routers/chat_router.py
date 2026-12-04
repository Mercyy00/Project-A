"""HTTP chat and WebSocket HUD gateway router."""

from __future__ import annotations

import asyncio
import datetime
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from ui.services.auth import require_privileged_auth, verify_websocket_auth

from ui.services.chat_service import (
    _active_hud_websockets,
    _generate_response,
    _live_voice_engine,
    _live_voice_owner,
    _live_voice_task,
    _run_auto_memory_hook,
    _start_live_voice,
    _stop_live_voice,
    _valid_attachments,
    memory_manager,
)
from ui.services.intent_parsers import (
    current_user_state,
    detect_user_intro,
    is_time_or_date_query,
    parse_antigravity_intent,
    parse_browser_intent,
    parse_compose_message_intent,
    parse_dev_agent_intent,
    parse_file_manager_intent,
    parse_google_workspace_intent,
    parse_memory_intent,
    parse_mission_intent,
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
from ui.services.response_formatter import format_clean_chat_response, strip_unnecessary_filler

logger = logging.getLogger(__name__)
router = APIRouter()

class ChatPayload(BaseModel):
    """Payload for HTTP chat directive fallback."""
    text: Optional[str] = Field(None, description="Directive text")
    prompt: Optional[str] = Field(None, description="Directive prompt alias")
    message: Optional[str] = Field(None, description="Directive message alias")
    mode: str = Field("normal", description="Operating mode")
    attachments: Optional[List[Any]] = Field(None, description="Uploaded file attachment list")


@router.post("/api/chat", dependencies=[Depends(require_privileged_auth)])
async def http_chat(payload: ChatPayload) -> Dict[str, Any]:
    """Execute chat directive via HTTP fallback when WebSocket is offline."""
    try:
        from core.service import handle_text
        valid_atts = _valid_attachments(payload.attachments or [])
        result = await handle_text(
            payload.text or payload.prompt or payload.message or "",
            source="ui_http",
            mode=payload.mode,
            attachments=valid_atts or None,
        )
        if result.get("text", "").startswith("Subsystem execution error:"):
            raise HTTPException(
                status_code=503,
                detail="VAJRA core could not complete this request.",
            )
        if "text" in result and isinstance(result["text"], str):
            raw = result["text"]
            result["raw_text"] = raw
            result["text"] = format_clean_chat_response(strip_unnecessary_filler(raw))
        return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="VAJRA core is unavailable; this request was not completed.",
        ) from exc


@router.websocket("/ws")
@router.websocket("/ws/jarvis")
async def websocket_jarvis(websocket: WebSocket) -> None:
    """Real-time bi-directional WebSocket channel for HUD chat and telemetry."""
    if not await verify_websocket_auth(websocket):
        return
    await websocket.accept()
    _active_hud_websockets.add(websocket)
    session_user: Dict[str, Any] = {"name": "User", "is_known": False, "pending_draft": None}
    last_chat_msg = ""
    last_chat_time = 0.0
    try:
        while True:
            raw_data = await websocket.receive_text()
            try:
                payload = json.loads(raw_data)
            except json.JSONDecodeError:
                payload = {"action": "chat", "text": raw_data}

            action = payload.get("action", "chat")

            if action in ("voice_start", "start_voice"):
                await _start_live_voice(websocket)

            elif action in ("voice_stop", "stop_voice"):
                await _stop_live_voice(websocket)
                await websocket.send_json({
                    "type": "voice_status", "status": "stopped", "message": "Live voice disconnected."
                })

            elif action in ("chat", "command"):
                user_text = (payload.get("text") or payload.get("prompt") or payload.get("query") or "").strip()
                mode = payload.get("mode", "normal")
                raw_attachments = payload.get("attachments", [])
                attachments = _valid_attachments(raw_attachments)
                if not user_text and not attachments:
                    continue

                now_ts = time.time()
                if not attachments and user_text.lower() == last_chat_msg.lower() and (now_ts - last_chat_time) < 2.0:
                    continue
                last_chat_msg = user_text
                last_chat_time = now_ts

                norm = normalize_command(user_text)

                # Reset user request
                if not attachments and norm in ("reset user", "forget my name", "switch user", "change user", "reset profile"):
                    session_user["name"] = "User"
                    session_user["is_known"] = False
                    current_user_state["name"] = "User"
                    current_user_state["is_known"] = False
                    await websocket.send_json({"type": "user_identified", "name": "GUEST"})
                    await websocket.send_json({"type": "response", "text": "I have reset my user registers to default neutral mode. How may I assist you?"})
                    await websocket.send_json({"type": "status", "status": "idle"})
                    continue

                # Detect user introduction
                detected_name = detect_user_intro(user_text) if not attachments else None
                if detected_name:
                    session_user["name"] = detected_name
                    session_user["is_known"] = True
                    current_user_state["name"] = detected_name
                    current_user_state["is_known"] = True
                    await websocket.send_json({"type": "user_identified", "name": detected_name})

                # 1. Push thinking status to HUD
                await websocket.send_json({"type": "status", "status": "thinking"})

                vision_mode_intent = parse_vision_mode_intent(user_text) if not attachments else None
                if vision_mode_intent:
                    v_action = vision_mode_intent["action"]
                    await websocket.send_json({"type": "ui_action", "action": v_action})
                    reply_text = (
                        "Opening Live Vision mode now, sir. Show me what is in your hand."
                        if v_action == "open_live_vision"
                        else "Closing Live Vision mode."
                    )
                    await websocket.send_json({"type": "response", "text": reply_text})
                    await websocket.send_json({"type": "status", "status": "idle"})
                    continue

                mission_intent = parse_mission_intent(user_text) if not attachments else None
                if mission_intent:
                    from core.missions import MissionRunner

                    mission = MissionRunner.get_instance().start_mission(
                        prompt=mission_intent["prompt"],
                        title=mission_intent["title"],
                        source="hud_ws",
                        loop=asyncio.get_running_loop(),
                    )
                    await websocket.send_json({"type": "ui_action", "action": "open_missions"})
                    reply_text = f"Added to your Missions queue, sir: '{mission['title']}'. You can track its live progress in the Missions section."
                    await websocket.send_json({"type": "response", "text": reply_text})
                    await websocket.send_json({"type": "status", "status": "idle"})
                    continue

                # 2. Check routing
                norm_words = norm.split()
                is_time_query = False if attachments else is_time_or_date_query(norm)

                greeting_triggers = (
                    "hey vajra", "hi vajra", "hello vajra", "vajra", "ok vajra",
                    "namaste vajra", "namaskar vajra", "suno vajra", "bol vajra", "uth vajra",
                    "hey jarvis", "hi jarvis", "hello jarvis", "jarvis", "ok jarvis",
                    "hey", "hello", "hi", "are you there", "namaste", "namaskar",
                    "namaste jarvis", "namaskar jarvis", "suno jarvis", "bol jarvis", "uth jarvis"
                )
                greeting_tokens = {"hey", "hi", "hello", "vajra", "jarvis", "namaste", "namaskar", "suno", "bol", "uth", "ok", "there"}
                is_pure_greeting = False if attachments else (
                    norm in greeting_triggers
                    or (norm_words and all(w in greeting_tokens for w in norm_words))
                    or (norm_words and norm_words[0] in ("hey", "hi", "hello", "namaste", "namaskar") and len(norm_words) <= 3)
                )

                skill_intent = parse_skill_learner_intent(user_text) if not attachments else None
                mem_intent = parse_memory_intent(user_text) if not attachments and not skill_intent else None
                protocol_intent = parse_protocol_intent(user_text) if not attachments and not skill_intent and not mem_intent else None
                raw_compose_intent = parse_compose_message_intent(user_text) if not attachments and not skill_intent and not mem_intent and not protocol_intent else None
                compose_intent = (
                    raw_compose_intent
                    if raw_compose_intent and (raw_compose_intent.get("action") != "send_pending" or session_user.get("pending_draft"))
                    else None
                )
                wa_intent = parse_whatsapp_intent(user_text) if not attachments and not skill_intent and not mem_intent and not protocol_intent and not compose_intent else None
                ytm_intent = parse_youtube_music_intent(user_text) if not attachments and not skill_intent and not mem_intent and not protocol_intent and not compose_intent and not wa_intent else None
                yt_intent = parse_youtube_intent(user_text) if not attachments and not skill_intent and not mem_intent and not protocol_intent and not compose_intent and not wa_intent and not ytm_intent else None
                fm_intent = parse_file_manager_intent(user_text) if not attachments and not skill_intent and not mem_intent and not protocol_intent and not compose_intent and not wa_intent and not ytm_intent and not yt_intent else None
                browser_intent = parse_browser_intent(user_text) if not attachments and not skill_intent and not mem_intent and not protocol_intent and not compose_intent and not wa_intent and not ytm_intent and not yt_intent and not fm_intent else None
                dev_intent = parse_dev_agent_intent(user_text) if not attachments and not skill_intent and not mem_intent and not protocol_intent and not compose_intent and not wa_intent and not ytm_intent and not yt_intent and not fm_intent and not browser_intent else None
                anti_intent = parse_antigravity_intent(user_text) if not attachments and not skill_intent and not mem_intent and not protocol_intent and not compose_intent and not wa_intent and not ytm_intent and not yt_intent and not fm_intent and not browser_intent and not dev_intent else None
                research_intent = parse_research_report_intent(user_text) if not attachments and not (skill_intent or mem_intent or protocol_intent or compose_intent or wa_intent or ytm_intent or yt_intent or fm_intent or browser_intent or dev_intent or anti_intent) else None
                workspace_intent = parse_google_workspace_intent(user_text) if not attachments and not (skill_intent or mem_intent or protocol_intent or compose_intent or wa_intent or ytm_intent or yt_intent or fm_intent or browser_intent or dev_intent or anti_intent or research_intent) else None
                sem_intent = parse_semantic_memory_intent(user_text) if not attachments and not (skill_intent or mem_intent or protocol_intent or compose_intent or wa_intent or ytm_intent or yt_intent or fm_intent or browser_intent or dev_intent or anti_intent or research_intent or workspace_intent) else None
                watchdog_intent = parse_watchdog_intent(user_text) if not attachments and not (skill_intent or mem_intent or protocol_intent or compose_intent or wa_intent or ytm_intent or yt_intent or fm_intent or browser_intent or dev_intent or anti_intent or research_intent or workspace_intent or sem_intent) else None
                launch_info = try_launch_system_app(user_text) if not attachments and not (skill_intent or mem_intent or protocol_intent or compose_intent or wa_intent or ytm_intent or yt_intent or fm_intent or browser_intent or dev_intent or anti_intent or research_intent or workspace_intent or sem_intent or watchdog_intent) else None
                tool_steps = []
                if skill_intent:
                    from tools.skill_tool import SkillLearnerTool
                    s_tool = SkillLearnerTool()
                    act = skill_intent.get("action", "")
                    if act == "capabilities":
                        reply_text = skill_intent["message"]
                        tool_steps = ["skill_learner_capabilities()"]
                    else:
                        res = s_tool.run(**skill_intent)
                        reply_text = res.message
                        tool_steps = [f"skill_learner(action='{act}')"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif mem_intent:
                    from tools.skill_tool import SkillLearnerTool
                    s_tool = SkillLearnerTool()
                    act = mem_intent.get("action", "")
                    res = s_tool.run(**mem_intent)
                    if act == "set_user_name":
                        new_name = mem_intent.get("user_name", session_user["name"])
                        current_user_state["name"] = new_name
                        current_user_state["is_known"] = True
                        session_user["name"] = new_name
                        session_user["is_known"] = True
                    reply_text = res.message
                    tool_steps = [f"skill_learner(action='{act}')"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif protocol_intent:
                    from core.protocol import VajraProtocolDirector

                    director = VajraProtocolDirector.get_instance()
                    p_act = protocol_intent.get("action", "start")
                    presenter = session_user["name"] if session_user.get("is_known") else None
                    if p_act == "start":
                        await websocket.send_json({
                            "type": "tool_step",
                            "tool": "vajra_protocol",
                            "task": "Building showcase PDFs & activating VAJRA Protocol...",
                            "completed": False,
                        })
                        p_state = await asyncio.to_thread(
                            director.activate,
                            audience=protocol_intent.get("audience") or "class",
                            presenter_name=presenter,
                        )
                        await websocket.send_json({"type": "protocol_activate", "state": p_state})
                        reply_text = (
                            f"VAJRA Presentation Protocol activated for {p_state['audience']}. "
                            f"Displaying {p_state['total_chapters']} architectural PDF dossiers on screen."
                        )
                        tool_steps = ["vajra_protocol(action='start')"]
                    elif p_act == "next":
                        p_state = await asyncio.to_thread(director.next_chapter)
                        await websocket.send_json({"type": "protocol_update", "state": p_state})
                        ch = p_state["chapters"][p_state["current_index"]] if p_state["chapters"] else {}
                        reply_text = f"Advanced VAJRA Protocol to {ch.get('title', 'next dossier')}."
                        tool_steps = ["vajra_protocol(action='next')"]
                    elif p_act == "prev":
                        p_state = await asyncio.to_thread(director.prev_chapter)
                        await websocket.send_json({"type": "protocol_update", "state": p_state})
                        ch = p_state["chapters"][p_state["current_index"]] if p_state["chapters"] else {}
                        reply_text = f"Returned VAJRA Protocol to {ch.get('title', 'previous dossier')}."
                        tool_steps = ["vajra_protocol(action='prev')"]
                    elif p_act == "jump":
                        p_state = await asyncio.to_thread(director.set_chapter, protocol_intent.get("chapter_index", 0))
                        await websocket.send_json({"type": "protocol_update", "state": p_state})
                        ch = p_state["chapters"][p_state["current_index"]] if p_state["chapters"] else {}
                        reply_text = f"Switched VAJRA Protocol to {ch.get('title', 'dossier')}."
                        tool_steps = ["vajra_protocol(action='jump')"]
                    else:
                        p_state = await asyncio.to_thread(director.exit)
                        await websocket.send_json({"type": "protocol_exit", "state": p_state})
                        reply_text = "VAJRA Presentation Protocol closed. Returning to main command HUD."
                        tool_steps = ["vajra_protocol(action='exit')"]

                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif compose_intent:
                    from messaging.tools import ComposeMessageTool

                    composer_tool = ComposeMessageTool()
                    user_suffix = f", {session_user['name']}" if session_user["is_known"] else ", Sir"
                    sender_hint = session_user["name"] if session_user.get("is_known") else None
                    act = compose_intent.get("action", "compose")

                    if act == "send_pending" and session_user.get("pending_draft"):
                        pending = session_user["pending_draft"]
                        res = await asyncio.to_thread(
                            composer_tool.run,
                            rough_notes=pending["message"],
                            recipient=pending.get("recipient") or "",
                            channel=pending.get("channel") or "whatsapp",
                            tone="exact",
                            subject=pending.get("subject") or "",
                            already_drafted=True,
                            send=True,
                        )
                        if res.success:
                            session_user["pending_draft"] = None
                            reply_text = f"{res.message}{user_suffix}"
                        else:
                            reply_text = f"Could not send the drafted message: {res.message}{user_suffix}"
                        tool_steps = [f"compose_and_send_message(channel='{pending.get('channel')}', send=True)"]
                    else:
                        rec = compose_intent.get("recipient") or ""
                        ch = compose_intent.get("channel") or "whatsapp"
                        tone = compose_intent.get("tone") or "auto"
                        send_now = bool(compose_intent.get("send"))
                        res = await asyncio.to_thread(
                            composer_tool.run,
                            rough_notes=compose_intent["rough_notes"],
                            recipient=rec,
                            channel=ch,
                            tone=tone,
                            send=send_now,
                        )
                        if res.success:
                            draft_msg = (res.data or {}).get("drafted_message") or (res.data or {}).get("message") or ""
                            draft_subj = (res.data or {}).get("subject", "")
                            if send_now:
                                session_user["pending_draft"] = None
                                reply_text = f"{res.message}{user_suffix}"
                            else:
                                session_user["pending_draft"] = {
                                    "recipient": rec,
                                    "channel": ch,
                                    "message": draft_msg,
                                    "subject": draft_subj,
                                }
                                subj_line = f"Subject: {draft_subj}\n\n" if draft_subj else ""
                                target_label = f" for {rec}" if rec else ""
                                reply_text = (
                                    f"Here is a drafted {ch} message{target_label}{user_suffix}:\n\n"
                                    f"{subj_line}{draft_msg}\n\n"
                                    f"Reply \"send it\" whenever you want me to send this."
                                )
                        else:
                            reply_text = f"I could not compose that message: {res.message}{user_suffix}"
                        tool_steps = [f"compose_and_send_message(channel='{ch}', send={send_now})"]

                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif wa_intent:
                    from tools.whatsapp_tool import WhatsAppTool
                    wa_tool = WhatsAppTool()
                    user_suffix = f", {session_user['name']}" if session_user["is_known"] else ", Sir"
                    if wa_intent["action"] == "open":
                        res = wa_tool.open_whatsapp()
                        if res.success:
                            reply_text = f"WhatsApp opened and brought to focus{user_suffix}."
                        else:
                            reply_text = f"{res.message}{user_suffix}."
                        tool_steps = ["whatsapp_open()"]
                    elif wa_intent["action"] == "search":
                        contact = wa_intent["contact"]
                        res = wa_tool.search_contact(contact)
                        if res.success:
                            reply_text = f"Searching for '{contact}' in WhatsApp and opening the chat{user_suffix}."
                        else:
                            reply_text = f"I could not search for '{contact}' because {res.message}{user_suffix}."
                        tool_steps = [f"whatsapp_search('{contact}')"]
                    elif wa_intent["action"] == "send_file":
                        file_p = wa_intent["file_path"]
                        contact = wa_intent.get("contact")
                        caption = wa_intent.get("caption")
                        res = wa_tool.send_file(file_path=file_p, contact=contact, caption=caption)
                        if res.success:
                            reply_text = f"{res.message}{user_suffix}."
                        else:
                            reply_text = f"Could not share file: {res.message}{user_suffix}."
                        tool_steps = [f"whatsapp_send_file('{file_p}')"]
                    else:
                        msg = wa_intent["message"]
                        contact = wa_intent.get("contact")
                        composed_from_notes = False
                        try:
                            from messaging.composer import compose_human_message, looks_like_rough_notes
                            if looks_like_rough_notes(msg):
                                sender_hint = session_user["name"] if session_user.get("is_known") else None
                                drafted = await asyncio.to_thread(
                                    compose_human_message,
                                    msg,
                                    recipient=contact,
                                    channel="whatsapp",
                                    sender_name=sender_hint,
                                )
                                if drafted.get("success") and drafted.get("message"):
                                    msg = drafted["message"]
                                    composed_from_notes = True
                        except Exception:
                            pass
                        res = wa_tool.send_message(msg, contact=contact)
                        if res.success:
                            target_name = contact or WhatsAppTool._last_searched_contact or "your contact"
                            prefix = "Drafted and sent human message" if composed_from_notes else "Message sent"
                            reply_text = f"{prefix} to {target_name} on WhatsApp: '{msg}'{user_suffix}."
                        else:
                            reply_text = f"I could not send your message because {res.message}{user_suffix}."
                        tool_steps = [f"whatsapp_send('{msg}')"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif ytm_intent:
                    from tools.youtube_music_tool import YouTubeMusicTool
                    ytm_tool = YouTubeMusicTool()
                    user_suffix = f", {session_user['name']}" if session_user["is_known"] else ", Sir"
                    act = ytm_intent.get("action", "")
                    if act == "capabilities":
                        reply_text = ytm_intent["message"]
                        tool_steps = ["youtube_music_capabilities()"]
                    else:
                        res = ytm_tool.run(**ytm_intent)
                        reply_text = f"{res.message}{user_suffix}"
                        tool_steps = [f"youtube_music_control(action='{act}')"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif yt_intent:
                    from tools.youtube_tool import YouTubeControlTool
                    yt_tool = YouTubeControlTool()
                    user_suffix = f", {session_user['name']}" if session_user["is_known"] else ", Sir"
                    act = yt_intent.get("action", "")
                    if act == "capabilities":
                        reply_text = yt_intent["message"]
                        tool_steps = ["youtube_capabilities()"]
                    else:
                        res = yt_tool.run(**yt_intent)
                        reply_text = f"{res.message}{user_suffix}"
                        tool_steps = [f"youtube_control(action='{act}')"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif fm_intent:
                    from tools.file_manager_tool import FileManagerTool
                    fm_tool = FileManagerTool()
                    user_suffix = f", {session_user['name']}" if session_user["is_known"] else ", Sir"
                    act = fm_intent.get("action", "")
                    if act == "capabilities":
                        reply_text = fm_intent["message"]
                        tool_steps = ["file_manager_capabilities()"]
                    else:
                        res = fm_tool.run(**fm_intent)
                        if res.success:
                            reply_text = f"{res.message}\nAction complete{user_suffix}."
                        else:
                            reply_text = f"Action failed: {res.message}{user_suffix}."
                        tool_steps = [f"file_manager_control(action='{act}')"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif browser_intent:
                    from tools.browser_tools import BrowserControlTool
                    b_tool = BrowserControlTool()
                    user_suffix = f", {session_user['name']}" if session_user["is_known"] else ", Sir"
                    act = browser_intent.get("action", "")
                    if act == "capabilities":
                        reply_text = browser_intent["message"]
                        tool_steps = ["browser_capabilities()"]
                    else:
                        res = b_tool.run(**browser_intent)
                        reply_text = f"{res.message}{user_suffix}"
                        tool_steps = [f"browser_control(action='{act}')"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif dev_intent:
                    from tools.dev_tools import DevAgentTool
                    d_tool = DevAgentTool()
                    user_suffix = f", {session_user['name']}" if session_user["is_known"] else ", Sir"
                    act = dev_intent.get("action", "")
                    if act == "capabilities":
                        reply_text = dev_intent["message"]
                        tool_steps = ["dev_agent_capabilities()"]
                    else:
                        res = d_tool.run(**dev_intent)
                        if res.success:
                            reply_text = f"{res.message}\nAction complete{user_suffix}."
                        else:
                            reply_text = f"Action failed: {res.message}{user_suffix}."
                        tool_steps = [f"dev_agent(action='{act}')"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif anti_intent:
                    from tools.antigravity_tools import AntigravityControlTool
                    a_tool = AntigravityControlTool()
                    user_suffix = f", {session_user['name']}" if session_user["is_known"] else ", Sir"
                    act = anti_intent.get("action", "")
                    if act == "capabilities":
                        reply_text = anti_intent["message"]
                        tool_steps = ["antigravity_capabilities()"]
                    else:
                        res = a_tool.run(**anti_intent)
                        reply_text = f"{res.message}{user_suffix}"
                        tool_steps = [f"antigravity_control(action='{act}')"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif research_intent:
                    from tools.web_tools import WebResearchReportTool
                    r_tool = WebResearchReportTool()
                    user_suffix = f", {session_user['name']}" if session_user["is_known"] else ", Sir"
                    res = r_tool.run(**research_intent)
                    if res.success:
                        reply_text = f"{res.message}\nExecutive research report compiled{user_suffix}."
                    else:
                        reply_text = f"Research report failed: {res.message}{user_suffix}."
                    tool_steps = [f"research_and_report('{research_intent.get('topic')}')"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif workspace_intent:
                    user_suffix = f", {session_user['name']}" if session_user["is_known"] else ", Sir"
                    if workspace_intent.get("tool") == "calendar":
                        from tools.google_workspace_tool import GoogleCalendarTool
                        c_tool = GoogleCalendarTool()
                        act = workspace_intent.get("action", "whats_on_tomorrow")
                        res = c_tool.run(action=act)
                        if res.success:
                            reply_text = f"{res.message}\nSchedule ready{user_suffix}."
                        else:
                            reply_text = f"Calendar action failed: {res.message}{user_suffix}."
                        tool_steps = [f"google_calendar(action='{act}')"]
                    else:
                        from tools.google_workspace_tool import GmailTool
                        g_tool = GmailTool()
                        act = workspace_intent.get("action", "list_unread")
                        res = g_tool.run(action=act, reply_body=workspace_intent.get("reply_body"))
                        if res.success:
                            reply_text = f"{res.message}\nEmail action completed{user_suffix}."
                        else:
                            reply_text = f"Email action failed: {res.message}{user_suffix}."
                        tool_steps = [f"gmail(action='{act}')"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif sem_intent:
                    from tools.semantic_memory_tool import SemanticMemoryTool
                    s_tool = SemanticMemoryTool()
                    user_suffix = f", {session_user['name']}" if session_user["is_known"] else ", Sir"
                    act = sem_intent.get("action", "")
                    res = s_tool.run(**sem_intent)
                    if res.success:
                        reply_text = f"{res.message}\nMemory retrieval complete{user_suffix}."
                    else:
                        reply_text = f"Memory retrieval failed: {res.message}{user_suffix}."
                    tool_steps = [f"semantic_memory(action='{act}')"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif watchdog_intent:
                    from tools.guardian_tool import HardwareWatchdogTool
                    w_tool = HardwareWatchdogTool()
                    user_suffix = f", {session_user['name']}" if session_user["is_known"] else ", Sir"
                    act = watchdog_intent.get("action", "check_status")
                    res = w_tool.run(**watchdog_intent)
                    if res.success:
                        reply_text = f"{res.message}\nSystem watchdog verified{user_suffix}."
                    else:
                        reply_text = f"System watchdog check failed: {res.message}{user_suffix}."
                    tool_steps = [f"hardware_watchdog(action='{act}')"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif launch_info:
                    app_label = str(launch_info.label if hasattr(launch_info, 'label') else launch_info[0])
                    task_detail = launch_info.detail if hasattr(launch_info, 'detail') else (launch_info[1] if len(launch_info) > 1 else None)
                    user_suffix = f", {session_user['name']}" if session_user["is_known"] else ""
                    if task_detail:
                        reply_text = f"Opening {app_label} for you now{user_suffix}. {task_detail}"
                    else:
                        reply_text = f"Opening {app_label} for you now{user_suffix}."
                    tool_steps = [f"open_app({app_label})"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif is_pure_greeting:
                    user_suffix = f", {session_user['name']}" if session_user["is_known"] else ", Sir"
                    is_mr_hi = any("ऀ" <= c <= "ॿ" for c in user_text) or any(w in norm_words for w in ("namaste", "namaskar", "suno", "bol", "ahes", "ka"))
                    if is_mr_hi:
                        reply_text = "हो, मी ऐकतोय. सांगा काय करू?"
                    else:
                        reply_text = f"Greetings! VAJRA is online and standing by{user_suffix}. How may I assist you?"
                    tool_steps = ["wake_listener()"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                elif is_time_query:
                    now = datetime.datetime.now()
                    time_str = now.strftime("%I:%M %p").lstrip("0")
                    date_str = now.strftime("%A, %B %d, %Y")
                    has_date_word = any(w in norm_words for w in ("date", "day", "tarikh", "aajchi", "today"))
                    has_time_word = any(w in norm_words for w in ("time", "clock", "vajle", "samay", "baje", "vel"))
                    if has_time_word and not has_date_word:
                        reply_text = f"The current time is {time_str}."
                    elif has_date_word and not has_time_word:
                        reply_text = f"Today is {date_str}."
                    else:
                        reply_text = f"The current time is {time_str} on {date_str}."
                    tool_steps = ["get_system_time()"]
                    try:
                        await memory_manager.save_interaction(role="user", content=user_text)
                        await memory_manager.save_interaction(role="assistant", content=reply_text)
                    except Exception:
                        pass
                else:
                    # 3. Stream Gemini output so the first words reach the HUD
                    # immediately, while the brain lock preserves turn ordering.
                    reply_text = ""
                    try:
                        from core.service import handle_text_stream, handle_text
                        if attachments:
                            await websocket.send_json({"type": "response_start"})
                            res = await handle_text(user_text, source="ui", mode=mode, attachments=attachments)
                            reply_text = res.get("text", "")
                            tool_steps = res.get("tool_steps", [])
                            if reply_text:
                                await websocket.send_json({"type": "response_chunk", "text": reply_text})
                        else:
                            await websocket.send_json({"type": "response_start"})
                            async for event in handle_text_stream(user_text, source="ui", mode=mode):
                                event_type = event.get("type")
                                if event_type == "chunk":
                                    reply_text += str(event.get("text", ""))
                                    await websocket.send_json({"type": "response_chunk", "text": event.get("text", "")})
                                elif event_type == "tool_step":
                                    await websocket.send_json(event)
                                elif event_type == "done":
                                    reply_text = str(event.get("text", reply_text))
                                    tool_steps = event.get("tool_steps", [])
                                elif event_type == "interrupted":
                                    reply_text = str(event.get("text", reply_text)) or "Request interrupted."
                    except Exception:
                        reply_text = ""

                    if not reply_text and not attachments:
                        reply_text = await _generate_response(user_text, session_user=session_user)

                    # Strip conversational filler to ensure exact answers only (preserve full text on attachments)
                    if not attachments:
                        reply_text = strip_unnecessary_filler(reply_text)

                # 4. Broadcast executed tool steps to HUD (Activity feed only)
                if tool_steps:
                    await websocket.send_json({"type": "tool_steps", "steps": tool_steps})

                # Detect created file in output
                created_file = None
                m_file = re.search(
                    r"(?:saved (?:at|to)|created (?:the )?(?:PDF|DOCX|PPTX|website|HTML) document(?: at)?|document (?:'[^']+' )?successfully created at:?)\s+([A-Za-z]:\\[^ \n\r\t]+|\/[^ \n\r\t]+|\S+\.(?:pdf|docx|pptx|html))",
                    reply_text,
                    re.IGNORECASE
                )
                if m_file:
                    created_file = m_file.group(1).rstrip(".,;:")

                clean_reply = format_clean_chat_response(reply_text)

                # 5. Push clean response and reset to idle
                resp_payload: Dict[str, Any] = {"type": "response", "text": clean_reply, "raw_text": reply_text}
                if created_file:
                    resp_payload["file_path"] = created_file
                    resp_payload["auto_open_path"] = created_file

                await websocket.send_json(resp_payload)
                await websocket.send_json({"type": "status", "status": "idle"})
                if user_text or clean_reply:
                    asyncio.create_task(_run_auto_memory_hook(user_text, clean_reply))

            elif action == "set_user":
                name = payload.get("name", "").strip()
                if name:
                    session_user["name"] = name
                    session_user["is_known"] = True
                    current_user_state["name"] = name
                    current_user_state["is_known"] = True
                    await websocket.send_json({"type": "user_identified", "name": name})
                else:
                    session_user["name"] = "User"
                    session_user["is_known"] = False
                    current_user_state["name"] = "User"
                    current_user_state["is_known"] = False
                    await websocket.send_json({"type": "user_identified", "name": "GUEST"})

            elif action == "get_telemetry":
                try:
                    from tools.system_tools import GetSystemStatsTool
                    stats = GetSystemStatsTool().run()
                    await websocket.send_json({"type": "telemetry", "data": stats.data})
                except Exception:
                    pass

            elif action == "start_mission":
                mission_prompt = str(payload.get("prompt", "")).strip()
                mission_title = str(payload.get("title", "")).strip() or None
                raw_att = _valid_attachments(payload.get("attachments", []))
                if mission_prompt:
                    try:
                        from core.missions import MissionRunner
                        mission = MissionRunner.get_instance().start_mission(
                            prompt=mission_prompt,
                            title=mission_title,
                            source="hud_ws",
                            attachments=raw_att,
                            loop=asyncio.get_running_loop(),
                        )
                        await websocket.send_json({"type": "mission_update", "mission": mission})
                    except Exception as m_exc:
                        await websocket.send_json({"type": "error", "text": f"Mission launch failed: {m_exc}"})

            elif action == "get_briefing":
                try:
                    briefing = await get_briefing()
                    await websocket.send_json({"type": "briefing", "data": briefing})
                except Exception as b_exc:
                    await websocket.send_json({"type": "error", "text": f"Briefing failed: {b_exc}"})

            elif action == "ping":
                await websocket.send_json({"type": "pong"})

    except WebSocketDisconnect:
        await _stop_live_voice(websocket)
    except Exception as exc:
        print(f"[WARN] WebSocket session terminated: {exc}")
    finally:
        _active_hud_websockets.discard(websocket)
