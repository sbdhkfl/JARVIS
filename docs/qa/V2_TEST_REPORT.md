# JARVIS v2.0.0 (Mark VII) — Verification Report

**Date:** 2026-12-27/28 · **Version under test:** `2.0.0` · **Commit:** release `v2.0.0`

This report records the automated and visual verification performed for the Mark VII release.

## 1. Environment

| Component | Version |
|---|---|
| OS | Windows 11 (amd64) |
| Python | 3.13.14 |
| Node.js | 24.21 (used only for the offline cockpit build script and the headless test driver) |
| Browser | Google Chrome (headless, CDP) |
| Backend | `python -m jarvis --port 8765 --no-browser` with `JARVIS_DEV=1`, demo data dir |
| Model provider | Local mock OpenAI-compatible server on `127.0.0.1:4141` (3 model ids, streaming SSE) |

## 2. Static gates

| Gate | Command | Result |
|---|---|---|
| Lint | `python -m ruff check backend` | **All checks passed!** (exit 0) |
| Type check | `mypy backend/jarvis` | **Success: no issues found in 36 source files** (exit 0) |
| Tests | `python -m pytest` | **337 passed in 53.54 s** (exit 0) |
| Cockpit build | `node <cockpit build script>` | `backend/jarvis/web/index.html` written, ~324 KB, combined JS syntax-checked |

`pytest` includes `test_web_ui.py` (single-file cockpit contract: one inline `<script>`, no
external stylesheet/script, one inline data-URI favicon, Mark VII shell markers, all `/api/v1`
routes referenced) and `test_mark_vii.py` (assistant SSE, approvals, memory capture, knowledge
citations, CRUD for agents/memories/knowledge/tasks, export, probe, stats, workspace artifacts).

Non-blocking test noise: the pre-existing `test_phase1_adversarial.py` lifespan tests emit
anyio "attached to a different loop" warnings when the scheduler task group is torn down inside
Starlette's `TestClient` portal. They do not fail tests and existed for the scheduler test
pattern used by the scheduler suite.

## 3. Cockpit build

- Source parts: `shell.html` + `style.css` + `app.js` + `part2b.js` + `part3.js` + `part4.js`.
- Output: a single self-contained HTML file; no external requests besides `/api/v1` calls.
- Verified contract assertions in `tests/test_web_ui.py`:
  - exactly one `<script>` and no `<script src>`;
  - no external stylesheet link; the only `<link>` is a `data:image/svg+xml` favicon;
  - page title `JARVIS · Mark VII Cockpit`, shell markers for all eight views;
  - API references: `/api/v1/assistant/chat`, `/api/v1/approvals/`, `/api/v1/agents`,
    `/api/v1/knowledge`, `/api/v1/memories`, `/api/v1/tasks`, `/api/v1/workspace`,
    `/api/v1/export`, `/api/v1/probe`.

## 4. Seeded demo profile

Seeded entirely through the public HTTP API against the live backend:

| Item | Count | Details |
|---|---|---|
| Providers | 2 | `cloud` (api key saved, models `jarvis-mini`, `jarvis-pro`), `local-lab` (`jarvis-omni`) |
| Models | 3 | all routed through the mock LLM |
| Memories | 8 | fact, preference, project, person, goal, note; 3 pinned |
| Knowledge | 4 docs / 5 chunks | Markdown architecture notes, RAG design, security baseline, NIGHTHAWK OS build notes |
| Agents | 9 | 7 built-in + 2 custom (Security Auditor, Release Scribe) |
| Tasks | 4 | once, interval ×2, daily (one paused) |
| Artifacts | 4 | `reports/mark-vii-brief.md`, `scripts/folder_watch.py`, `notes/launch-checklist.md`, `data/benchmark-scores.json` |
| Conversations | 6 (2 pinned) | knowledge summary (4 sources), project brief (tool call + artifact, 4 sources), memory recall, research, code, week plan — 12 messages |

`GET /api/v1/stats` after seeding returned
`{"conversations":6,"messages":12,"memories":8,"documents":4,"chunks":5,"tasks":4,"custom_agents":2}`
with `agents: 9`, `tools: 11`, `models: 3`.

## 5. Headless Chrome verification

A dependency-free CDP driver launched headless Chrome against `http://127.0.0.1:8765`, drove
the real UI (clicks, typing, SSE streaming) and captured **30 screenshots** (archived in
[`../screenshots/`](../screenshots/README.md)). **Console errors / page exceptions reported by
the browser: none.**

| Scenario | Result |
|---|---|
| Command Center render, live stats, `SYSTEMS NOMINAL` | ✅ |
| Agents view (9 cards) + agent builder modal open/close | ✅ |
| Knowledge view (4 docs, chunk counts) | ✅ |
| Memory Vault (8 memories, filters) | ✅ |
| Automations (4 tasks, next-run times) + task builder modal | ✅ |
| Artifacts (4 files) + Markdown preview modal | ✅ |
| Deep link `#/chat/<id>` for knowledge conversation — citations `K1…K4`, Sources panel, memory chips | ✅ |
| Deep link `#/chat/<id>` for tool conversation — collapsible tool trace with arguments and result preview | ✅ |
| Command palette open, filter, close | ✅ |
| Settings: provider rows, probe round trip (`ok`, latency, reply), tool catalog (11), system health (ready) | ✅ |
| Live run: composer → send → `tool.approval_required` card → *Allow* → exit code 0, stdout `5050` → final answer with trace + sources | ✅ |
| Compare mode: configure two models → parallel answer cards with latency/token counts → return | ✅ |
| Mobile 390×844: Command Center, chat thread, conversations drawer overlay, run-panel overlay | ✅ |
| Tablet 1120×820: chat layout, run panel overlay with blurred backdrop | ✅ |
| Auth: token-protected backend on a second port → lock screen → enter token → unlocked cockpit | ✅ |

Screenshots selected for the README are embedded there; all 30 are indexed in
[`../screenshots/README.md`](../screenshots/README.md).

## 6. API smoke checks (curl)

| Check | Result |
|---|---|
| `GET /api/v1/health` | `{"status":"ok","version":"2.0.0","ready":true,…}` after provider setup |
| `GET /api/v1/workspace` | 4 items with `path`, `kind`, `size`, `modified_at` |
| `GET /api/v1/workspace/file?path=../jarvis.db` | `400 invalid_request` (traversal blocked) |
| `GET /api/v1/export?format=markdown&conversation_id=…` | `200`, `content-disposition: attachment` |
| `POST /api/v1/probe` | `{"ok":true,…,"latency_ms":…,"reply":"OK"}` |
| Auth-enabled instance: `GET /api/v1/stats` without token | `401 unauthorized`; with bearer token `200` |

## 7. Release decision

All required gates pass: lint, type check, 337 tests, cockpit build, headless UI verification,
API smoke checks. The release is approved as **v2.0.0 (Mark VII)**.

### Known non-blocking observations

- While a tool approval is pending, the assistant bubble shows a typing indicator (no separate
  "waiting for approval" caption); the approval card below the thread carries the full context.
- The workspace artifact listing walks the workspace directory recursively with a 300-file cap
  and does not hide dot-files (consistent with the API contract).
- `run_python` is isolated by working directory, interpreter flags (`-I`), reduced environment
  and timeout, not by an OS sandbox; the high-risk approval gate is the primary control.
- Live calls against real vendor APIs (NVIDIA / Gemini / Ollama) were not exercised in this
  environment; the provider adapters are covered by mock-transport tests and the local
  OpenAI-compatible stub.
