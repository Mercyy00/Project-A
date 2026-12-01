"""Automatic Persistent Memory Extractor for Project JARVIS.

Inspects user/assistant turns across WebSocket chat and Gemini Live voice,
extracts save-worthy personal facts, user preferences, project details,
schedules, and explicit 'remember' notes automatically into MemoryPreferences
and SQLite/ChromaDB MemoryManager without crashing or blocking the response path.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Trivial commands or greetings that should NOT spawn persistent notes/facts
_TRIVIAL_PREFIXES: Tuple[str, ...] = (
    "hi", "hello", "hey", "ok", "okay", "thanks", "thank you", "yes", "no",
    "open ", "close ", "switch tab", "next tab", "prev tab", "scroll ",
    "what time", "what is the time", "what is the date", "system info",
    "volume ", "brightness ", "lock ", "zoom ",
)


def extract_facts_and_notes_rule_based(user_text: str) -> Dict[str, Any]:
    """Deterministically extract high-confidence personal facts and notes from user_text."""
    text = re.sub(r"\s+", " ", str(user_text or "")).strip()
    if not text or len(text) < 4:
        return {"facts": {}, "notes": [], "user_name": None}

    low = text.lower()
    if any(low == p.strip() or low.startswith(p) for p in _TRIVIAL_PREFIXES):
        # Still allow explicit 'remember that ...' even if short
        if "remember" not in low and "don't forget" not in low and "note that" not in low:
            return {"facts": {}, "notes": [], "user_name": None}

    facts: Dict[str, str] = {}
    notes: List[Tuple[str, str]] = []
    detected_name: Optional[str] = None

    # 1. Identity & preferred name
    m_name = re.search(
        r"\b(?:my name is|call me|address me as)\s+([A-Z][a-zA-Z]{1,24}(?:\s+[A-Z][a-zA-Z]{1,24})?)",
        text,
        re.IGNORECASE,
    )
    if m_name:
        candidate = m_name.group(1).strip(" .,!?")
        if candidate.lower() not in ("jarvis", "sir", "boss", "here", "ready"):
            detected_name = candidate.title()
            facts["user_name"] = detected_name

    # 2. Structural key-value patterns for durable user profile / preferences / workspace context
    fact_patterns: Tuple[Tuple[str, str], ...] = (
        ("college_or_university", r"\b(?:my college is|i study at|my university is|i go to)\s+([^.,;!?]{3,80})"),
        ("workplace_or_company", r"\b(?:i work at|my company is|i work for)\s+([^.,;!?]{2,80})"),
        ("role_or_branch", r"\b(?:i am a|i'm a|my branch is|my major is|my role is)\s+([^.,;!?]{3,70})"),
        ("location", r"\b(?:i live in|my city is|i am from|i'm from)\s+([^.,;!?]{2,60})"),
        ("mentor_or_guide", r"\b(?:my mentor is|my guide is|my professor is|my teacher is)\s+((?:(?:Prof|Dr|Mr|Mrs|Ms)\.\s+)?[^.,;!?]{2,65})"),
        ("project_name", r"\b(?:my project is|our project is|working on a project called)\s+([^.,;!?]{3,90})"),
        ("preferred_language", r"\b(?:prefer|use)\s+(python|typescript|javascript|java|c\+\+|hindi|marathi|english)\b"),
        ("preferred_style", r"\b(?:my favorite (?:color|theme|style) is|i prefer)\s+([^.,;!?]{3,60})"),
        ("goal_or_focus", r"\b(?:my goal is|i am preparing for|i'm preparing for)\s+([^.,;!?]{4,90})"),
    )
    for key, pat in fact_patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            raw_val = re.split(r"\s+\band\s+(?:my|i)\b", m.group(1), maxsplit=1, flags=re.IGNORECASE)[0]
            val = raw_val.strip(" .,!?\"'")
            if val and len(val) >= 2:
                facts[key] = val

    # 3. Schedules / deadlines / exams / presentations / explicit 'remember' notes
    m_rem = re.search(
        r"\b(?:remember(?:\s+that)?|don't forget(?:\s+that)?|keep in mind(?:\s+that)?|save in memory(?:\s+that)?|note(?:\s+that)?)\s+(.{6,280})",
        text,
        re.IGNORECASE,
    )
    if m_rem:
        body = m_rem.group(1).strip(" .,")
        if body:
            words = body.split()
            title = " ".join(words[:5]).title()[:60]
            notes.append((title, body))
            facts[f"remembered_{re.sub(r'[^a-z0-9]+', '_', title.lower())[:30].strip('_')}"] = body

    # Event / exam / deadline / meeting auto-capture
    m_event = re.search(
        r"\b(my\s+(?:exam|presentation|viva|interview|deadline|meeting|demo|project\s+review)\s+(?:is|are)\s+(?:on|at|tomorrow|today|next)\s+[^.!?]{3,90})",
        text,
        re.IGNORECASE,
    )
    if m_event:
        ev = m_event.group(1).strip(" .,")
        notes.append(("Upcoming Schedule / Deadline", ev))
        facts["latest_schedule"] = ev

    return {"facts": facts, "notes": notes, "user_name": detected_name}


def _extract_with_gemini_sync(user_text: str, assistant_text: str = "") -> Dict[str, Any]:
    """Optional fast LLM extraction for subtle save-worthy personal or project memory."""
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key or api_key == "your_gemini_api_key_here":
        return {"facts": {}, "notes": []}

    model_name = os.getenv("MEMORY_MODEL") or os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"
    prompt = (
        "Analyze the user message and decide if it contains durable, personal, project, preference, or schedule information "
        "worth saving in long-term memory. Ignore temporary commands ('open browser', 'what time is it', 'close tab', generic questions).\n"
        "Return ONLY valid JSON: "
        '{"facts": {"snake_case_key": "concise fact"}, "note": {"title": "Short Title", "content": "Concise detail"} or null}.\n'
        f"User said: {user_text[:700]}\n"
        f"Assistant replied: {assistant_text[:300]}"
    )
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        resp = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        raw = (getattr(resp, "text", None) or "").strip()
        if not raw:
            return {"facts": {}, "notes": []}
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return {"facts": {}, "notes": []}
        out_facts: Dict[str, str] = {}
        for k, v in (parsed.get("facts") or {}).items():
            if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip():
                out_facts[k.strip()[:48]] = v.strip()[:220]
        out_notes: List[Tuple[str, str]] = []
        note_obj = parsed.get("note")
        if isinstance(note_obj, dict) and note_obj.get("title") and note_obj.get("content"):
            out_notes.append((str(note_obj["title"]).strip()[:80], str(note_obj["content"]).strip()[:400]))
        return {"facts": out_facts, "notes": out_notes}
    except Exception as exc:
        logger.debug("Optional LLM memory extraction skipped: %s", exc)
        return {"facts": {}, "notes": []}


async def auto_update_memory(
    user_text: str,
    assistant_text: str = "",
    memory_manager: Any = None,
    use_llm: bool = False,
) -> Dict[str, Any]:
    """Extract durable facts & notes from a turn and persist them cleanly without duplicates.

    Returns:
        Dict describing saved fact keys and note titles.
    """
    saved_facts: List[str] = []
    saved_notes: List[str] = []
    clean_user = (user_text or "").strip()
    if not clean_user:
        return {"saved_facts": saved_facts, "saved_notes": saved_notes}

    try:
        from memory.manager import preference_manager
        from memory.storage import MemoryManager

        mgr = memory_manager or MemoryManager()

        extracted = extract_facts_and_notes_rule_based(clean_user)
        facts: Dict[str, str] = dict(extracted.get("facts") or {})
        notes: List[Tuple[str, str]] = list(extracted.get("notes") or [])

        # Optional LLM extraction only for substantive statements (>= 30 chars, non-question commands)
        if (
            use_llm
            and len(clean_user) >= 30
            and not clean_user.lower().startswith(("what ", "who ", "how ", "why ", "open ", "close ", "create "))
        ):
            llm_res = await asyncio.to_thread(_extract_with_gemini_sync, clean_user, assistant_text)
            for k, v in (llm_res.get("facts") or {}).items():
                facts.setdefault(k, v)
            for title, body in (llm_res.get("notes") or []):
                if not any(existing_b.lower() == body.lower() for _, existing_b in notes):
                    notes.append((title, body))

        if extracted.get("user_name"):
            preference_manager.set_preference("user_name", extracted["user_name"])

        existing_facts = preference_manager.get_all_facts()
        for k, v in facts.items():
            norm_k = re.sub(r"[^\w\s-]", "", k.lower().strip().replace(" ", "_"))
            if norm_k and existing_facts.get(norm_k) != v:
                preference_manager.add_fact(norm_k, v)
                saved_facts.append(f"{norm_k}: {v}")

        if notes:
            existing_notes = await mgr.list_notes(limit=40)
            existing_bodies = {str(n.get("content", "")).strip().lower() for n in existing_notes}
            for title, content in notes:
                if content.strip().lower() not in existing_bodies:
                    await mgr.add_note(title=title, content=content)
                    existing_bodies.add(content.strip().lower())
                    saved_notes.append(title)

    except Exception as exc:
        logger.debug("Automatic memory update failed safely: %s", exc)

    return {
        "saved_facts": saved_facts,
        "saved_notes": saved_notes,
        "updated": bool(saved_facts or saved_notes),
    }
