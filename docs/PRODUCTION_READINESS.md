# Production-Readiness Acceptance Criteria

No feature or release of **VAJRA (Project JARVIS)** may be labeled production-ready until every measurable gate below passes:

## 1. Security Gates
- **API & WebSocket Auth**: All non-public HTTP routes and `/ws` / `/ws/jarvis` reject missing/invalid session tokens (`401`/`4401`) and untrusted `Origin` headers (`403`/`4403`) independently of CORS.
- **RBAC**: Read-only tokens are rejected (`403`) on privileged endpoints (`/api/config/set-key`, `/api/memory/fact/{key}`, `/api/upload`, `/api/open-file`, `/api/chat`).
- **Uploads & Private Files**: Uploads pass MIME + magic-byte validation and are quarantined with randomized names; `/workspace` and `/temp_vision` have zero unauthenticated static mounts.
- **Execution Safety**: `RunCommandTool` uses argument arrays (`shell=False`) + executable allowlist; `RunPythonTool` runs in isolated mode/container; `core/confirm.py` tokens are single-use and bound to session, operation, args digest, and TTL.
- **Static Scan**: `bandit -r core tools ui memory voice vision creator messaging -ll -q` reports 0 high/medium issues.

## 2. Reliability & Verification Gates
- **Test Suites**: `pytest` passes 100% of core, architecture, security, E2E, and external-failure suites with 0 failures.
- **Timeouts & Idempotency**: Every tool call executes under `TimeoutPolicy` with a unique `execution_id` and persisted state in `IdempotencyStore`.
- **Independent Verification**: File-producing and multi-step tasks pass `TaskVerifier` post-condition checks before reporting `COMPLETED`.

## 3. Performance & Resource Gates
- **Bounded Memory & Queues**: Conversation history is bounded (`MAX_HISTORY_ENTRIES`), live voice audio queues are bounded (`maxsize <= 256`), and SQLite history retention (`apply_history_retention`) keeps DB size bounded.
- **Fast-Path Latency**: Local deterministic queries (time, date, system telemetry) respond in `< 100 ms` without LLM round-trips.

## 4. Recovery & Observability Gates
- **Structured Errors**: All tool/service failures emit structured `error_code`, `execution_id`, and contextual structured logs (`core/observability.py`) without crashing the host process.
- **Graceful Degradation**: Simulated outages for Gemini (429/503), OpenAI/Ollama, Telegram, Google Workspace, and Edge-TTS degrade cleanly to actionable user messages or offline fallbacks.

## 5. User Acceptance Testing (UAT)
- **Multilingual STT**: `voice/stt_benchmark.py` passes WER/CER targets (`en <= 0.15`, `hi/mr <= 0.25`, `mixed <= 0.30`).
- **Desktop Launch**: `VAJRA.bat` and packaged Electron app (`desktop/`) launch, authenticate, and connect to `/ws/jarvis` cleanly.
