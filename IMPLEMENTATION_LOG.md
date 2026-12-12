# Implementation log

Newest first. Every entry: what changed, why, files, verification.

## 2026-12-12 — Phase 0 core backend (T-001 … T-008)

**Context.** The workspace `C:\Users\sbdhk\Downloads\JARVIS` was empty: no git repository,
no specification files, no `TASKS.md`, no QA reports from the other agents in the
collaboration protocol. Rather than write an application against invented requirements, the
first phase named in the brief ("core backend, event system and provider architecture") was
implemented directly, with the stack fixed by the brief.

**What changed**

| Area | File | Notes |
| --- | --- | --- |
| Settings from env | `backend/jarvis/config.py` | Pydantic models, `extra="forbid"`, http(s) URL check, duplicate-name check, `ConfigError` with messages that never contain secrets |
| Provider contract | `backend/jarvis/providers/base.py` | `Provider` protocol, `Message`, `ChatRequest`, `ChatResponse`, `ProviderError` |
| OpenAI-compatible adapter | `backend/jarvis/providers/openai_compat.py` | explicit URL join (no httpx base_url surprises), timeouts and transport errors mapped to `ProviderError`, response body truncated to 300 chars |
| Registry | `backend/jarvis/providers/registry.py` | name → provider, `UnknownProvider`, `build_registry(settings)` |
| Routing | `backend/jarvis/routing.py` | prefix / advertised / single-provider fallback, documented tie-break |
| Event bus | `backend/jarvis/events.py` | fan-out, per-subscriber bounded queue, drop-newest policy, `dropped` counter |
| API | `backend/jarvis/api.py` | app factory with dependency injection for tests; `/health`, `/providers`, `/chat`, `/ws/events`; 400/422/502/503 paths |
| Tests | `backend/tests/*` | 47 tests |
| Docs | `README.md`, `ARCHITECTURE.md`, `DEVELOPMENT_PLAN.md`, `TASKS.md`, `TEST_REPORT.md`, `SECURITY_REVIEW.md`, `KNOWN_ISSUES.md`, `DECISIONS.md`, `COLLABORATION_LOG.md` | |
| Tooling | `pyproject.toml`, `.env.example`, `.gitignore` | pytest config: `pythonpath=backend`, `asyncio_mode=auto` |

**Verification**

- `.venv\Scripts\python.exe -m pytest` → 47 passed, 1 third-party deprecation warning.
- Live server: `uvicorn jarvis.api:app` on 127.0.0.1:8765 → `/health` 200, `/providers` 200,
  `/chat` 503 with no providers (correct).
- Full chat round-trip over TCP against a stub OpenAI-compatible endpoint returning
  `{"content": "stub says: status report", "model": "stub-model", "provider": "local", ...}`.

**Not done, deliberately**

- No frontend, Tauri shell, memory, streaming, agents, voice or vision — they are separate
  phases in `TASKS.md`, and the Tauri shell is blocked on a missing Rust toolchain.
- No API authentication yet; flagged as the top security gap in `SECURITY_REVIEW.md` before
  any non-localhost binding.
