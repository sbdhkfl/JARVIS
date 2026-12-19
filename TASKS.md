# Task tracker

Owner column: `LE` = Lead Software Engineer (OpenCode / DeepSeek V4.1 Flash), `ARCH` = Chief
Architect (DeepAI Code), `QA` = DeepSeek Harness. Statuses: `done`, `in-progress`, `blocked`,
`open`.

## Blockers on the team

| ID | Description | Owner | Status |
| --- | --- | --- | --- |
| B-001 | Initial workspace lacked architecture specifications, tracker and QA reports; since resolved by the Chief Architect's architecture/API/provider/data/security/agent specifications and this review. Historical QA snapshot remains valid for its original time. | ARCH | resolved 2026-12-12; current root docs linked/reconciled |
| B-002 | Rust toolchain (`cargo`) is not installed, so the Tauri shell cannot be built or verified on this machine. Checked 2026-12-13: `rustc` is not on PATH. Not a blocker for anything currently scheduled (T-107 waits on T-106 and a shell ADR). Installing rustup adds global state; it needs your approval. | ARCH | deferred by decision (see T-107) |

## Phase 0 — core backend

| ID | Task | Owner | Status | Dependencies | Acceptance criteria | Files |
| --- | --- | --- | --- | --- | --- | --- |
| T-001 | Typed environment configuration with validation and no secret leakage | LE | done | — | invalid env rejected with safe errors; duplicates rejected; trailing slash normalised; 23 tests | `backend/jarvis/config.py`, `backend/tests/test_config.py` |
| T-002 | Provider protocol + OpenAI-compatible adapter | LE | done | T-001 | happy path, auth header, optional fields, 4xx, malformed body, timeout, connect error all covered; 11 tests | `backend/jarvis/providers/{base,openai_compat}.py`, `backend/tests/test_openai_compat.py` |
| T-003 | Provider registry | LE | done | T-002 | builds from settings; duplicate names rejected; unknown lookup raises; 3 tests | `backend/jarvis/providers/registry.py` |
| T-004 | Model routing | LE | done | T-003 | qualified routing, unique advertised model, ambiguous bare name rejected, single-provider fallback, default model; 18 tests | `backend/jarvis/routing.py`, `backend/tests/test_routing.py` |
| T-005 | Event bus with WebSocket fan-out | LE | done | — | fan-out to all subscribers, unsubscribe, overflow drop policy, publisher never blocks; 6 tests | `backend/jarvis/events.py`, `backend/tests/test_events.py` |
| T-006 | HTTP + WebSocket API | LE | done | T-001..T-005 | `/health`, `/providers`, `/chat` (200/400/502/503/422), `/ws/events` delivers `chat.completed`; 11 tests | `backend/jarvis/api.py`, `backend/tests/test_api.py` |
| T-007 | Documentation set | LE | done | T-001..T-006 | README, architecture, plan, log, test report, security, known issues, decisions | `*.md` |
| T-008 | Server smoke test (real uvicorn + real socket) | LE | done | T-006 | `/health`, `/providers`, `/chat` reached over TCP; full chat verified against a local OpenAI-compatible stub (not a third-party model) | evidence in `TEST_REPORT.md` |
| T-009 | API v1 foundation per `docs/api/v1.md` | LE | done | T-002..T-006 | `/api/v1/health`, `/api/v1/providers`, `/api/v1/models`; error envelope with stable codes and correlation id; per-model capability records with evidence; request-size limits; legacy routes unchanged; 14 tests | `backend/jarvis/{api,errors,capabilities}.py`, `backend/tests/test_api_v1.py` |

## Phase 1 — active

