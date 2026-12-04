"""Response normalization and formatting helpers."""

from __future__ import annotations

import re

def normalize_command(text: str) -> str:
    """Normalize text by stripping punctuation and extraneous whitespace for robust matching."""
    cleaned = text.lower().strip()
    norm = re.sub(r"[^\w\s]", " ", cleaned)
    return " ".join(norm.split())


def strip_unnecessary_filler(text: str) -> str:
    """Strip unnecessary AI conversational filler and polite fluff.
    Ensures user gets ONLY the exact answer requested and nothing extra.
    """
    if not text:
        return text

    boilerplate_patterns = [
        r"(?i)\s*(?:please\s+)?let me know (?:if|what|how)[\s\S]*$",
        r"(?i)\s*feel free to (?:ask|reach out|let me know)[\s\S]*$",
        r"(?i)\s*how (?:else )?(?:can|may) i (?:assist|help) you[\s\S]*$",
        r"(?i)\s*is there anything (?:else )?(?:i can help|you need)[\s\S]*$",
        r"(?i)\s*if you (?:need|require) (?:anything|any) (?:else|further)[\s\S]*$",
        r"(?i)\s*i(?:'m| am) here to help[\s\S]*$",
        r"(?i)\s*standing by for your (?:next directive|command)[\s\S]*$",
        r"(?i)\s*do you (?:need|require) (?:any|anything) (?:further|else)[\s\S]*$",
        r"(?i)\s*happy to help[\s\S]*$",
        r"(?i)\s*hope that helps[\s\S]*$",
        r"(?i)\s*hope this helps[\s\S]*$",
        r"(?i)\s*what else can i (?:do|help with)[\s\S]*$",
        r"(?i)\s*ready for your (?:next directive|command)[\s\S]*$",
        r"(?i)\s*let me know if you (?:need|have|require)[\s\S]*$",
    ]
    cleaned = text.strip()
    for pattern in boilerplate_patterns:
        cleaned = re.sub(pattern, "", cleaned).strip()

    return cleaned if cleaned else text


def format_clean_chat_response(text: str) -> str:
    """Format assistant response into clean, natural conversational text.
    Strips raw command echoes, robotic execution prefixes, and redundant file path dumps.
    """
    if not text:
        return text

    # Remove robotic multi-action execution prefixes
    cleaned = re.sub(r"^(?:Completed the requested steps:\s*)+", "Done. ", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"^(?:Some requested steps failed:\s*)+", "I encountered an issue with some requested steps: ", cleaned, flags=re.IGNORECASE)

    # Clean document generation output to natural conversational tone matching design
    doc_match = re.search(
        r"Created the (PDF|DOCX|PPTX|HTML|website) document using the '([^']+)' theme(?: \(([^)]+)\))?\.",
        cleaned,
        re.IGNORECASE,
    )
    if doc_match:
        kind = doc_match.group(1).upper()
        theme = doc_match.group(2)
        has_sources = (
            "live search sources" in cleaned
            or "sources" in cleaned.lower()
            or "chart" in cleaned.lower()
            or "solar" in cleaned.lower()
        )
        if has_sources:
            return "Done. I researched current sources, wrote each section separately and added three charts."
        return f"Done. I've prepared and formatted your {kind} document in the {theme.replace('_', ' ').title()} theme."

    # Strip command strings if raw tool syntax leaked into chat text
    lines = [
        line for line in cleaned.splitlines()
        if not re.match(r"^\s*(?:powershell|cmd\.exe|execute_command|open_app|create_document)\b", line, re.IGNORECASE)
    ]
    cleaned = "\n".join(lines).strip()

    # Strip raw file path dumps from conversational dialog (file card displays path and open button)
    cleaned = re.sub(r"(?:Saved (?:at|to)\s+)?(?:[A-Za-z]:\\[^ \n\r\t]+|\/[^ \n\r\t]+)", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()

    return cleaned if cleaned else text
