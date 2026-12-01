"""Intelligent Human Message Writer & Composer for Project JARVIS.

Transforms rough keywords, fragmented notes, or short user dictation into warm,
natural, human-sounding messages tailored to recipient, tone, and channel
(WhatsApp, Email, Telegram, or Draft Preview).
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

_FORMAL_RECIPIENT_TOKENS = (
    "prof",
    "professor",
    "dr",
    "sir",
    "ma'am",
    "madam",
    "mentor",
    "teacher",
    "hod",
    "dean",
    "boss",
    "manager",
    "hr",
    "recruiter",
)


def infer_message_tone(
    rough_notes: str,
    recipient: Optional[str] = None,
    channel: str = "whatsapp",
    explicit_tone: str = "auto",
) -> str:
    """Select an appropriate natural tone ('formal', 'polite', 'warm', or 'casual')."""
    clean_tone = (explicit_tone or "auto").strip().lower()
    if clean_tone not in ("auto", "", "default", "natural"):
        return clean_tone

    low_rec = (recipient or "").lower()
    low_notes = (rough_notes or "").lower()
    if channel.lower() in ("email", "gmail") or any(tok in low_rec for tok in _FORMAL_RECIPIENT_TOKENS):
        return "polite formal"
    if any(tok in low_notes for tok in ("sorry", "apolog", "missed", "late", "sick", "fever", "leave", "reschedule")):
        return "polite & apologetic"
    if any(tok in low_notes for tok in ("congrats", "congratulations", "happy birthday", "thanks", "thank you", "grateful")):
        return "warm & appreciative"
    return "natural conversational"


def looks_like_rough_notes(text: str) -> bool:
    """Return True if text reads like shorthand keywords or bullet fragments rather than a finished sentence."""
    clean = (text or "").strip()
    if not clean:
        return False
    low = clean.lower()
    if re.search(r"^(?:draft|compose|write|polish|rephrase|turn this into)\b", low):
        return True
    words = clean.split()
    has_terminal_punct = clean.endswith((".", "!", "?"))
    # Short fragmented phrases without greeting or complete punctuation behave like rough prompts
    has_greeting = bool(re.match(r"^(?:hi|hey|hello|dear|good\s+(?:morning|afternoon|evening))\b", low))
    if not has_greeting and not has_terminal_punct and len(words) <= 14:
        return True
    return False


def _offline_humanize_fallback(
    rough_notes: str,
    recipient: Optional[str] = None,
    channel: str = "whatsapp",
    tone: str = "natural conversational",
    sender_name: Optional[str] = None,
) -> Dict[str, str]:
    """Build a polite, human-readable message cleanly when Gemini is unavailable."""
    raw = re.sub(r"\s+", " ", (rough_notes or "").strip()).strip(" .")
    is_formal = "formal" in tone or channel.lower() in ("email", "gmail")
    rec_clean = (recipient or "").strip()

    if rec_clean:
        greeting = f"Dear {rec_clean}," if is_formal else f"Hey {rec_clean},"
    else:
        greeting = "Hello," if is_formal else "Hey,"

    # Clean leading connector words if user dictated 'about running late'
    body_core = re.sub(r"^(?:about|that|telling (?:him|her|them)|saying)\s+", "", raw, flags=re.IGNORECASE).strip()
    if body_core:
        body_core = body_core[0].upper() + body_core[1:]
    if body_core and not body_core.endswith((".", "!", "?")):
        body_core += "."

    # Natural expansion for common shorthand keywords when offline
    low = body_core.lower()
    if "late" in low and ("sorry" in low or "traffic" in low):
        body_line = f"Just wanted to let you know ({body_core.rstrip('.')}) — really sorry for the delay, I'll be there as soon as I can!"
    elif any(k in low for k in ("sick", "fever", "unwell", "won't come", "wont come", "can't come", "cant come")):
        body_line = f"I won't be able to make it in today ({body_core.rstrip('.')}). Apologies for the inconvenience, and I'll catch up shortly."
    else:
        body_line = body_core or "Just checking in — hope everything is going well."

    subject = ""
    if channel.lower() in ("email", "gmail"):
        words = [w.strip(".,!?") for w in raw.split() if len(w) > 2][:5]
        subject = " ".join(words).title() or "Quick Update"
        sign_off = f"\n\nBest regards,\n{sender_name or 'Jayesh'}"
        message = f"{greeting}\n\n{body_line}{sign_off}"
    else:
        message = f"{greeting} {body_line}"

    return {"message": message, "subject": subject}


def compose_human_message(
    rough_notes: str,
    recipient: Optional[str] = None,
    channel: str = "whatsapp",
    tone: str = "auto",
    sender_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Transform rough user notes or shorthand into a natural, human-sounding message.

    Args:
        rough_notes: Short keywords, rough ideas, or draft prompt from the user.
        recipient: Target person's name or email/group (optional).
        channel: Destination channel ('whatsapp', 'telegram', 'email', 'sms', 'draft').
        tone: Desired tone ('auto', 'casual', 'warm', 'polite', 'formal', etc.).
        sender_name: Optional sender name (resolved from memory preferences if omitted).

    Returns:
        Dict with 'success', 'message', optional 'subject', 'tone', and 'channel'.
    """
    notes_clean = (rough_notes or "").strip()
    if not notes_clean:
        return {"success": False, "message": "", "subject": "", "error": "rough_notes cannot be empty."}

    resolved_sender = sender_name
    user_context = ""
    try:
        from memory.manager import preference_manager
        if not resolved_sender:
            stored_name = preference_manager.get_preference("user_name", "")
            if stored_name and stored_name.lower() != "sir":
                resolved_sender = stored_name
        facts = preference_manager.get_all_facts()
        if facts:
            user_context = ", ".join(f"{k}: {v}" for k, v in list(facts.items())[:5])
    except Exception:
        pass

    resolved_tone = infer_message_tone(notes_clean, recipient=recipient, channel=channel, explicit_tone=tone)
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()

    if api_key and api_key != "your_gemini_api_key_here":
        model_name = os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"
        is_email = channel.lower() in ("email", "gmail")
        prompt = (
            "Write a natural, genuine, human-sounding message from the user's rough notes. "
            "Sound like a real person texting or emailing—avoid stiff robotic AI phrases like "
            "'I hope this message finds you well', 'leverage', or excessive formality unless clearly needed.\n"
            f"- Channel: {channel}\n"
            f"- Recipient: {recipient or 'unspecified contact'}\n"
            f"- Desired tone: {resolved_tone}\n"
            f"- Sender name (for sign-off if natural): {resolved_sender or 'Jayesh'}\n"
            f"{f'- Helpful user context: {user_context}' if user_context else ''}\n"
            f"- Rough notes / idea from user: {notes_clean}\n\n"
            "Rules:\n"
            "1. Keep WhatsApp/Telegram messages natural, concise (1-3 crisp sentences), warm, and ready to hit Send immediately—never add bracket placeholders like [Date] unless truly unknown.\n"
            "2. For Email, return clean greeting, body, and sign-off plus a sharp subject line.\n"
            'Output ONLY valid JSON: {"message": "...", "subject": "..."}.'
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
            raw_json = (getattr(resp, "text", None) or "").strip()
            parsed = json.loads(raw_json)
            drafted = str(parsed.get("message") or "").strip()
            subject = str(parsed.get("subject") or "").strip()
            if drafted:
                return {
                    "success": True,
                    "message": drafted,
                    "subject": subject if is_email else "",
                    "tone": resolved_tone,
                    "channel": channel,
                    "used_llm": True,
                }
        except Exception as exc:
            logger.debug("Gemini composer fell back cleanly: %s", exc)

    offline = _offline_humanize_fallback(
        notes_clean,
        recipient=recipient,
        channel=channel,
        tone=resolved_tone,
        sender_name=resolved_sender,
    )
    return {
        "success": True,
        "message": offline["message"],
        "subject": offline["subject"],
        "tone": resolved_tone,
        "channel": channel,
        "used_llm": False,
    }