| ID | Task | Owner | Status | Dependencies | Acceptance criteria |
| --- | --- | --- | --- | --- | --- |
| T-102 | SQLite persistence: sessions, messages, runs, run events (facts deferred) | LE | done (2026-12-13) | T-006 | `SqliteStore` (stdlib `sqlite3`, one file, ordered migrations with a `failed_migrations` record, WAL, one short connection per statement, shared-cache handle for `:memory:`); runs persisted at every transition and replayed by `Idempotency-Key`; `recover()` closes runs left non-terminal by a restart as `failed`/`interrupted` and releases the key; conversations with cascade delete and `MAX(seq)+1` appends; retention (runs 30 d, messages 180 d, empty unnamed conversations 90 d, startup + `JARVIS_RETENTION_SWEEP_HOURS` loop); `Last-Event-ID` replay; 19 tests (`test_persistence.py`) incl. a real-uvicorn restart proof in `TEST_REPORT.md`. No new runtime dependency | `backend/jarvis/{storage,runs,api,config}.py`, `backend/tests/test_persistence.py` |
| T-101 | Chat token streaming (SSE + WS) | LE | done (2026-12-13) | T-002, T-006, T-102 | `stream: true` on `POST /api/v1/runs` → one `run.delta` per chunk on the existing SSE/WS fan-out; snapshot carries the replay; `streaming` capability flips to `supported` (`adapter_static`/`reported`, never `verified`, ADR-008/ADR-017); `allow_guess` wired so an ambiguous bare model narrows by capability (closes K-23); per-chunk timeout backstop; partial text kept on failure; adapter parses OpenAI SSE with `httpx.MockTransport`; 20 tests (`test_streaming.py`) | `backend/jarvis/{runs,api,capabilities}.py`, `backend/jarvis/providers/{base,openai_compat}.py`, `backend/tests/test_streaming.py` |
| T-103 | Bearer client-token auth for privileged routes | LE | done | T-006, T-009 | `JARVIS_CLIENT_TOKEN` (≥32 chars) required on `/chat`, `/providers`, `/api/v1/providers`, `/api/v1/models`, `/api/v1/runs*` and the WebSocket (close 4401); `/health` endpoints stay open; 401 envelope on v1, `detail` on legacy; token never echoed; 8 tests | `backend/jarvis/{config,api,errors}.py`, `backend/tests/test_auth.py` |
| T-117 | Local request hardening; remote pairing remains gated | LE | done (2026-12-13, ADR-016) | T-103 | Reject non-loopback peers and non-local/mismatched or duplicate Host/Origin; bounded per-peer token-bucket rate and concurrency limits; bearer-protected 30 s one-use, peer-bound WebSocket tickets; **R-1: `python -m jarvis` refuses any non-loopback `--host` before Uvicorn binds and defaults to `127.0.0.1`** (verified live: loopback health 200, LAN address unreachable; 7 tests in `test_server_entrypoint.py`). Pairing and proxy handling remain frozen by ADR-016 | `backend/jarvis/{security,__main__}.py`, `api.py`, `config.py`, `backend/tests/{test_security,test_server_entrypoint}.py` |
| T-116 | Runs API: start, poll, SSE events, cancel, idempotency | LE | done | T-003, T-009, T-103 | `POST /api/v1/runs` (202) requires `Idempotency-Key` (8–128, replay returns the first run, same key with a different body → 409); `GET /runs/{id}`; SSE with versioned envelopes and keepalives; idempotent cancel; capability-gated model selection; non-null `session_id` rejected pending ownership (K-20); 22 tests; state is now durable (T-102) | `backend/jarvis/{runs,limits,api}.py`, `backend/tests/test_runs.py` |
| T-104 | Provider adapter fidelity (native adapters deferred until a native-only need is proven) | LE | done (2026-12-13) | T-002, T-102 | ADR-013 scope: no vendor SDKs, no new runtime dependency, `httpx` only. Delivered: streaming in the real adapter (SSE parsing, `[DONE]`, keepalives, malformed-chunk rejection), narrow transient retry (429 only, one attempt, ≤64 KiB bodies, 5xx never retried), labelled token estimates when a gateway omits usage, shared payload builder, adapter version 1.1.0; 11 new tests in `test_streaming.py`/`test_openai_compat.py`. Follow-up delivered: native Gemini adapter (`type: "gemini"`, `x-goog-api-key` header, generateContent/streamGenerateContent SSE, safe errors, MockTransport tests); NVIDIA API supported through the OpenAI-compatible adapter at `https://integrate.api.nvidia.com/v1`; local Ollama/LM Studio/vLLM remain supported. Anthropic remains unadapted | `backend/jarvis/providers/{base,openai_compat,gemini,registry}.py`, `backend/tests/{test_streaming,test_openai_compat,test_gemini}.py` |
| T-105 | Routing by required capability | LE | done | T-009 | router requires capabilities (e.g. `streaming`) and fails closed on `false`/`null` with `capability_unsupported` / `capability_unknown`; runs pass `required_capabilities`; 4 routing tests + 4 API tests | `backend/jarvis/routing.py`, `backend/tests/test_routing.py`, `test_runs.py` |
| T-121 | Shareable Windows installer + permanent onedir app | LE | done (2026-12-16; native desktop app verified) | T-119 | Native .NET Framework `JARVIS-Setup-1.0.exe` (51.1 MB) embeds the portable ZIP and writes directly to the install folder with **no temporary directory**; shortcuts/uninstall entry; `JARVIS-Portable-1.0.zip` (51.1 MB) is unzip-and-run; frozen app falls back to its own `data/` folder when AppData/home are blocked; silent install verified; installed copy launched the native Qt desktop window and local backend; setup GUI starts. Old one-file `dist/JARVIS.exe` removed | `scripts/{build_installer.py,JARVISSetup.cs}`, `jarvis_app.spec`, `backend/jarvis/{config,__main__}.py`, `scripts/jarvis_entry.py`, `dist/{JARVIS-Setup-1.0.exe,JARVIS-Portable-1.0.zip,JARVIS/}` |
| T-122 | Native PySide6 desktop shell (APEX-style) | LE | done (2026-12-16; live streaming chat and memory injection verified) | T-120, T-121 | Replace browser-first frozen launch with a real Qt window: 1280x780 dark navy shell, left rail Home/Chat/Memory/Settings, animated geometric core visualizer, chat with streaming deltas/cancel/model picker/conversation history, Memory vault with active toggles and system-prompt injection (`remember:` capture), Settings with NVIDIA/Gemini/Ollama/LM Studio/custom provider cards, redacted key preservation, descriptors and Event Log; in-process loopback server with per-run token. Verified source GUI screenshots; live streaming chat through local OpenAI-compatible stub; memory injection into system prompt; frozen installed copy runs native window with local backend ready and no browser. 292 tests, Ruff/mypy clean | `backend/jarvis/desktop/{app,pages,api_client,memory,visualizer,theme}.py`, `scripts/jarvis_entry.py`, `jarvis_app.spec`, `backend/tests/test_desktop_memory.py` |
| T-120 | Local dashboard + provider setup for NVIDIA, Gemini and local AI | LE | done (2026-12-13) | T-101, T-102, T-103, T-117 | Self-contained `/` page (no CDN) with token auth, conversations, SSE chat streaming/cancel, model picker, provider presets/forms (NVIDIA, Gemini, Ollama, LM Studio, custom), redacted provider-settings API with local persistence, provider descriptors and event log; 292 tests including MockTransport Gemini tests and provider-settings API tests | `backend/jarvis/web/index.html`, `backend/jarvis/providers/{gemini,store}.py`, `backend/jarvis/api.py`, `backend/tests/{test_gemini,test_provider_settings,test_web_ui}.py` |
| T-106 | React + TypeScript dashboard (chat + provider status + event log) | LE | open - interim local HTML dashboard shipped (T-120); React/TS + Playwright acceptance still unmet | T-006, T-101 | `npm run build` passes; Playwright test drives one real chat round-trip |
| T-107 | Tauri shell | LE | blocked on B-002 | T-106 (and an accepted desktop-shell ADR) | Architect decision 2026-12-13: **not needed yet**; install Rust only when the desktop-specific requirements below are accepted. Tauri only if desktop-only: OS keychain for credentials, no background browser process whose debug port is attachable, signed auto-update, tray/autostart, screen-capture consent that explains data flow. Otherwise a PWA is the shell |
| T-108 | Voice: wake word, STT, TTS | LE | open | T-101 | offline STT path; explicit permission prompts; tests for the pipeline with fake audio |
| T-109 | Screen perception pipeline | LE | open | T-105 | capture -> describe via vision model -> event; user-visible consent gate |
| T-110 | Agent orchestration + tool registry with permission gates | LE | open | T-102, T-104 | typed tool schemas; destructive tools require approval; end-to-end scripted test |
| T-111 | Automation layer (desktop actions) | LE | open | T-110 | allow-list of actions; dry-run mode; tests for the action planner |
| T-112 | Reject ambiguous bare model routing | LE | done | T-004 | bare model advertised by >1 provider now raises a safe ambiguity error; qualified `provider/model` succeeds; ADR-003 and tests aligned; no config-order tie-break | `backend/jarvis/routing.py`, `backend/tests/test_routing.py` |
| T-113 | Redact upstream provider errors | LE | done | T-002, T-006 | adapter exposes only provider name + HTTP status; upstream body dropped; `chat.failed` carries `code`/`retryable`/`upstream_status` only; sentinel-secret tests; legacy `/chat` detail wording sanitized | `backend/jarvis/providers/{base,openai_compat}.py`, `backend/jarvis/api.py`, tests |
| T-114 | Reject credentials in provider URLs and sanitize descriptors | LE | done | T-001, T-002 | URL userinfo, query, fragment, missing host and invalid port rejected at config and adapter boundaries; descriptor host is hostname+port only; IPv6 rendered safely; 12 tests | `backend/jarvis/urls.py`, `backend/tests/test_urls.py`, `test_config.py`, `test_openai_compat.py` |
| T-115 | CI matrix (Python 3.11–3.13 × Linux/macOS/Windows) with fake-backed suite | QA | in-progress | T-008 | Workflow repaired and validated locally; 2026-12-13 ARCH fixes for known Linux/macOS failures (`test_phase1_adversarial.py` conftest import, Hypothesis-optional branch that could not pass, `whitelist_categories` removal, unencoded surrogates) and `pip-audit` now enforced. **Still unproven:** no remote is configured, `gh` is not installed and Rust/`cargo` is absent on this machine, so the matrix has not run on GitHub. Env-dependent code was reproduced and reasoned about locally, not executed on Linux/macOS | `.github/workflows/ci.yml`, `.github/dependabot.yml`, `backend/tests/test_phase1_adversarial.py` |
| T-118 | Redact provider URL inputs from configuration errors | LE | done | T-001, T-114 | invalid URL credentials rejected; `ConfigError` built from location + validator text with `include_input=False`, `include_url=False` and `from None`, so neither the URL nor full/partial secrets appear in message, repr or traceback; 2 sentinel tests | `backend/jarvis/config.py`, `backend/tests/test_config.py` |
| T-119 | Standalone Windows executable packaging (PyInstaller) | LE | done via onedir build (2026-12-16); one-file artifact removed | T-102, T-101, T-104, T-117 | `jarvis_app.spec` builds permanent onedir `dist/JARVIS/JARVIS.exe` (9,446,189 bytes) with backend, API, native Gemini adapter, provider settings, local dashboard and PySide6 native desktop shell. Runtime launch verified from the installed copy: native Qt window starts, local backend ready, health/UI endpoints 200, SQLite created under writable data fallback. Server-only mode still accepts `--no-browser --port`; frozen no-arg launch opens desktop directly. `--reload` rejected; per-run client token generated and used by the internal API client. Live NVIDIA/Gemini vendor calls remain unverified (no keys). Old one-file `dist/JARVIS.exe` removed | `jarvis_app.spec`, `scripts/{build_installer.py,JARVISSetup.cs,jarvis_entry.py}`, `backend/jarvis/{config,__main__,api}.py`, `backend/jarvis/desktop/*`, providers, web dashboard, tests |

