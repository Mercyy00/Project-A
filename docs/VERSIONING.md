# Release & Versioning Strategy

## Single Version Policy

**Project JARVIS** (and its desktop product **VAJRA**) uses **Semantic Versioning (`MAJOR.MINOR.PATCH`)** synchronized across all runtime and packaging surfaces:

- **Canonical Source**: [`VERSION`](../VERSION) at the repository root (`1.0.0`).
- **Backend (FastAPI)**: [`ui/server.py`](../ui/server.py) reads `VERSION` dynamically for `FastAPI(..., version=...)`.
- **Desktop Shell (Electron)**: [`desktop/package.json`](../desktop/package.json) `"version"` must match `VERSION` on every release.

### Version Bump Rules
- **MAJOR (`X.0.0`)**: Breaking changes to `BaseTool` contracts, REST/WebSocket schemas, or core configuration.
- **MINOR (`1.X.0`)**: New user-facing capabilities, tools, UI modes, or backward-compatible API additions.
- **PATCH (`1.0.X`)**: Bug fixes, security patches, dependency updates, and documentation/CI improvements.

## Release Milestones

| Milestone | Target Version | Scope & Exit Criteria |
| :--- | :--- | :--- |
| **M1 — Foundation & Core Loop** | `0.1.0` | Gemini brain ReAct loop, SQLite memory, basic system tools, CLI REPL. |
| **M2 — Voice, Vision & Web HUD** | `0.2.0` | FastAPI WebSocket HUD (`ui/index.html`), faster-whisper STT, Edge-TTS, screen vision, Telegram bot. |
| **M3 — Unified VAJRA Desktop (Current)** | `1.0.0` | Electron desktop shell (`desktop/`), modularized `core/` & `ui/` layers, validated plugin discovery (`tools/registry.py`), unified `VERSION`, automated CI pipeline. |
| **M4 — Next-Gen HUD & Sandboxed Plugins** | `1.1.0+` | Incremental React/Next.js HUD migration, isolated plugin sandboxing, signed Windows/macOS installers. |

## Release Checklist
1. Update `VERSION` and `desktop/package.json` to the target `MAJOR.MINOR.PATCH`.
2. Ensure all CI checks pass (Python compilation, Ruff lint, Mypy type check, Pytest, Bandit security scan, Electron packaging check).
3. Tag the release commit as `v<MAJOR.MINOR.PATCH>` (e.g., `v1.0.0`).
