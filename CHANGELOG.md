# Changelog

All notable changes to JARVIS are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [2.0.0] — 2026-12-28 · "Mark VII"

The cockpit release. JARVIS grows from a chat + runs backend into a complete local-first AI
cockpit: agent workspace, grounded knowledge, long-term memory, automations, artifacts, model
comparison, approvals and a single-file zero-build UI — benchmarked against the ten most popular
peer projects ([docs/BENCHMARK.md](docs/BENCHMARK.md)).

### Added — backend

- **Agentic assistant orchestrator** (`assistant.py`): `POST /api/v1/assistant/chat` streams 14
  typed SSE events (`run.started`, `memory.saved`, `message.created`, `assistant.started`,
  `assistant.delta`, `assistant.reset`, `tool.started`, `tool.approval_required`,
  `tool.approval_resolved`, `tool.completed`, `assistant.completed`, `assistant.cancelled`,
  `assistant.failed`, `done`), with a bounded tool loop (5 steps), cancellation
  (`POST /api/v1/assistant/cancel/{run_id}`), non-streaming mode and full run metadata persisted
  with every assistant message.
- **11 built-in tools** (`tools.py`) with JSON-schema arguments and risk tiers: `get_datetime`,
  `calculator`, `web_search` (SearXNG or DuckDuckGo HTML), `web_fetch` (SSRF-guarded),
  `knowledge_search`, `list_memories`, `save_memory`, `workspace_list`, `workspace_read`,
  `workspace_write`, `run_python` (temp dir, reduced env, 10 s timeout).
- **Approval gate**: `POST /api/v1/approvals/{approval_id}` with `allow` / `deny` + `remember`
  ("always allow this tool in this conversation"), `ask` and `auto` modes, timeout handling.
- **Agent registry** (`agents.py`): 7 built-in specialists (JARVIS, Researcher, Coder, Analyst,
  Writer, Sentinel, Tutor) and custom-agent CRUD (`/api/v1/agents`) with tool belts, icons,
  accents and temperature.
- **Knowledge base** (`knowledge.py`): document ingestion (`/api/v1/knowledge`), HTML stripping,
  paragraph-aware chunking (1,100 chars / 160 overlap), BM25 ranking, automatic retrieval with
  `[K1]…[K4]` citations and a Sources panel payload.
- **Memory Vault**: SQLite-backed memories (`/api/v1/memories`) with categories, pinning, search
  and sources; pinned + BM25-relevant memories injected into every prompt; deterministic
  "Remember that… / Don't forget… / Keep in mind… / Note that…" capture; `save_memory` /
  `list_memories` tools.
- **Automations** (`automation.py`): scheduled tasks (`once`, `interval`, `daily`),
  `TaskScheduler` background loop, next-run computation, run-now endpoint
  (`POST /api/v1/tasks/{task_id}/run`), last status/result tracking and a conversation per run.
- **Artifacts / workspace API**: `GET /api/v1/workspace`, `GET /api/v1/workspace/file?path=`,
  `DELETE /api/v1/workspace/file?path=` with traversal protection and kind detection.
- **Export** (`export.py`): `GET /api/v1/export?format=markdown|json[&conversation_id=]`.
- **Diagnostics**: `GET /api/v1/stats`, `GET /api/v1/tools`, `POST /api/v1/probe` (live
  round-trip test for a provider model).
- **Conversation management** (`/api/v1/conversations`): rich summaries (agent, model, pinned,
  message count, last message), create, rename, pin/unpin, agent/model switch, delete.
- **Storage schema v2** (additive migration): `sessions` columns (`agent_id`, `model_id`,
  `pinned`), `messages.metadata`, plus `memories`, `knowledge_docs`, `knowledge_chunks`,
  `custom_agents`, `scheduled_tasks`.
- **Settings**: `JARVIS_SCHEDULER` (default on), `JARVIS_WORKSPACE_DIR`, `JARVIS_SEARXNG_URL`,
  `JARVIS_TOOL_APPROVAL_TIMEOUT` (default 180 s).

### Added — cockpit (web)

- **Single-file Mark VII cockpit** (~324 KB `backend/jarvis/web/index.html`, zero external
  assets, inline CSS + JS + SVG sprite + data-URI favicon) with eight views:
  - **Command Center** — greeting, animated reactor, quick actions, feature strip, metrics grid,
    recent conversations, system status, agents on duty.
  - **Conversations** — history panel with search/pin/rename/delete, streaming thread, Markdown
    rendering, tool traces, citation chips, memory chips, image attachments, composer with
    tool/memory/knowledge pills and approval mode, run-configuration panel, exports.
  - **Compare mode** — pick up to four models, parallel runs, latency/token stats, copy.
  - **Approval cards** — risk badge, exact arguments, Deny / Allow once / Always allow, auto mode.
  - **Agent Workspace** — specialist cards + agent builder modal.
  - **Knowledge Base** — dropzone, single-file preview, bulk index, search, delete.
  - **Memory Vault** — filters, search, pin, add/edit modal, clear all.
  - **Automations** — task cards, templates, once/interval/daily builder, toggle, run now.
  - **Artifacts** — gallery, preview modal (Markdown rendered), copy, download, delete.
  - **Settings** — provider presets (NVIDIA, Gemini, Ollama, LM Studio, OpenRouter, custom),
    editable rows, connection probe, tool catalog, system health, data counters, exports, API
    surface list, lock session.
