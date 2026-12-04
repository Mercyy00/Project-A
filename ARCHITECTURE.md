# Project JARVIS (VAJRA) — System Architecture & Interface Contract

This document is the architectural reference for **Project JARVIS** and its desktop assistant product **VAJRA**. It documents both the **current implemented architecture** and the **intended future architecture** separately.

---

## 1. Current Implemented Architecture

### 1.1 High-Level Runtime Topology

```text
+-----------------------------------------------------------------------------+
|                              Presentation Layer                             |
|  - Web HUD: ui/index.html (Single-page HTML/CSS/JS served by FastAPI)       |
|  - Desktop Shell: desktop/ (Electron wrapper around Web HUD)                |
|  - Native HUD (Optional): ui/pyqt_hud.py (PyQt6 desktop overlay)            |
|  - Other Frontends: voice/ (STT/TTS/Live), messaging/ (Telegram), main_cli  |
+--------------------------------------+--------------------------------------+
                                       |
                        HTTP REST & WebSocket (/ws/jarvis)
                                       |
+--------------------------------------v--------------------------------------+
|                         FastAPI Backend (ui/)                               |
|  - ui/server.py (App assembly, lifespan, static mounts, WebSocket gateway)  |
|  - ui/routers/  (health, notes, memory, tools, voice, chat, config, system) |
|  - ui/services/ (response_formatter, intent_router, app_launcher, system)   |
+--------------------------------------+--------------------------------------+
                                       |
+--------------------------------------v--------------------------------------+
|                      Core Brain & Layered Services (core/)                  |
|  - Application Layer: core/orchestrator.py (ReAct loop & turn lifecycle)    |
|  - Domain Services:   core/context_manager.py, core/confirmation_manager.py |
|                       core/tool_executor.py                                 |
|  - Infrastructure:    core/llm_client.py (Gemini SDK adapter),              |
|                       core/interfaces.py (Abstract ports/contracts)         |
|  - Facade:            core/brain.py (JarvisBrain backward-compatible API)   |
+-------------------+-----------------------------------+---------------------+
                    |                                   |
                    v                                   v
+-----------------------------------+   +-------------------------------------+
|   Tool Registry & Plugins (tools/)|   |     Memory & Audio Infrastructure   |
|  - tools/registry.py              |   |  - memory/ (SQLite WAL + semantic)  |
|    (Validated plugin discovery +  |   |  - core/audio_devices.py            |
|     explicit core tool registry)  |   |    (Authoritative audio device      |
|  - tools/, vision/, creator/,     |   |     discovery; voice/ re-exports)   |
|    messaging/, memory/            |   |                                     |
+-----------------------------------+   +-------------------------------------+
```

### 1.2 Clean Layer Separation (`core/interfaces.py`)

To avoid coupling domain/application logic to concrete infrastructure (such as specific LLM SDKs or tool names):

1. **Application Layer (`core/orchestrator.py`)**: Coordinates conversation turns, streaming, and tool-calling loops using abstract ports (`LLMClientPort`, `ToolExecutorPort`, `ContextManagerPort`, `ConfirmationPolicyPort`).
2. **Domain Services**:
   - `core/context_manager.py`: Bounded conversation history, compaction, and memory hydration.
   - `core/confirmation_manager.py`: Policy-driven confirmation token generation/validation using tool metadata/policies rather than hardcoded brain conditionals.
   - `core/tool_executor.py`: Selective tool binding, argument validation, and structured `ToolResult` dispatch.
3. **Infrastructure Adapters**:
   - `core/llm_client.py`: Concrete Google Gemini (`google-genai`) client adapter implementing `LLMClientPort`.
   - `core/audio_devices.py`: Authoritative OS audio device probing/caching (re-exported by `voice/audio_devices.py`).
4. **Compatibility Facade (`core/brain.py`)**: Exposes `JarvisBrain` and `get_brain()` so existing entrypoints (`main.py`, `ui/`, `tests/`) continue to work seamlessly.

---

## 2. Module Maintainers & Collaborative Workflow

See [`AGENTS.md`](AGENTS.md) for the maintainer table and PR review workflow.

| Folder | Maintainer | Scope & Responsibility |
| :--- | :--- | :--- |
| `core/` | **Jay** | Orchestrator, domain services, LLM adapter, interfaces, `JarvisBrain` facade |
| `voice/` | **Aryan** | Microphone capture, wake-word, STT, TTS, Gemini Live audio |
| `tools/` | **Abhijit** | `BaseTool` contract, plugin discovery (`tools/registry.py`), automation & safety guards |
| `memory/` | **Rohit** | SQLite persistence (notes, tasks, history) & semantic memory |
| `ui/` & `desktop/` | **Rohit** | FastAPI routers/services, `ui/index.html` Web HUD, PyQt6 HUD, Electron shell |
| `tests/` & `.github/` | **All** | Automated test suite and CI workflows |

---

## 3. The Tool Interface Contract (`tools/base.py`)

All tools MUST inherit from `BaseTool` (or expose a valid `BaseTool` instance in a module's `TOOLS` list) and return `ToolResult`:

```python
class ToolResult(BaseModel):
    success: bool
    data: Any = None
    message: str

    def to_llm_string(self) -> str:
        status = "SUCCESS" if self.success else "FAILED"
        data_str = f"\nData: {self.data}" if self.data is not None else ""
        return f"[{status}] {self.message}{data_str}"
```

### Tool Discovery (`tools/registry.py`)
`tools/registry.py` combines:
1. **Validated Plugin Discovery**: Automatically scans configured packages (`tools/`, `vision/`, `creator/`, `messaging/`, `memory/`) for modules exposing `TOOLS` (or `CAMERA_TOOLS`), validating each entry against `BaseTool` (non-empty `name`, `description`, callable `run`, valid `get_schema()`).
2. **Explicit Core Registration**: Core system, window, file, and control tools are registered deterministically with alias resolution and thread-safe execution hooks.

---

## 4. Communication Contracts

- **Voice -> Brain**: `brain.process_input(text: str) -> str` or `brain.chat_stream(user_input: str)`
- **Brain -> Tools**: `tools.registry.get_registered_tools()` and `tools.registry.execute(name, args) -> ToolResult`
- **Brain -> Memory**: `memory.get_relevant_context(query, limit=5)` and `memory.save_interaction(role, content)`
- **Backend -> Web HUD**: WebSocket at `ws://127.0.0.1:8000/ws/jarvis` plus REST routers under `/api/*` and `/health`.

---

## 5. Intended Future Architecture (Target State)

The following evolutions are planned for future milestones (see [`docs/VERSIONING.md`](docs/VERSIONING.md)) and are **not** yet implemented:

1. **Modular React / Next.js HUD**: Migrate `ui/index.html` into a componentized TypeScript React/Next.js frontend with typed WebSocket/REST client generation, while keeping FastAPI as the backend API.
2. **Out-of-Process Plugin Sandboxing**: Run third-party or untrusted `TOOLS` plugins in isolated worker processes with capability permissions.
3. **Distributed Event Bus**: Replace in-process listener callbacks (missions, watchdog, protocol events) with an async pub/sub event bus for multi-client state synchronization.
