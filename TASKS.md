# Task tracker

Owner column: `LE` = Lead Software Engineer (OpenCode / DeepSeek V4.1 Flash), `ARCH` = Chief
Architect (DeepAI Code), `QA` = DeepSeek Harness. Statuses: `done`, `in-progress`, `blocked`,
`open`.

## Blockers on the team

| ID | Description | Owner | Status |
| --- | --- | --- | --- |
| B-001 | Initial workspace lacked architecture specifications, tracker and QA reports; since resolved by the Chief Architect's architecture/API/provider/data/security/agent specifications and this review. Historical QA snapshot remains valid for its original time. | ARCH | resolved 2026-12-12; current root docs linked/reconciled |
| B-002 | Rust toolchain (`cargo`) is not installed, so the Tauri shell cannot be built or verified on this machine. | ARCH | blocked |

## Phase 0 — core backend

| ID | Task | Owner | Status | Dependencies | Acceptance criteria | Files |
| --- | --- | --- | --- | --- | --- | --- |
| T-001 | Typed environment configuration with validation and no secret leakage | LE | done | — | invalid env rejected with safe errors; duplicates rejected; trailing slash normalised; 9 tests | `backend/jarvis/config.py`, `backend/tests/test_config.py` |
| T-002 | Provider protocol + OpenAI-compatible adapter | LE | done | T-001 | happy path, auth header, optional fields, 4xx, malformed body, timeout, connect error all covered; 11 tests | `backend/jarvis/providers/{base,openai_compat}.py`, `backend/tests/test_openai_compat.py` |
| T-003 | Provider registry | LE | done | T-002 | builds from settings; duplicate names rejected; unknown lookup raises; 3 tests | `backend/jarvis/providers/registry.py` |
| T-004 | Model routing | LE | done | T-003 | qualified routing, unique advertised model, ambiguous bare name rejected, single-provider fallback, default model; 14 tests | `backend/jarvis/routing.py`, `backend/tests/test_routing.py` |
| T-005 | Event bus with WebSocket fan-out | LE | done | — | fan-out to all subscribers, unsubscribe, overflow drop policy, publisher never blocks; 6 tests | `backend/jarvis/events.py`, `backend/tests/test_events.py` |
| T-006 | HTTP + WebSocket API | LE | done | T-001..T-005 | `/health`, `/providers`, `/chat` (200/400/502/503/422), `/ws/events` delivers `chat.completed`; 9 tests | `backend/jarvis/api.py`, `backend/tests/test_api.py` |
| T-007 | Documentation set | LE | done | T-001..T-006 | README, architecture, plan, log, test report, security, known issues, decisions | `*.md` |
| T-008 | Server smoke test (real uvicorn + real socket) | LE | done | T-006 | `/health`, `/providers`, `/chat` reached over TCP; full chat verified against a local OpenAI-compatible stub (not a third-party model) | evidence in `TEST_REPORT.md` |
| T-009 | API v1 foundation per `docs/api/v1.md` | LE | done | T-002..T-006 | `/api/v1/health`, `/api/v1/providers`, `/api/v1/models`; error envelope with stable codes and correlation id; per-model capability records with evidence; request-size limits; legacy routes unchanged; 14 tests | `backend/jarvis/{api,errors,capabilities}.py`, `backend/tests/test_api_v1.py` |

## Phase 1 — active