- **Command palette (Ctrl/⌘+K)** over views, conversations and actions with keyboard navigation.
- **Deep links**: `#/chat/<session_id>` restores a conversation directly; back/forward navigate
  views.
- **Auth lock screen** when `JARVIS_CLIENT_TOKEN` is required, with unlock flow and session-only
  token storage.
- **Responsive design**: mobile rail drawer, conversation drawer (≤ 920 px), run-panel overlay
  (≤ 1320 px) with shared blurred backdrop, tablet layout, reduced-motion support.
- **Toasts, modal system** (focus trap, Esc, backdrop click), accessible icon buttons and
  dialogs.

### Added — desktop app

- **`JARVIS.exe` ships the Mark VII cockpit as a native app window.** The packaged entry point now
  starts the local server (per-run bearer token, loopback only) and opens the cockpit in a
  chromeless Edge/Chrome app window (`--app`, dedicated `browser-profile`, 1440×940) — no tabs, no
  address bar; closing the window closes JARVIS. The legacy PySide6 shell stays available via
  `JARVIS.exe --desktop` / `python -m jarvis.desktop`.
- **One-time token handoff**: the app window opens `/#token=<token>`; the cockpit consumes the
  token before its first API call, stores it in `sessionStorage` and scrubs it from the URL
  (`history.replaceState`) — `consumeLaunchToken()` in the single-file cockpit.
- **`python -m jarvis --app`** gives the same app-window experience from source (per-run token
  unless `JARVIS_DEV=1` or `JARVIS_CLIENT_TOKEN` is set); `--open-browser` still opens a normal tab
  and `--no-browser` runs headless.
- **App icon and Windows version resource**: `packaging/jarvis.ico` (reactor, 16–256 px),
  `packaging/jarvis.svg`, `packaging/jarvis.png`, `packaging/version_info.txt` (JARVIS 2.0.0,
  "JARVIS Mark VII - local-first AI cockpit").
- **Versioned installer and portable builds published as release assets**:
  `JARVIS-Setup-2.0.0.exe` (per-user install, Start Menu + Desktop shortcuts, uninstall entry,
  `--silent/--dir/--no-launch`, compiled with the built-in .NET `csc.exe`) and
  `JARVIS-Portable-2.0.0.zip` (unzip and run). `scripts/build_installer.py` derives the artifact
  names from `jarvis.__version__`.

### Changed

- Version bumped to **2.0.0** (`jarvis.__version__`, `pyproject.toml`, desktop shell, installer
  entry).
- Dashboard contract tests updated for the Mark VII surface (single inline script, inline data:
  favicon, all `/api/v1` references present).
- Desktop shell about label and client metadata report 2.0.0.

### Documentation

- New: [docs/BENCHMARK.md](docs/BENCHMARK.md) (17 projects researched, 10-peer capability matrix,
  borrowed features, gaps & roadmap), [docs/architecture/mark-vii.md](docs/architecture/mark-vii.md),
  [CHANGELOG.md](CHANGELOG.md), [docs/screenshots/](docs/screenshots/README.md) (30 captures),
  [docs/qa/V2_TEST_REPORT.md](docs/qa/V2_TEST_REPORT.md).
- Rewritten: [README.md](README.md), [docs/api/v1.md](docs/api/v1.md), [ARCHITECTURE.md](ARCHITECTURE.md).

### Security

- SSRF validation on every hop for `web_fetch` / `web_search`; workspace path confinement;
  risk-tiered approvals; sanitised upstream errors; `run_python` isolated to a temporary
  directory with a reduced environment and a hard timeout.

### Tests

- 344 tests passing (from 292), including new `test_mark_vii.py` coverage for assistant streaming,
  approvals, memory capture, knowledge citations, agent/memory/knowledge/task CRUD, export, probe,
  stats and workspace artifacts, plus `--app` mode / token-handoff tests in `test_server_entrypoint.py`
  and `test_web_ui.py`.

## [1.0.0] — 2026-12-13

- Initial release: FastAPI core with `/health`, `/providers`, `/chat`, `/ws/events`, `/api/v1`
  foundation (runs, durable SSE, idempotency, capability-gated routing), OpenAI-compatible +
  native Gemini adapters, SQLite persistence, loopback security hardening, bearer token auth,
  first-class NVIDIA / Gemini / Ollama / LM Studio provider support, self-contained dashboard,
  and a native PySide6 Windows desktop app with voice, vision, allow-listed skills, MCP servers
  and installer / portable packaging.