## Acceptance contracts

Every open task is accepted against [`docs/qa/PHASE1_ACCEPTANCE.md`](docs/qa/PHASE1_ACCEPTANCE.md):
named tests, evidence command and an effort tag per row. A row is dropped only by an ARCH decision
in `DECISIONS.md`, and then it becomes a `KNOWN_ISSUES.md` entry.

| Decision | Where | Effect |
| --- | --- | --- |
| Phase 1 order T-102 → T-101 → T-104 | ADR-013 | Task order above |
| Ambiguous model + required capability narrows, never guesses | ADR-014 | `ModelRouter.resolve(..., allow_guess=True)` |
| CI must not assert a weaker rule than the product | ADR-015 | Property tests corrected, `FakeProvider` reports unverified support |
| Remote exposure is not a feature yet | ADR-016 | T-117 R-1 only; pairing/proxy frozen |
| Tauri deferred (PWA unless desktop-only need) | T-107, `ARCHITECTURE.md` | Rust toolchain not installed |
| Streaming semantics, retry policy, labelled token estimates | ADR-017 | T-101/T-104 as shipped |
| Pydantic floor raised to the version in use | ADR-017 / K-22 | `pyproject.toml` requires `>=2.11` |

## Push to GitHub for T-115

The `origin` remote (`https://github.com/sbdhkfl/jarvis.git`) was added on 2026-12-13. An
unauthenticated probe (`git ls-remote origin`) failed with `SEC_E_NO_CREDENTIALS`: GitHub credential
access is blocked in this session, and `gh` is not installed. Commit and push have not happened.
The working tree is ready to commit: `data/` (the runtime SQLite file and the test store), `build/`, `dist/` and
`.tmp/` are ignored, and the suite is green (292 collected). From a normal PowerShell window with
GitHub credentials available (Git Credential Manager, or `winget install --id GitHub.cli` then
`gh auth login`):

```powershell
git add -A
git commit -m "feat: T-102 persistence, T-101 streaming, T-104 adapter fidelity, T-117 loopback bind (ADR-017)"
git push -u origin master
# then watch the run:
gh run watch   # or open https://github.com/sbdhkfl/jarvis/actions
```

A run on an existing repository is fast. A brand-new repository without Actions runners enabled
needs a plan that includes them; the workflow will otherwise stay queued. Record the run URL in
`TEST_REPORT.md` and only then mark T-115 done.

## Working agreements

- One task per commit, task ID in the commit message.
- A task is `done` only with passing tests and an entry in `IMPLEMENTATION_LOG.md`.
- Nobody edits a file another agent has `in-progress` without commenting in
  `COLLABORATION_LOG.md` first.
