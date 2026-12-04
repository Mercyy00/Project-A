<div align="center">

# VAJRA *(Project JARVIS)*

### An autonomous desktop AI assistant that listens, sees, remembers and acts.

> **Identity**: **Project JARVIS** is the overarching platform and codebase; **VAJRA** is the flagship desktop assistant product and persona.

Talk to it, type to it, or message it from your phone. VAJRA opens apps, reads your screen,<br>
writes documents, keeps notes and answers in English, Hindi and Marathi.

<br>

[![Python](https://img.shields.io/badge/Python-3.11%20|%203.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-WebSocket%20HUD-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Gemini](https://img.shields.io/badge/LLM-Google%20Gemini-4285F4?logo=google&logoColor=white)](https://ai.google.dev/)
[![Whisper](https://img.shields.io/badge/STT-faster--whisper-2EA44F)](https://github.com/SYSTRAN/faster-whisper)
[![Edge-TTS](https://img.shields.io/badge/TTS-Edge--TTS-8957E5)](https://github.com/rany2/edge-tts)
[![Platform](https://img.shields.io/badge/Windows-10%20|%2011-0078D4?logo=windows&logoColor=white)](#quick-start)

<br>

<img src="docs/screenshots/hud-classic.png" alt="JARVIS Web HUD in Classic mode" width="920">

</div>

<br>

## Contents

[Features](#features) · [Screenshots](#screenshots) · [How it is built](#how-it-is-built) · [Quick start](#quick-start) · [Running JARVIS](#running-jarvis) · [Architecture](ARCHITECTURE.md) · [Versioning](docs/VERSIONING.md) · [Packaging](docs/PACKAGING.md) · [Production Readiness](docs/PRODUCTION_READINESS.md) · [Testing](#testing) · [Project structure](#project-structure) · [Team](#team)

<br>

## Features

**Gemini brain.** Google Gemini Flash-Lite handles chat and tool calls. JARVIS keeps a bounded conversation window and stops immediately on quota errors instead of spending more requests on retries. Replies adapt to the language you speak.

**Voice in three languages.** Speech-to-text runs locally with `faster-whisper` and stops listening after 1.5 seconds of silence. It detects English, Hindi and Marathi, and answers with matching neural voices through Edge-TTS. When you are offline, `pyttsx3` takes over.

**It can see your screen.** Ask "what's on my screen?" or "why is this error showing?" and JARVIS captures the display, compresses it and reads it with Gemini's multimodal model. One switch, `VISION_PAUSED=1`, turns all of that off.

**It operates your PC.** Launch apps by name (UWP protocols, PATH, registry, Start Menu shortcuts), read live CPU, RAM and battery, control windows, clipboard, volume, brightness and lock screen, type, press shortcuts, click and scroll, and run code. File access is confined to a sandbox.

**It remembers.** Notes and conversation history live in SQLite (WAL mode). Ask JARVIS to save something now and search for it next week.

**It writes documents.** The document engine builds PDF, Word and PowerPoint files in three themes (Clean Light, Dark Pro, Colourful), with Devanagari fonts bundled for Hindi and Marathi.

**It reaches your phone.** A Telegram bot lets you talk to JARVIS remotely. It only answers its owner.

**Three modes, one HUD.** Classic, Stealth and Combat change the colour, the pace of the animation and the character of the replies. See them below.

<br>

## Screenshots

The Web HUD is a single page served by FastAPI and wired to the brain over a WebSocket. Everything in it is live: CPU, memory and battery read from your machine, the log reports real connection events, and the console talks to the brain.

<div align="center">

<img src="docs/screenshots/hud-full.png" alt="Full JARVIS HUD with telemetry, reactor, directive console and quick-action chips" width="920">

<sub><b>Full dashboard.</b> Telemetry on the left, the neural reactor and voice link in the centre, network and system log on the right, and the directive console with quick chips underneath.</sub>

<br><br>

<img src="docs/screenshots/hud-stealth.png" alt="JARVIS HUD in Stealth mode, violet" width="450"> <img src="docs/screenshots/hud-combat.png" alt="JARVIS HUD in Combat mode, crimson" width="450">

<sub><b>Stealth</b> (violet, wake word, slow and quiet) and <b>Combat</b> (crimson, high speed, short replies).</sub>

</div>

<br>

## How it is built

```mermaid
flowchart TD
    subgraph IN["Ways to talk to it"]
        HUD["Web HUD<br/>ui/"]
        VOICE["Voice loop<br/>voice/"]
        TG["Telegram<br/>messaging/"]
        CLI["Terminal<br/>main_cli.py"]
    end

    BRAIN["Core brain · core/<br/>Google Gemini<br/>ReAct tool-calling loop"]
    REG["Tool registry · tools/registry.py<br/>auto-loads every module's TOOLS"]

    HUD --> BRAIN
    VOICE --> BRAIN
    TG --> BRAIN
    CLI --> BRAIN
    BRAIN --> REG

    REG --> SYS["System and files<br/>tools/"]
    REG --> VIS["Screen vision<br/>vision/"]
    REG --> MEM["Memory<br/>memory/"]
    REG --> DOC["Documents<br/>creator/"]
    REG --> MSG["Messaging<br/>messaging/"]
```

A message from any front end goes to the core brain. The brain decides whether to answer or call a tool, runs the tool through the registry, reads the result and carries on until it has an answer. Each module exposes its tools by listing them in a `TOOLS` variable, and the registry discovers them on start-up, so adding a capability never means touching the brain.

| Layer | What it uses |
| :-- | :-- |
| Brain | Google Gemini through `google-genai`; Flash-Lite is the default model |
| Server and HUD | FastAPI, WebSocket at `/ws/jarvis`, REST endpoints (`/health`, `/api/notes`, `/api/telemetry`, `/api/tools`, `/api/tts`, `/api/stt`), single-file HTML, CSS and JS front end |
| Voice | `faster-whisper` (base, CPU, int8), Edge-TTS, `pygame` playback, `pyttsx3` fallback |
| Vision | `mss` screen capture, JPEG downscaled to 1280px, Gemini multimodal analysis |
| Automation | `psutil`, `pyautogui`, Windows app discovery, sandboxed file tools (`tools/safety.py`) |
| Memory | SQLite in WAL mode through `aiosqlite` |
| Documents | ReportLab, python-docx, python-pptx |
| Messaging | `pyTelegramBotAPI` with an owner-only filter |

Design contracts live in [`ARCHITECTURE.md`](ARCHITECTURE.md), collaboration guidelines in [`AGENTS.md`](AGENTS.md), and release/versioning policy in [`docs/VERSIONING.md`](docs/VERSIONING.md).

<br>

## Quick start

You need Windows 10 or 11, Python 3.11 or 3.12, and Git.

```powershell
git clone https://github.com/Mercyy00/Project-A.git
cd Project-A

python -m venv venv
.\venv\Scripts\Activate.ps1

pip install -r requirements.txt
copy .env.example .env
```

Open `.env` and add your Gemini API key. Everything else has a sensible default.

```ini
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite

# Optional
TELEGRAM_BOT_TOKEN=your_telegram_bot_token_here
TELEGRAM_OWNER_ID=your_telegram_chat_id_here
VISION_PAUSED=0
```

Never commit `.env`. It is already in `.gitignore`.

<br>

## Running VAJRA

> See [docs/PACKAGING.md](docs/PACKAGING.md) for standalone Electron + Python backend packaging and [docs/PRODUCTION_READINESS.md](docs/PRODUCTION_READINESS.md) for release acceptance criteria.

### 🚀 Primary Launchers

- **`VAJRA.bat`** (Primary One-Click Desktop App): Double-click to launch the frameless Electron desktop HUD for VAJRA (Project JARVIS). Verifies Node.js, Python, Electron dependencies, and automatically ensures your Desktop shortcut is ready. (`JARVIS.bat` delegates directly to `VAJRA.bat` as a compatibility alias.)
- **`JARVIS_SILENT.vbs`** (Silent Mode): Launches the desktop HUD directly in the background with zero command prompt window.
- **`run.bat`** (Developer & CLI Runner): Unified CLI launcher for terminal (`run.bat --cli`), voice-only (`run.bat --voice`), and diagnostics (`run.bat --check`).

---

`main.py` is the unified application entrypoint:

| Interface | Command | Notes |
| :-- | :-- | :-- |
| **Native PyQt6 Sci-Fi Desktop HUD** (Mark-LVI) | python main.py --qt (or python main.py --native) | Vector-drawn Arc Reactor, live mic reactivity, full-duplex voice, F4 mute, gauges, and directive prompt |
| **Desktop Application Window** (recommended) | `python main.py` (or `python main.py --app`) | Launches standalone desktop app window (no URL bar, no tabs) |
| **Web HUD (Browser Tab)** | `python main.py --browser` | Opens in your default browser tab at <http://127.0.0.1:8000> |
| **Spoken Voice Loop** | `python main.py --voice` | Gemini Live audio using the Mark-LVI Charon voice |
| **Terminal Command Center** | `python main.py --cli` | Interactive REPL with slash commands (`/doctor`, `/stats`, `/tools`, `/mode`) |
| **Telegram Remote Bridge** | `python main.py --telegram` | Owner-authorized remote assistant |
| **Full Stack (Concurrent)** | `python main.py --all` | Launches FastAPI Web HUD backend and background services simultaneously |
| **System Diagnostic Doctor** | `python main.py --check` | Pre-flight diagnostics across LLM, 39 tools, memory, audio & sandbox (`--live-ping` for network test) |

## Testing

```powershell
pytest                                        # everything
pytest voice/test_stt.py voice/test_tts.py    # voice only
pytest tests/test_brain.py tests/test_tools.py tests/test_control_tools.py
```

One-click Windows launcher: `run.bat` (supports flags like `run.bat --cli`, `run.bat --voice`, `run.bat --check`). Direct audio verification: `python voice/audio_check.py` and `python voice/benchmark_models.py` (results in [`docs/voice_results.md`](docs/voice_results.md)).

<br>

## Project structure

```text
Project-A/
├── core/        Gemini brain, bounded context, selective tools, async service
├── voice/       Speech-to-text, text-to-speech, language detection, benchmarks
├── vision/      Screen capture and Gemini screen understanding
├── tools/       Tool registry, app launcher, files, GUI control, windows, code runner
├── memory/      SQLite storage for notes and chat history
├── ui/          FastAPI server and the Web HUD (index.html)
├── creator/     PDF, Word and PowerPoint generation with themes
├── messaging/   Telegram bot with owner-only filter
├── docs/        Benchmarks and README screenshots
├── tests/       Test suite
├── main.py · main_cli.py · main_voice.py
└── ARCHITECTURE.md · AGENTS.md · requirements.txt · .env.example
```

<br>

## Team

JARVIS is built by eight engineers working in four pairs. Each pair owns its modules and works on its own feature branch.

| Pair | Engineer | Owns |
| :-- | :-- | :-- |
| A · Core, memory and UI | Jayesh (team lead) | `core/`, `main.py`, `main_cli.py`, `docs/` |
| | Rohit | `memory/`, `ui/` |
| B · Voice | Madhuri | Speech-to-text, language detection |
| | Akanksha | Text-to-speech |
| C · Tools and vision | Abhijit | `tools/` |
| | Aryan | `vision/` |
| D · Documents and messaging | Vidhita | `creator/` |
| | Trupti | `messaging/` |

<br>

<div align="center">
<sub>Built for the Project JARVIS AI Assistant Initiative.</sub>
</div>
