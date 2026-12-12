# Task tracker

Owner column: `LE` = Lead Software Engineer (OpenCode / DeepSeek V4.1 Flash), `ARCH` = Chief
Architect (DeepAI Code), `QA` = DeepSeek Harness. Statuses: `done`, `in-progress`, `blocked`,
`open`.

## Blockers on the team

| ID | Description | Owner | Status |
| --- | --- | --- | --- |
| B-001 | No architect specifications, `TASKS.md` or QA reports existed in the workspace (empty folder, no git history). Phase 1 was implemented from the stack and priorities stated in the project brief. | ARCH | blocked (waiting on spec files) |
| B-002 | Rust toolchain (`cargo`) is not installed, so the Tauri shell cannot be built or verified on this machine. | ARCH | blocked |

## Phase 0 — core backend

| ID | Task | Owner | Status | Dependencies | Acceptance criteria | Files |
| --- | --- | --- | --- | --- | --- | --- |
| T-001 | Typed environment configuration with validation and no secret leakage | LE | done | — | invalid env rejected with safe errors; duplicates rejected; trailing slash normalised; 9 tests | `backend/jarvis/config.py`, `backend/tests/test_config.py` |
| T-002 | Provider protocol + OpenAI-compatible adapter | LE | done | T-001 | happy path, auth header, optional fields, 4xx, malformed body, timeout, connect error all covered; 11 tests | `backend/jarvis/providers/{base,openai_compat}.py`, `backend/tests/test_openai_compat.py` |
| T-003 | Provider registry | LE | done | T-002 | builds from settings; duplicate names rejected; unknown lookup raises; 3 tests | `backend/jarvis/providers/registry.py` |
| T-004 | Model routing | LE | done | T-003 | prefix, advertised, shared, unadvertised, default, empty cases; 11 tests | `backend/jarvis/routing.py`, `backend/tests/test_routing.py` |
| T-005 | Event bus with WebSocket fan-out | LE | done | — | fan-out to all subscribers, unsubscribe, overflow drop policy, publisher never blocks; 6 tests | `backend/jarvis/events.py`, `backend/tests/test_events.py` |
| T-006 | HTTP + WebSocket API | LE | done | T-001..T-005 | `/health`, `/providers`, `/chat` (200/400/502/503/422), `/ws/events` delivers `chat.completed`; 9 tests | `backend/jarvis/api.py`, `backend/tests/test_api.py` |
| T-007 | Documentation set | LE | done | T-001..T-006 | README, architecture, plan, log, test report, security, known issues, decisions | `*.md` |
| T-008 | Server smoke test (real uvicorn + real socket) | LE | done | T-006 | `/health`, `/providers`, `/chat` reached over TCP; full chat verified against a live OpenAI-compatible endpoint | evidence in `TEST_REPORT.md` |

## Phase 1 — next up (not started)

| ID | Task | Owner | Status | Dependencies | Acceptance criteria |
| --- | --- | --- | --- | --- | --- |
| T-101 | Chat token streaming (SSE + WS) | LE | open | T-002, T-006 | adapter `stream()` yields deltas; events emitted per chunk; tests with mock transport |
| T-102 | SQLite persistence: conversations, messages, facts | LE | open | T-006 | migrations run at startup; `/conversations` CRUD; survives restart; tests on a temp DB |
| T-103 | API authentication + per-client rate limiting | LE | open | T-006 | bearer token required on non-health routes; token from env only; 401/429 tests |
| T-104 | Anthropic + Gemini native adapters | LE | open | T-002 | both behind `Provider`; tool-use mapping documented; mock-transport tests |
| T-105 | Provider capability metadata + routing by capability | LE | open | T-002, T-004 | vision/tools/JSON declared per model; router can require a capability |
| T-106 | React + TypeScript dashboard (chat + provider status + event log) | LE | open | T-006, T-101 | `npm run build` passes; Playwright test drives one real chat round-trip |
| T-107 | Tauri shell | LE | blocked on B-002 | T-106 | desktop window boots the same UI against the local backend |
| T-108 | Voice: wake word, STT, TTS | LE | open | T-101 | offline STT path; explicit permission prompts; tests for the pipeline with fake audio |
| T-109 | Screen perception pipeline | LE | open | T-105 | capture -> describe via vision model -> event; user-visible consent gate |
| T-110 | Agent orchestration + tool registry with permission gates | LE | open | T-102, T-104 | typed tool schemas; destructive tools require approval; end-to-end scripted test |
| T-111 | Automation layer (desktop actions) | LE | open | T-110 | allow-list of actions; dry-run mode; tests for the action planner |

## Working agreements

- One task per commit, task ID in the commit message.
- A task is `done` only with passing tests and an entry in `IMPLEMENTATION_LOG.md`.
- Nobody edits a file another agent has `in-progress` without commenting in
  `COLLABORATION_LOG.md` first.
