"""VAJRA Protocol (Stark Presentation Mode) Showcase Director.

Generates curated multi-page architectural PDF dossiers explaining VAJRA's
origin, Hindu mythological naming (Indra's celestial thunderbolt), cognitive
architecture, full-duplex voice engine, 79+ autonomous tools, dual memory, and
Obsidian-Gold HUD, and synchronizes live HUD stage transitions with spoken
narrations for classroom and live audience screen-sharing.
"""

from __future__ import annotations

import logging
from pathlib import Path
import threading
import time
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

PROTOCOL_DIR: Path = Path("workspace") / "vajra_protocol"
PROTOCOL_VERSION: str = "2.0.0"


def _get_live_tool_count() -> int:
    """Safely query the live tool registry count for accurate showcase slides."""
    try:
        from tools.registry import TOOL_REGISTRY
        if TOOL_REGISTRY:
            return len(TOOL_REGISTRY)
    except Exception:
        pass
    return 79


def _build_chapter_blueprints(tool_count: int) -> List[Dict[str, Any]]:
    """Construct the 4 structured VAJRA Protocol PDF chapters and spoken scripts."""
    return [
        {
            "id": "origin",
            "index": 0,
            "badge": "CHAPTER 01 // ORIGIN & MYTHOLOGY",
            "title": "01 Origin And Story Of VAJRA",
            "subtitle": "From Passive Chatbots to Indra's Celestial Thunderbolt",
            "pdf_theme": "obsidian_gold",
            "cover_variant": "showcase",
            "metrics": [
                {"label": "Identity", "value": "Indra's Vajra"},
                {"label": "Core Engine", "value": "Gemini + Python 3.11"},
                {"label": "Guarantee", "value": "Zero-Phantom Rule"},
            ],
            "narration": (
                "Welcome to Chapter One: the story behind my name. In Hindu mythology, "
                "the Vajra is Lord Indra's diamond-hard thunderbolt—unbreakable, radiant, "
                "and swift. Most AI assistants live trapped inside a browser tab and only "
                "talk. VAJRA was built to break that barrier: to see your screen, hear you "
                "in real time, craft real documents, message people cleanly, and act directly "
                "inside Windows with zero hallucinated actions."
            ),
            "highlights": [
                "Named after Lord Indra's indomitable diamond thunderbolt in Vedic tradition.",
                "Strict Modular Isolation: Core Brain, Voice, Vision, Creator, Memory, Messaging, and HUD.",
                "Zero-Phantom Rule: VAJRA never claims an OS action succeeded unless verified by a real tool call.",
                "Hardware-first Electron Acrylic HUD synced over FastAPI WebSockets on localhost.",
            ],
            "sections": [
                {
                    "heading": "1. Meaning & Philosophy of VAJRA",
                    "paragraphs": [
                        "In ancient Vedic and Hindu tradition, the Vajra is forged from sage Dadhichi's "
                        "sacred resolve—uniting the hardness of a diamond with the kinetic strike of lightning. "
                        "Project VAJRA translates those twin virtues into software architecture: rock-solid "
                        "type-safe reliability paired with sub-second autonomous execution.",
                        "Unlike conventional web chatbots disconnected from the user's operating system, "
                        "VAJRA operates as an ambient desktop co-pilot inside a frameless Obsidian & Champagne-Gold "
                        "Electron HUD summonable anytime with Ctrl+Shift+Space.",
                    ],
                    "callout": {
                        "title": "Zero-Phantom Honesty Mandate",
                        "body": (
                            "VAJRA is strictly forbidden from pretending it opened an app, edited a file, "
                            "or sent a message. Every desktop claim must come from a real executed tool and "
                            "verified system state."
                        ),
                    },
                },
                {
                    "heading": "2. Full-Stack Modular Architecture",
                    "paragraphs": [
                        "Every capability in Project VAJRA lives inside isolated, contract-bound Python packages "
                        "unified by a central registry and async event bus.",
                    ],
                    "table": {
                        "headers": ["Subsystem", "Directory", "Primary Responsibility"],
                        "rows": [
                            ["Cognitive Core", "core/", "JarvisBrain, MissionRunner, HardwareWatchdog & Protocol Director"],
                            ["Live Audio & Voice", "voice/", "Gemini Live full-duplex streaming, EchoGuard & Neural TTS"],
                            ["OS & Web Tools", "tools/", f"{tool_count} live desktop, browser, UIA & messaging tools"],
                            ["Document Studio", "creator/", "Dynamic multi-theme PDF, DOCX, PPTX & HTML generation"],
                            ["Dual Memory", "memory/", "SQLite structured vault, ChromaDB vector RAG & auto-extractor"],
                            ["Glass HUD & API", "ui/ & desktop/", "FastAPI WebSocket backend + Electron Obsidian-Gold HUD"],
                        ],
                    },
                },
            ],
        },
        {
            "id": "brain_voice",
            "index": 1,
            "badge": "CHAPTER 02 // COGNITIVE BRAIN & LIVE VOICE",
            "title": "02 Cognitive Brain And Live Voice",
            "subtitle": "Smart Tool Routing, Full-Duplex Charon Audio & Human Message Writer",
            "pdf_theme": "dark_pro",
            "cover_variant": "executive",
            "metrics": [
                {"label": "Voice Mode", "value": "Full-Duplex WebSocket"},
                {"label": "TTS Languages", "value": "EN / HI / MR"},
                {"label": "Message Composer", "value": "Tone-Aware Drafts"},
            ],
            "narration": (
                "Chapter Two covers my mind and voice. At the center sits my Cognitive Brain, "
                "which dynamically filters only the relevant tools for each prompt so responses "
                "stay fast and accurate. My full-duplex Live Voice engine lets you speak naturally "
                "and interrupt mid-sentence with acoustic echo protection, supporting English, Hindi, "
                "and Marathi—and even expands two rough keywords into warm, human messages."
            ),
            "highlights": [
                "Smart Intent Grouping selects only relevant tool schemas per turn for lower latency.",
                "Gemini Live Audio (Charon voice) with EchoGuard prevents speaker feedback into mic.",
                "Multilingual support across English, Hindi (MadhurNeural), and Marathi (ManoharNeural).",
                "Human Message Composer turns short notes like 'late 20 min traffic' into natural messages.",
            ],
            "sections": [
                {
                    "heading": "1. Cognitive Brain & Dynamic Tool Selection",
                    "paragraphs": [
                        "Passing dozens of tool schemas to an LLM on every conversational greeting wastes "
                        "tokens and increases latency. core/brain.py solves this with keyword-and-intent group "
                        "routing: simple conversation runs lightweight, while messaging, documents, browser control, "
                        "or desktop state requests attach only the exact schemas needed.",
                        "All tool operations execute behind strict try/except contracts returning structured "
                        "ToolResult payloads so an external failure never crashes the desktop host.",
                    ],
                },
                {
                    "heading": "2. Full-Duplex Voice & Human Message Composition",
                    "paragraphs": [
                        "voice/gemini_live.py streams 16 kHz microphone frames bidirectionally over the Live API "
                        "while EchoGuard tracks active speaker playback tail windows to prevent self-triggering.",
                        "In messaging/composer.py, rough dictation like 'late 20 min traffic sorry' is "
                        "transformed into warm, recipient-matched prose—casual for friends, respectful for "
                        "professors or HR—supporting previewing before saying 'send it' across WhatsApp, "
                        "Telegram, or Gmail drafts.",
                    ],
                    "callout": {
                        "title": "Live Voice HUD Synchronization",
                        "body": (
                            "During speech and tool calls, WebSocket status frames morph the Obsidian-Gold orb "
                            "across Listening, Thinking, Working, and Speaking while displaying exact task labels."
                        ),
                    },
                },
            ],
        },
        {
            "id": "tools_studio",
            "index": 2,
            "badge": "CHAPTER 03 // 79 TOOLS & DOCUMENT STUDIO",
            "title": "03 Autonomous Tools And Document Studio",
            "subtitle": "Real-Time Desktop Awareness, Browser Tab Control & Dynamic PDF Engine",
            "pdf_theme": "midnight_executive",
            "cover_variant": "editorial",
            "metrics": [
                {"label": "Live Tools", "value": f"{tool_count} Registered"},
                {"label": "Doc Scalability", "value": "1 to 200+ Pages"},
                {"label": "Safety Layer", "value": "Token Confirmation"},
            ],
            "narration": (
                f"Now let's inspect Chapter Three: how I act on your computer. Inside my registry "
                f"are {tool_count} live tools. I inspect real-time running windows and browser tabs "
                "instead of guessing from memory—and automatically close the browser if its last tab "
                "closes. For reports, my Document Studio researches live web sources and builds custom "
                "PDFs, Word files, and PowerPoint decks from five pages right up to two hundred pages."
            ),
            "highlights": [
                f"{tool_count} registered tools spanning OS windows, browser tabs, YouTube, files, web search, and email.",
                "DesktopStateMonitor reads live Windows process/HWND state and Chrome/Edge tab telemetry.",
                "Creator Engine adapts visual theme and typography to each prompt with zero template filler.",
                "Safety token gate requires explicit user confirmation before destructive commands or file overwrites.",
            ],
            "sections": [
                {
                    "heading": "1. Real-Time Desktop & Browser Tab Telemetry",
                    "paragraphs": [
                        "A major flaw in early desktop agents was amnesia about what they launched. "
                        "tools/desktop_state.py continuously verifies open processes, foreground windows, "
                        "and active Chrome/Edge tabs. Asking 'Is Antigravity still open?' or 'Close this tab' "
                        "checks real OS state before acting.",
                        "Browser control tracks both open and recently closed tabs and cleanly closes the "
                        "browser window when the final tab is dismissed.",
                    ],
                },
                {
                    "heading": "2. Adaptive Document Studio (PDF, DOCX, PPTX, HTML)",
                    "paragraphs": [
                        "When asked to build a document, creator/ searches real web findings first, synthesizes "
                        "an original outline matching user style cues (academic, obsidian_gold, dark_pro, clean_light), "
                        "runs quality and page-density checks, and renders balanced tables, KPI grids, callouts, "
                        "and multi-page PDFs with clean pagination and KeepTogether layout blocks.",
                    ],
                },
            ],
        },
        {
            "id": "memory_hud",
            "index": 3,
            "badge": "CHAPTER 04 // DUAL MEMORY, SENTINEL & HUD",
            "title": "04 Dual Memory Sentinel And Obsidian HUD",
            "subtitle": "Auto-Learning Memory, Background Watchdog & Classroom Stage",
            "pdf_theme": "obsidian_gold",
            "cover_variant": "showcase",
            "metrics": [
                {"label": "Memory Stack", "value": "SQLite + ChromaDB"},
                {"label": "Background", "value": "MissionRunner Async"},
                {"label": "Interface", "value": "Electron Acrylic"},
            ],
            "narration": (
                "Finally, Chapter Four: memory and interface. Every conversation feeds my automatic "
                "memory extractor, saving personal facts in SQLite and searchable context inside "
                "ChromaDB vectors so I remember you across restarts. Meanwhile, my Hardware Watchdog "
                "monitors CPU, RAM, and battery in the background inside this Obsidian and Gold HUD. "
                "Thank you all for watching—VAJRA is ready for live questions."
            ),
            "highlights": [
                "Automatic fact & note extraction (memory/auto_extractor.py) learns continuously.",
                "Hybrid SQLite + semantic vector store supports queries like 'Where did I write about X?'.",
                "Non-blocking MissionRunner runs deep web research in the background with live alerts.",
                "Electron Acrylic glass HUD with persistent reactive orb, Quick Actions, and VAJRA Protocol.",
            ],
            "sections": [
                {
                    "heading": "1. Dual Memory Vault & Auto-Extraction",
                    "paragraphs": [
                        "VAJRA combines relational SQLite storage for deterministic preferences, reminders, "
                        "and conversation turns with ChromaDB embeddings for semantic retrieval across indexed "
                        "workspace documents and notes.",
                        "After each user turn, memory/auto_extractor.py identifies durable personal facts, "
                        "goals, and preferences without waiting for explicit 'save note' commands.",
                    ],
                },
                {
                    "heading": "2. Proactive Watchdog & Cinematic HUD",
                    "paragraphs": [
                        "The right-hand command panels surface live CPU, RAM, and battery telemetry alongside "
                        "one-click Vision, Clipboard Scanner, Background Missions, and Desktop Organizer tools.",
                        "With VAJRA Protocol active, anyone sharing their screen to a classroom, hackathon panel, "
                        "or demo audience gets synchronized voice narration paired with these architectural PDFs.",
                    ],
                },
            ],
        },
    ]