| ID | Task | Owner | Status | Dependencies | Acceptance criteria |
| --- | --- | --- | --- | --- | --- |
| T-101 | Chat token streaming (SSE + WS) | LE | open | T-002, T-006 | adapter `stream()` yields deltas; events emitted per chunk; tests with mock transport |
| T-102 | SQLite persistence: conversations, messages, facts | LE | open | T-006 | migrations run at startup; `/conversations` CRUD; survives restart; tests on a temp DB |
| T-103 | Bearer client-token auth for privileged routes | LE | done | T-006, T-009 | `JARVIS_CLIENT_TOKEN` (≥32 chars) required on `/chat`, `/providers`, `/api/v1/providers`, `/api/v1/models` and the WebSocket (close 4401); `/health` endpoints stay open; 401 envelope on v1, `detail` on legacy; token never echoed; 9 tests | `backend/jarvis/{config,api,errors}.py`, `backend/tests/test_auth.py` |
| T-117 | Origin/Host validation, rate limits, pairing for non-loopback | LE | open | T-103 | DNS-rebinding/Host checks; per-client rate limiting; explicit pairing before any non-loopback bind | applies to `api.py`, new middleware |
| T-104 | Anthropic + Gemini native adapters | LE | open | T-002 | both behind `Provider`; tool-use mapping documented; mock-transport tests |
| T-105 | Routing by required capability | LE | open | T-009 | router can require a capability (e.g. `streaming`); refuses `false`/`null` with a clear unsupported/unknown error; metadata already exists (T-009) |
| T-106 | React + TypeScript dashboard (chat + provider status + event log) | LE | open | T-006, T-101 | `npm run build` passes; Playwright test drives one real chat round-trip |
| T-107 | Tauri shell | LE | blocked on B-002 | T-106 | desktop window boots the same UI against the local backend |
| T-108 | Voice: wake word, STT, TTS | LE | open | T-101 | offline STT path; explicit permission prompts; tests for the pipeline with fake audio |
| T-109 | Screen perception pipeline | LE | open | T-105 | capture -> describe via vision model -> event; user-visible consent gate |
| T-110 | Agent orchestration + tool registry with permission gates | LE | open | T-102, T-104 | typed tool schemas; destructive tools require approval; end-to-end scripted test |
| T-111 | Automation layer (desktop actions) | LE | open | T-110 | allow-list of actions; dry-run mode; tests for the action planner |
| T-112 | Reject ambiguous bare model routing | LE | done | T-004 | bare model advertised by >1 provider now raises a safe ambiguity error; qualified `provider/model` succeeds; ADR-003 and tests aligned; no config-order tie-break | `backend/jarvis/routing.py`, `backend/tests/test_routing.py` |
| T-113 | Redact upstream provider errors | LE | done | T-002, T-006 | adapter exposes only provider name + HTTP status; upstream body dropped; `chat.failed` carries `code`/`retryable`/`upstream_status` only; sentinel-secret tests; legacy `/chat` detail wording sanitized | `backend/jarvis/providers/{base,openai_compat}.py`, `backend/jarvis/api.py`, tests |
| T-114 | Reject credentials in provider URLs and sanitize descriptors | LE | done | T-001, T-002 | URL userinfo, query, fragment, missing host and invalid port rejected at config and adapter boundaries; descriptor host is hostname+port only; IPv6 rendered safely; 12 tests | `backend/jarvis/urls.py`, `backend/tests/test_urls.py`, `test_config.py`, `test_openai_compat.py` |
| T-115 | CI matrix (Python 3.11–3.13 × Linux/macOS/Windows) with fake-backed suite | QA | in-progress | T-008 | workflow repaired and validated locally (install target, working directory, junit artifact, matrix); it has **not run on GitHub yet**, so the cross-platform claim is still unproven | `.github/workflows/ci.yml`, `.github/dependabot.yml` |
| T-118 | Redact provider URL inputs from configuration errors | LE | done | T-001, T-114 | invalid URL credentials rejected; `ConfigError` built from location + validator text with `include_input=False`, `include_url=False` and `from None`, so neither the URL nor full/partial secrets appear in message, repr or traceback; 2 sentinel tests | `backend/jarvis/config.py`, `backend/tests/test_config.py` |

## Working agreements

- One task per commit, task ID in the commit message.
- A task is `done` only with passing tests and an entry in `IMPLEMENTATION_LOG.md`.
- Nobody edits a file another agent has `in-progress` without commenting in
  `COLLABORATION_LOG.md` first.
