# Team Collaboration & Engineering Rules

These rules apply to all developers and AI assistants working in **Project JARVIS** (product: **VAJRA**).

## 1. Module Maintainers & Collaborative Workflow

Rather than hard folder-editing locks that block cross-module features, the team uses **designated module maintainers**, **shared interface contracts**, and **pull request code reviews**:

| Module | Primary Maintainer | Scope & Responsibility |
| :--- | :--- | :--- |
| `core/` | **Jay** | Application orchestrator, domain services, LLM client, tool executor, context & confirmation managers |
| `voice/` | **Aryan** | Wake word, STT, TTS, Gemini Live audio streaming |
| `tools/` | **Abhijit** | `BaseTool` contract, plugin discovery (`tools/registry.py`), OS/browser/file automation & safety guards |
| `memory/` | **Rohit** | SQLite persistence (notes, tasks, history) & semantic memory |
| `ui/` & `desktop/` | **Rohit** | FastAPI routers/services, Web HUD (`ui/index.html`), PyQt6 HUD, Electron shell |
| `tests/` & `.github/` | **All** | Unit/integration tests and CI quality gates |

### Cross-Module Changes
- Any developer or agent **may** edit across modules when implementing an integrated feature or bug fix.
- Changes that cross module boundaries **must** preserve the shared interface contracts in [`ARCHITECTURE.md`](ARCHITECTURE.md), [`tools/base.py`](tools/base.py), and [`core/interfaces.py`](core/interfaces.py).
- Changes touching another maintainer's module or shared contracts should be submitted via **Pull Request** and reviewed/approved by the designated module maintainer before merging to `main`.

## 2. Interface Contract Compliance
- Every tool in `tools/` MUST inherit from `BaseTool` in [`tools/base.py`](tools/base.py) and return `ToolResult`.
- Cross-layer boundaries (Application -> Domain -> Infrastructure) MUST use the interfaces in [`core/interfaces.py`](core/interfaces.py) rather than coupling directly to concrete implementations.
- Updates to `ARCHITECTURE.md`, `tools/base.py`, or `core/interfaces.py` require maintainer review via PR.

## 3. Security & Safety First
- **NEVER** write API keys, passwords, or secrets into code files. Always read from `os.getenv(...)` via `python-dotenv`.
- **NEVER** run destructive commands (e.g. `rm -rf`, `format`, bulk file deletions) without explicit user confirmation.
- Restrict file operations to the designated safe sandbox directory during testing.

## 4. Code Quality & Standards
- Python Version: **Python 3.11+**.
- Type hints: Mandatory on all function signatures (`def foo(bar: str) -> bool:`).
- Docstrings: Concise explanation of parameters and return types.
- Error handling: Every tool and async call must be wrapped in `try/except` returning structured error results (`ToolResult(success=False, ...)`). Never crash the host process.
- Clean imports: Do not use wildcard imports (`from module import *`).