class VajraProtocolDirector:
    """Manages VAJRA Protocol dossiers, showcase state, and live HUD listeners."""

    _instance: Optional["VajraProtocolDirector"] = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        self._state_lock = threading.Lock()
        self._listeners: List[Callable[[Dict[str, Any]], None]] = []
        self._active: bool = False
        self._current_index: int = 0
        self._audience: str = "everyone"
        self._chapters: List[Dict[str, Any]] = []
        self._generated_at: float = 0.0

    @classmethod
    def get_instance(cls) -> "VajraProtocolDirector":
        """Return the singleton VajraProtocolDirector instance."""
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def register_listener(self, callback: Callable[[Dict[str, Any]], None]) -> None:
        """Register a callback invoked whenever protocol state changes."""
        with self._state_lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def _emit(self, event_type: str) -> None:
        payload = {"type": event_type, "state": self.get_state()}
        with self._state_lock:
            listeners = list(self._listeners)
        for cb in listeners:
            try:
                cb(payload)
            except Exception as exc:
                logger.debug("Protocol listener error: %s", exc)

    def ensure_dossiers(self, rebuild: bool = False) -> List[Dict[str, Any]]:
        """Ensure showcase PDFs exist in workspace/vajra_protocol/ and return metadata."""
        from creator.pdf_maker import make_pdf

        PROTOCOL_DIR.mkdir(parents=True, exist_ok=True)
        tool_count = _get_live_tool_count()
        blueprints = _build_chapter_blueprints(tool_count)

        chapters_out: List[Dict[str, Any]] = []
        for bp in blueprints:
            expected_slug = f"{bp['title'].lower().replace(' ', '_')}_{bp['pdf_theme']}.pdf"
            expected_path = (PROTOCOL_DIR / expected_slug).resolve()

            pdf_path: Optional[Path] = None
            if not rebuild and expected_path.is_file() and expected_path.stat().st_size > 1500:
                pdf_path = expected_path
            else:
                created_str = make_pdf(
                    title=bp["title"],
                    sections=bp["sections"],
                    theme=bp["pdf_theme"],
                    out_dir=str(PROTOCOL_DIR),
                    subtitle=bp["subtitle"],
                    auto_open=False,
                    cover_page=True,
                    header_text=f"VAJRA PROTOCOL v{PROTOCOL_VERSION} // {bp['badge']}",
                    footer_text="Project VAJRA · Indra's Celestial Thunderbolt",
                    author="Project VAJRA Architecture Team",
                    doc_type="architecture_dossier",
                    cover_variant=bp["cover_variant"],
                    branding=False,
                )
                pdf_path = Path(created_str).resolve()

            chapters_out.append({
                "id": bp["id"],
                "index": bp["index"],
                "badge": bp["badge"],
                "title": bp["title"],
                "subtitle": bp["subtitle"],
                "theme": bp["pdf_theme"],
                "metrics": bp["metrics"],
                "highlights": bp["highlights"],
                "narration": bp["narration"],
                "pdf_path": str(pdf_path),
                "pdf_filename": pdf_path.name,
                "pdf_url": f"/api/protocol/pdf/{pdf_path.name}",
            })

        with self._state_lock:
            self._chapters = chapters_out
            self._generated_at = time.time()
        return chapters_out

    def build_greeting_script(self, audience: str = "everyone", presenter_name: Optional[str] = None) -> str:
        """Build the live spoken opening greeting for the class or audience."""
        clean_audience = (audience or "everyone").strip()
        host_phrase = f"alongside {presenter_name}, " if presenter_name and presenter_name.lower() not in ("user", "sir") else ""
        return (
            f"Good day, {clean_audience}. I am VAJRA—named after Lord Indra's celestial diamond thunderbolt "
            f"in Hindu mythology. Standing {host_phrase}I've activated Stark Presentation Protocol. "
            "Let me walk you through the architectural dossiers behind how I think, listen, remember, and act."
        )

    def activate(
        self,
        audience: str = "class",
        presenter_name: Optional[str] = None,
        chapter_index: int = 0,
        rebuild: bool = False,
    ) -> Dict[str, Any]:
        """Build/load showcase PDFs, activate presentation mode, and notify HUD."""
        chapters = self.ensure_dossiers(rebuild=rebuild)
        idx = max(0, min(chapter_index, max(0, len(chapters) - 1)))
        with self._state_lock:
            self._active = True
            self._audience = audience or "class"
            self._current_index = idx
            self._greeting_script = self.build_greeting_script(audience=self._audience, presenter_name=presenter_name)
        self._emit("protocol_activate")
        return self.get_state()

    def set_chapter(self, chapter_index: int) -> Dict[str, Any]:
        """Jump to a specific protocol chapter index and broadcast update."""
        if not self._chapters:
            self.ensure_dossiers(rebuild=False)
        with self._state_lock:
            idx = max(0, min(int(chapter_index), max(0, len(self._chapters) - 1)))
            self._active = True
            self._current_index = idx
        self._emit("protocol_update")
        return self.get_state()

    def next_chapter(self) -> Dict[str, Any]:
        """Advance to the next protocol chapter (wrapping cleanly if needed)."""
        if not self._chapters:
            self.ensure_dossiers(rebuild=False)
        with self._state_lock:
            total = max(1, len(self._chapters))
            self._active = True
            self._current_index = (self._current_index + 1) % total
        self._emit("protocol_update")
        return self.get_state()

    def prev_chapter(self) -> Dict[str, Any]:
        """Move to the previous protocol chapter."""
        if not self._chapters:
            self.ensure_dossiers(rebuild=False)
        with self._state_lock:
            total = max(1, len(self._chapters))
            self._active = True
            self._current_index = (self._current_index - 1) % total
        self._emit("protocol_update")
        return self.get_state()

    def exit(self) -> Dict[str, Any]:
        """Deactivate VAJRA Protocol stage and return HUD to standard mode."""
        with self._state_lock:
            self._active = False
        self._emit("protocol_exit")
        return self.get_state()

    def get_state(self) -> Dict[str, Any]:
        """Return a serializable snapshot of the current VAJRA Protocol state."""
        with self._state_lock:
            chapters_copy = [dict(c) for c in self._chapters]
            greeting = getattr(self, "_greeting_script", self.build_greeting_script(audience=self._audience))
            return {
                "active": self._active,
                "version": PROTOCOL_VERSION,
                "audience": self._audience,
                "current_index": self._current_index,
                "total_chapters": len(chapters_copy),
                "greeting_script": greeting,
                "chapters": chapters_copy,
                "generated_at": self._generated_at,
            }


def activate_vajra_protocol(
    audience: str = "class",
    presenter_name: Optional[str] = None,
    chapter_index: int = 0,
    rebuild: bool = False,
) -> Dict[str, Any]:
    """Convenience helper to activate VAJRA Presentation Protocol."""
    return VajraProtocolDirector.get_instance().activate(
        audience=audience,
        presenter_name=presenter_name,
        chapter_index=chapter_index,
        rebuild=rebuild,
    )
