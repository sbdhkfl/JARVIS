<div align="center">

# J A R V I S

### Mark VII · v2.0.0 · your local-first AI cockpit

**A private command center for your models, memory, knowledge and automations — one Python process, one SQLite file, one self-contained cockpit.**

![Version](https://img.shields.io/badge/version-2.0.0-f5c451?style=for-the-badge)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-38d9ff?style=for-the-badge&logo=python&logoColor=white)
![Tests](https://img.shields.io/badge/tests-344%20passing-3ddc97?style=for-the-badge)
![Local-first](https://img.shields.io/badge/local--first-loopback%20only-b388ff?style=for-the-badge&logo=shield&logoColor=white)
![Cockpit](https://img.shields.io/badge/cockpit-single%20file%20%C2%B7%20zero%20build-ff7a8a?style=for-the-badge)

[Quick start](#-quick-start) · [Screenshots](#-screenshots) · [Features](#-what-mark-vii-can-do) · [Benchmark](docs/BENCHMARK.md) · [API](docs/api/v1.md) · [Architecture](docs/architecture/mark-vii.md) · [Changelog](CHANGELOG.md)

![JARVIS Mark VII — Command Center](docs/screenshots/command-center.png)

</div>

---

## What JARVIS is

JARVIS is a **personal AI assistant you run on your own machine**. You bring the models — an
OpenAI-compatible endpoint (NVIDIA API, OpenRouter, OpenAI, …), Google Gemini's native API, or a
local runtime such as Ollama or LM Studio — and JARVIS turns them into a single, coherent
cockpit:

- **Talk to a team of specialists**, not one generic bot: JARVIS, Researcher, Coder, Analyst,
  Writer, Sentinel and Tutor ship built in, and you can forge your own with a prompt, a tool belt,
  an icon and an accent colour.
- **Grounded answers**: JARVIS searches your local knowledge base (BM25) and shows citations
  (`K1…Kn`) under every answer, and recalls what it knows about you from a Memory Vault.
- **It actually does things**: 11 built-in tools — web search, page fetch, calculator, Python
  execution, workspace files, memory, knowledge search — each with a risk level and an
  **approval gate** you control.
- **It remembers, schedules and produces**: a Memory Vault, a scheduler for daily/interval/one-shot
  automations, and an Artifacts workspace for everything JARVIS writes.
- **It's beautiful and instant**: one 324 KB self-contained cockpit served straight from the
  Python process — no Node toolchain, no Docker, no CDN, no cloud account, no telemetry.

> **Mark VII** is the biggest release yet: agent workspace, knowledge base, memory vault,
> automations, artifacts, model comparison, command palette, deep links, approval gates, a native
> Windows desktop shell and a full `/api/v1` agent API. See [CHANGELOG.md](CHANGELOG.md).

---

## 📸 Screenshots

| Command Center | Chat with grounded citations |
|---|---|
| ![Command Center](docs/screenshots/command-center.png) | ![Chat with RAG citations](docs/screenshots/chat-rag-citations.png) |

| Tool trace after an approval | Approval gate for risky tools |
|---|---|
| ![Chat after an approved tool run](docs/screenshots/chat-after-approval.png) | ![Approval gate](docs/screenshots/approval-gate.png) |

| Compare models side by side | Agent workspace + builder |
|---|---|
| ![Compare models](docs/screenshots/compare-models.png) | ![Agent workspace](docs/screenshots/agent-workspace.png) |

| Knowledge base | Memory Vault |
|---|---|
| ![Knowledge base](docs/screenshots/knowledge-base.png) | ![Memory Vault](docs/screenshots/memory-vault.png) |

| Automations | Artifacts |
|---|---|
| ![Automations](docs/screenshots/automations.png) | ![Artifacts](docs/screenshots/artifacts.png) |

| Settings, tools & health | Command palette (Ctrl+K) |
|---|---|
| ![Settings](docs/screenshots/settings-tools-health.png) | ![Command palette](docs/screenshots/command-palette.png) |

| Agent builder | Artifact preview |
|---|---|
| ![Agent builder](docs/screenshots/agent-builder.png) | ![Artifact preview](docs/screenshots/artifact-preview.png) |

| Mobile chat | Auth lock screen |
|---|---|
| ![Mobile chat](docs/screenshots/mobile-chat.png) | ![Lock screen](docs/screenshots/auth-lock-screen.png) |

The full gallery (30 captures: tablet, mobile drawers, provider setup, probe, task builder,
home metrics, …) lives in [`docs/screenshots/`](docs/screenshots/README.md).

---

## ✨ What Mark VII can do

### 🛰 Command Center
A live greeting, animated reactor core, quick-action chips, a six-card metrics grid
(conversations, memories, knowledge docs, automations, agents & tools, models ready),
recent conversations, system status (providers, scheduler, tool runtime, vault, index,
guardrails) and the agents on duty — all clickable.

### 💬 Conversations that show their work
- **Streaming SSE** with 14 typed events (`run.started` → … → `assistant.completed` → `done`).
- **Agents** with their own system prompt, tool belt and temperature.
- **Grounded RAG**: automatic retrieval from your knowledge base with `[K1]`-style citations and
  a Sources panel; retrieved memories appear as chips.
- **Tool activity**: every tool call is a collapsible trace (arguments, status, duration, result
  preview) stored with the message and restored after reload.
- **Approval gates**: in Ask mode, medium/high-risk tools pause the run and show a risk-badged
  card — *Deny*, *Allow once*, *Always allow this tool* — with auto-approve available per message.
- **Compare mode**: send one prompt to up to four models in parallel and compare answers,
  latency and token counts side by side.
- **Run configuration panel**: agent, model, tools/memory/knowledge toggles, approval mode and
  conversation metadata in one place.
- **History**: search, pin, rename, delete, Markdown/JSON export, shareable deep links
  (`#/chat/<session_id>`), plus **Ctrl+K** command palette over everything.

### 🧠 Agent Workspace
Seven built-in specialists plus a full **agent builder**: name, tagline, system prompt, icon
picker, accent colour, temperature and tool belt (`*` or an explicit allow-list). Custom agents
live in SQLite and appear everywhere a built-in does.

### 📚 Knowledge Base
Drop or paste Markdown, text, HTML, JSON or code. One file opens a preview; several files are
indexed in bulk. Documents are cleaned, chunked (1,100-char windows, 160-char overlap), indexed
with BM25 and searchable with instant filtering. JARVIS cites the exact chunk it used.

### 🧳 Memory Vault
Facts, preferences, projects, people, goals and notes — pinned first, searchable, filterable,
editable. JARVIS recalls pinned + relevant memories automatically, offers `save_memory` /
`list_memories` tools, and deterministically captures explicit commands like *"Remember that…"*,
*"Don't forget…"* or *"Note that…"* before the model even runs.

### ⏰ Automations
Schedule any prompt + agent: **one-shot** (date-time), **interval** (every N minutes) or
**daily** (HH:MM), with next-run computation, pause/resume, *Run now*, templates, last status and
a conversation per run. The scheduler runs in the backend when `JARVIS_SCHEDULER` is on (default).

### 📦 Artifacts
Everything JARVIS writes through `workspace_write`, `run_python` or tools lands in the local
workspace: browse it as a gallery, preview Markdown/JSON/code, copy, download or delete. Path
traversal is refused; artifacts never leave your machine unless you export them.

### ⚙️ Settings & diagnostics
Provider presets (NVIDIA API, Google Gemini, Ollama, LM Studio, OpenRouter, custom endpoint),
editable provider rows with redacted keys, **Probe model** round-trip test, tool catalog with
risk badges, live system health (core, SQLite, routing, scheduler, event bus, guardrails),
data counters, Markdown/JSON export and the full API surface.

### 🔐 Security by construction
- Loopback-only bind; non-loopback `--host` is refused.
- `LocalSecurityMiddleware`: loopback peers only, local `Host`/`Origin` allow-list, per-peer rate
  and concurrency limits.
- Bearer token (`JARVIS_CLIENT_TOKEN`) required unless `JARVIS_DEV=1`; the cockpit shows a lock
  screen and keeps the token in `sessionStorage`.
- Risk-tiered tools, JSON-schema argument validation, deny-by-default approvals, a 5-step agent
  budget and sanitised upstream errors.
- SSRF-guarded `web_fetch` / `web_search`; path-confined workspace; `calculator` without `eval`;
  `run_python` in a fresh temp dir with a reduced environment and a 10 s timeout.

### 📱 Works everywhere
Responsive layout with a mobile rail drawer, conversation drawer (≤ 920 px), run-panel overlay
(≤ 1320 px) with a blurred backdrop, and a tablet layout — verified in headless Chrome at
1440×920, 1120×820 and 390×844.

### 🖥 It's a real desktop app

JARVIS ships as a downloadable Windows app, not just a web page:

| Download (release assets) | What it is |
|---|---|
| **`JARVIS-Setup-2.0.0.exe`** | Native Windows installer — installs per-user (no admin), creates Start Menu + Desktop shortcuts and an uninstall entry, optionally launches JARVIS. Flags: `--silent`, `--dir PATH`, `--no-launch`. |
| **`JARVIS-Portable-2.0.0.zip`** | Unzip anywhere and run `JARVIS.exe` — nothing is written outside your user data folder. |

What happens when you launch `JARVIS.exe`:

1. The backend starts on loopback (`127.0.0.1`, loopback-only is enforced) with a **per-run
   bearer token** generated at launch; data lives in `%LOCALAPPDATA%\JARVIS`.
2. The Mark VII cockpit opens in a **chromeless native app window** (Edge/Chrome `--app` mode with
   its own profile, reactor icon and 1440×940 window) — no tabs, no address bar.
3. The window receives the one-time token via `#token=…`, unlocks itself, scrubs the token from
   the URL and keeps it in `sessionStorage` for that session only. Closing the window closes JARVIS.

The same experience from source: `python -m jarvis --app` (app window), `--open-browser` (normal
tab), `--no-browser` (headless server). No PySide6 required.

**Build it yourself** (Windows): `pip install -e ".[build]"` then `python scripts/build_installer.py`
— it runs PyInstaller on `jarvis_app.spec` (icon in `packaging/jarvis.ico`) and compiles the C#
installer with the built-in .NET `csc.exe`. `dist/` is generated, never committed.

The optional legacy **PySide6 shell** (`python -m jarvis.desktop`, or `JARVIS.exe --desktop`) still
adds voice (push-to-talk + speak replies), vision (see-screen attachments), allow-listed Windows
skills and MCP servers over stdio.

---

## 🚀 Quick start

**Requirements:** Python 3.11+ (verified on 3.13) · no database or API key needed to boot.

```powershell
git clone https://github.com/sbdhkfl/JARVIS.git
cd JARVIS
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# Run the cockpit in development mode (no bearer auth, loopback only)
$env:JARVIS_DEV = "1"
cd backend
..\.venv\Scripts\python.exe -m jarvis --port 8765
# → open http://127.0.0.1:8765

# Or launch it as a desktop app window (Edge/Chrome app mode, auto-unlocks with a per-run token):
..\.venv\Scripts\python.exe -m jarvis --app --port 8765
```

On macOS / Linux the same commands work with `.venv/bin/python`. On Windows you can also grab
`JARVIS-Setup-2.0.0.exe` or `JARVIS-Portable-2.0.0.zip` from the
[releases page](https://github.com/sbdhkfl/JARVIS/releases/tag/v2.0.0) and skip Python entirely.

### Production mode (bearer token)

```powershell
$env:JARVIS_CLIENT_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
cd backend
..\.venv\Scripts\python.exe -m jarvis --port 8765
```

Open the cockpit, paste the token into the **Session locked** card, and you're in. The token is
kept in `sessionStorage` for that tab only.

### First 60 seconds

1. **Settings → Add your first provider.** Pick a preset (Ollama, LM Studio, NVIDIA, Gemini,
   OpenRouter or *Custom endpoint*), fill in the base URL / API key / models and **Save
   providers**. Click **Probe model** to confirm the round trip.
2. **Command Center → Ask JARVIS** (or press **Ctrl+K** and type a command).
3. Try these:
   - *"Summarise the key points from my knowledge base."* — add a doc in **Knowledge** first.
   - *"What do you remember about me?"* — after telling it *"Remember that I prefer concise,
     technical answers."*
   - *"Use Python to compute the sum of 1 to 100 and show me the result."* — approve the tool
     call when the card appears.
   - *"Write a project brief to reports/brief.md and summarise what's inside."* — then open
     **Artifacts**.
4. **Automations → New task** → pick the *Morning briefing* template and press *Run now*.

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `JARVIS_CLIENT_TOKEN` | — | Bearer token (≥ 32 chars) required unless `JARVIS_DEV=1` |
| `JARVIS_DEV` | `0` | `1` disables bearer auth for local development (still loopback only) |
| `JARVIS_PROVIDERS` | — | JSON array of providers (alternative to the Settings screen) |
| `JARVIS_DEFAULT_MODEL` | — | Default model (`provider/model` or unambiguous bare name) |
| `JARVIS_PROVIDERS_FILE` | `<data>/providers.json` | Provider rows saved from the cockpit |
| `JARVIS_DB_FILE` | `<data>/jarvis.db` | SQLite database |
| `JARVIS_DATA_DIR` | `%LOCALAPPDATA%\JARVIS\data` (or `~/.jarvis/data`) | Base data directory |
| `JARVIS_WORKSPACE_DIR` | `<data>/workspace` | Artifacts workspace root |
| `JARVIS_SCHEDULER` | `1` | Set `0` to disable the background task scheduler |
| `JARVIS_SEARXNG_URL` | — | Use a SearXNG JSON endpoint for `web_search` (falls back to DuckDuckGo HTML) |
| `JARVIS_TOOL_APPROVAL_TIMEOUT` | `180` | Seconds an approval request waits before timing out (deny) |
| `JARVIS_REQUEST_TIMEOUT` | `60` | Upstream provider request timeout (seconds) |
| `JARVIS_RATE_LIMIT_PER_MINUTE` | `120` | Per-peer request budget |
| `JARVIS_MAX_CONCURRENT_REQUESTS` | `20` | Per-peer concurrency cap |
| `JARVIS_RETENTION_SWEEP_HOURS` / `JARVIS_RETENTION_RUNS_DAYS` / `JARVIS_RETENTION_MESSAGES_DAYS` / `JARVIS_RETENTION_SESSIONS_DAYS` | `24` / `30` / `180` / `90` | Eviction of old runs, messages and empty sessions (memories, knowledge, agents, tasks and artifacts are never swept) |

### Provider setup

| Preset | Type | Base URL | Notes |
|---|---|---|---|
| NVIDIA API | `openai_compatible` | `https://integrate.api.nvidia.com/v1` | API key `nvapi-…` |
| Google Gemini | `gemini` | `https://generativelanguage.googleapis.com/v1beta` | Native API, e.g. `gemini-2.5-flash` |
| Ollama (local) | `openai_compatible` | `http://localhost:11434/v1` | No key needed |
| LM Studio (local) | `openai_compatible` | `http://localhost:1234/v1` | No key needed |
| OpenRouter | `openai_compatible` | `https://openrouter.ai/api/v1` | API key `sk-or-…` |
| Custom endpoint | `openai_compatible` | any | vLLM, llama.cpp server, an OpenAI-compatible gateway… |

Prefer environment configuration? Set
`JARVIS_PROVIDERS='[{"name":"ollama","base_url":"http://localhost:11434/v1","models":["llama3.2"]}]'`.
Provider URLs may not embed credentials, query strings or fragments; keys are never returned by
the API.

---

## 🧩 Architecture at a glance

```
backend/jarvis/
  api.py          FastAPI app: legacy routes + /api/v1 (assistant SSE, approvals, agents,
                  memories, knowledge, tasks, workspace artifacts, export, probe, stats)
  assistant.py    Agentic orchestrator: memory capture → RAG → stream loop → tools → approvals
  tools.py        11 tools with JSON-schema args, risk tiers, SSRF/path guards, run_python
  agents.py       7 built-in specialists + custom agent CRUD
  knowledge.py    Tokenizer, paragraph-aware chunker, BM25 ranker
  automation.py   TaskScheduler, schedule validation, next-run computation
  export.py       Markdown / JSON exports
  storage.py      SQLite (schema v2): sessions, messages(+metadata), runs, events,
                  memories, knowledge docs/chunks, custom agents, scheduled tasks
  providers/      OpenAI-compatible + native Gemini adapters, provider settings store
  security.py     Loopback middleware, Host/Origin checks, rate limits, WS tickets
  web/index.html  Self-contained Mark VII cockpit (inline CSS + JS + SVG sprite, ~324 KB)
  desktop/        Native PySide6 Windows shell: voice, vision, skills, MCP servers
```

The request flow for an agentic chat run and the cockpit's internal design are documented in
[`docs/architecture/mark-vii.md`](docs/architecture/mark-vii.md). The wire contract (43 `/api/v1`
routes, 14 SSE events, schemas, limits) is in [`docs/api/v1.md`](docs/api/v1.md).

### API in one glance

| Area | Routes |
|---|---|
| Chat & runs | `POST /api/v1/assistant/chat` (SSE or JSON), `POST /api/v1/assistant/cancel/{run_id}`, `POST /api/v1/approvals/{id}`, `POST /api/v1/runs` (+ `{id}`, `/events`, `/cancel`) |
| Conversations | `GET/POST /api/v1/conversations`, `GET/PATCH/DELETE /api/v1/conversations/{id}` |
| Agents | `GET/POST /api/v1/agents`, `PUT/DELETE /api/v1/agents/{id}` |
| Memory | `GET/POST /api/v1/memories`, `PATCH/DELETE /api/v1/memories/{id}`, `DELETE /api/v1/memories` |
| Knowledge | `GET/POST /api/v1/knowledge`, `DELETE /api/v1/knowledge/{id}` |
| Automations | `GET/POST /api/v1/tasks`, `PATCH/DELETE /api/v1/tasks/{id}`, `POST /api/v1/tasks/{id}/run` |
| Artifacts | `GET /api/v1/workspace`, `GET/DELETE /api/v1/workspace/file?path=` |
| Providers & system | `GET /api/v1/health`, `/stats`, `/tools`, `/providers`, `/models`, `GET/PUT /api/v1/provider-settings`, `POST /api/v1/probe`, `GET /api/v1/export` |

```bash
# Grounded streaming chat (SSE) — replace with your provider/model
curl -N http://127.0.0.1:8765/api/v1/assistant/chat \
  -H "Authorization: Bearer $JARVIS_CLIENT_TOKEN" -H "Content-Type: application/json" \
  -d '{"message":"What do you remember about me?","model_id":"cloud/jarvis-mini"}'
```

Every SSE event has a typed name (`run.started`, `memory.saved`, `message.created`,
`assistant.started`, `assistant.delta`, `assistant.reset`, `tool.started`,
`tool.approval_required`, `tool.approval_resolved`, `tool.completed`, `assistant.completed`,
`assistant.cancelled`, `assistant.failed`, `done`). Full reference: [`docs/api/v1.md`](docs/api/v1.md).

---

## 🏆 How Mark VII compares

We studied 17 popular open-source AI assistant / agent projects and benchmarked Mark VII against
the ten most-starred direct peers (**AutoGPT, Dify, Open WebUI, OpenHands, LobeChat, GPT4All,
AnythingLLM, Open Interpreter, CrewAI, Cherry Studio**), adopting their best ideas:

- **AnythingLLM / Letta** → Memory Vault with categories and pinned facts; model presets.
- **Dify** → citation-first RAG and side-by-side model comparison.
- **OpenHands / Open Interpreter** → visible tool trajectory, approval before risky actions and a
  local Python tool.
- **CrewAI / Cherry Studio** → role-based specialists, custom agents with their own tool
  permissions, and provider presets with a probe.
- **LibreChat** → automations, artifacts and approval-gated tool calls.
- **AutoGPT** → scheduled routines with a conversation per run.
- **Open WebUI** → a self-hosted, offline-capable, beautiful chat workspace.

**Where Mark VII leads:** zero-build single-file cockpit, single-process local-first footprint,
risk-tiered approval gate with a 14-event SSE grammar, first-class compare mode, Ctrl+K command
palette, deep links, and a hardened loopback security posture.

**Where peers lead:** multi-user hosting/RBAC, visual workflow builders and integrations, MCP in
the main UI, browser voice, plugin marketplaces, artifact versioning, native mobile apps.

Read the full analysis, capability matrix and roadmap in [`docs/BENCHMARK.md`](docs/BENCHMARK.md).

---

## 🧪 Tests & quality gates

```powershell
# From the repository root
python -m pytest                 # 344 tests (unit, API, SSE, scheduler, security, UI contract, app mode)
ruff check backend               # lint
mypy backend/jarvis              # type check (36 source files)
```

- **344 tests passing** on Python 3.11–3.13 (CI matrix: Ubuntu, macOS, Windows).
- `ruff` clean · `mypy` clean.
- **UI verified** with a dependency-free headless-Chrome driver: 30 screenshots across desktop,
  tablet and mobile viewports, live SSE streaming, approval flow, compare mode, auth lock/unlock,
  probe — **zero console errors**.
- CI also runs `pip-audit`, `gitleaks`, the documentation check and the full test matrix
  (`.github/workflows/ci.yml`).

Verification evidence for this release: [`docs/qa/V2_TEST_REPORT.md`](docs/qa/V2_TEST_REPORT.md).

---

## 📁 Repository layout

```
JARVIS/
├── backend/
│   ├── jarvis/              # backend package (see architecture above)
│   └── tests/               # 344 pytest tests
├── docs/
│   ├── api/v1.md            # API contract (v2.0.0)
│   ├── architecture/        # module boundaries, agent protocol, data model, Mark VII deep dive
│   ├── decisions/           # ADRs
│   ├── qa/                  # QA & verification reports
│   ├── BENCHMARK.md         # comparison against the 10 most popular peer projects
│   └── screenshots/         # 30 cockpit captures + gallery index
├── scripts/                 # installer/portable builder, icon generation, entry points
├── desktop helpers & specs  # jarvis.spec, jarvis_app.spec, jarvis_installer.spec
├── CHANGELOG.md · README.md · ARCHITECTURE.md · SECURITY_REVIEW.md · KNOWN_ISSUES.md
└── .github/workflows/ci.yml # lint, type check, tests (3 OS × 3 Python), security, docs
```

---

## 🗺 Roadmap

| Next | What |
|---|---|
| MCP in the web core | Surface the desktop shell's MCP registry and list server tools in the catalog |
| Browser voice | Push-to-talk and spoken replies in the cockpit via the Web Speech API |
| Hybrid retrieval | Optional embedding index alongside the zero-dependency BM25 baseline |
| Artifact versioning | Snapshot history for every workspace write |
| Event-triggered automations | File-change / webhook triggers alongside once/interval/daily |
| Sub-agents | Bounded read-only helper runs spawned from the orchestrator |

---

## 📚 Documentation

- [CHANGELOG.md](CHANGELOG.md) — what shipped in v2.0.0 (Mark VII) and v1.0.0
- [docs/BENCHMARK.md](docs/BENCHMARK.md) — peer research, capability matrix, gaps & roadmap
- [docs/api/v1.md](docs/api/v1.md) — API contract
- [docs/architecture/mark-vii.md](docs/architecture/mark-vii.md) — Mark VII internals
- [docs/architecture/README.md](docs/architecture/README.md) — module boundaries & trust model
- [ARCHITECTURE.md](ARCHITECTURE.md) — system overview
- [SECURITY_REVIEW.md](SECURITY_REVIEW.md) and [docs/architecture/security.md](docs/architecture/security.md) — security posture
- [KNOWN_ISSUES.md](KNOWN_ISSUES.md) — known limitations
- [docs/qa/](docs/qa/) — QA reports, including [V2_TEST_REPORT.md](docs/qa/V2_TEST_REPORT.md)
- [docs/screenshots/](docs/screenshots/README.md) — full screenshot gallery

---

## 🛠 Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `JARVIS_CLIENT_TOKEN is required` on startup | Production mode without a token | Set `JARVIS_CLIENT_TOKEN` (≥ 32 chars) or `JARVIS_DEV=1` |
| Cockpit shows **Session locked** | Token required | Paste the token into the lock card |
| `no model providers are configured` | No provider rows | Add one in **Settings** or set `JARVIS_PROVIDERS` |
| `model 'x' is not served by any configured provider` | Unknown model | Use `provider/model` or check the model list in Settings |
| Answers ignore your documents | Knowledge not indexed / toggle off | Add docs in **Knowledge**; keep the *Knowledge* pill active |
| "Remember that…" does nothing | Memory toggle off or text < 3 chars | Keep the *Memory* pill active; start with "Remember that …" |
| Tool call never runs | Waiting for approval | Click **Allow once** / **Always allow** on the approval card |
| `database is locked` | Two backends on one DB file | Run a single backend per `JARVIS_DB_FILE` |
| Port 8765 in use | Another process | `--port 8766` or stop the other process |

---

<div align="center">

**JARVIS Mark VII** — built by [sbdhkfl](https://github.com/sbdhkfl) · local-first, approval-gated, insanely good-looking.

</div>
