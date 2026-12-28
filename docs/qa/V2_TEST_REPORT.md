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
| Tests | `python -m pytest` | **339 passed in 55.45 s** (exit 0, Hypothesis 6.179.0 installed so the property tests run); **344 passed** after adding the desktop-app tests (§6.1) |
| Cockpit build | `node <cockpit build script>` | `backend/jarvis/web/index.html` written, ~324 KB, combined JS syntax-checked |

`pytest` includes `test_web_ui.py` (single-file cockpit contract: one inline `<script>`, no
external stylesheet/script, one inline data-URI favicon, Mark VII shell markers, all `/api/v1`
routes referenced) and `test_mark_vii.py` (assistant SSE, approvals, memory capture, knowledge
citations, CRUD for agents/memories/knowledge/tasks, export, probe, stats, workspace artifacts).

Non-blocking test noise: the pre-existing `test_phase1_adversarial.py` lifespan tests emit
anyio "attached to a different loop" warnings when the scheduler task group is torn down inside
Starlette's `TestClient` portal. They do not fail tests and existed for the scheduler test
pattern used by the scheduler suite.

### 2.1 CI follow-up fixes (2026-12-28)

The first GitHub Actions run on the release commit (`52197226269`) failed on Linux/macOS and
in the lint job. All three causes were pre-existing cross-platform issues that the local Windows
environment could not see; they are fixed in the release:

| CI failure | Root cause | Fix |
|---|---|---|
| `Lint & Type Check` (ubuntu, Python 3.12): `desktop/skills.py: Module has no attribute "windll" / "WINFUNCTYPE"` | `ctypes.windll` / `ctypes.WINFUNCTYPE` exist only on Windows; the desktop skills module referenced them directly | `_user32()` and `_enum_windows()` now resolve both via `getattr` and raise a clear `RuntimeError` on other platforms (behaviour on Windows is unchanged) |
| All 9 `Test` jobs: `TypeError: text() got an unexpected keyword argument 'max_length'` while collecting `test_phase1_adversarial.py` | The property-test strategy passed `max_length=` instead of Hypothesis' `max_size=`; the file is skipped when Hypothesis is absent, so local dev runs never saw it | Corrected to `max_size=1000` |
| `test_routing_respects_capability_constraints` / `test_ambiguous_model_with_capability_filter` failing once Hypothesis ran | The property tests had never executed: they asserted a duplicate-name `ValueError` on every provider (impossible for the first), constructed `Capability` without its required `evidence`, generated model ids containing `/` (which the routing grammar reserves for `provider/model`), and assumed the qualified reference always resolves even when the chosen provider lacks the required capability | Draw hygiene via `hypothesis.assume` (unique provider names), direct `supported is True` checks, model ids for bare-name routing exclude `/` and surrounding whitespace, qualified reference checked against the chosen provider's capabilities |

Verified locally with Hypothesis 6.179.0: the 26 adversarial tests pass and the full suite
reports **339 passed**, matching the 339 tests collected in CI (`python -m pytest`). The desktop-app
tests added in §6.1 bring the local suite to **344 passed** (`ruff` clean, `mypy` clean).

A second CI run (`52198470187`) went green for lint/type-check, docs, security and all three
Windows test jobs, and surfaced one remaining cross-platform issue on Ubuntu and macOS:

| CI failure | Root cause | Fix |
|---|---|---|
| 3 failures in `test_skills.py` on ubuntu/macOS: expected `'Permission denied'`, `'only http(s)'`, `'not allowed'`, got `'ERROR: desktop.X is only available on Windows.'` | `SkillManager.execute` rejected every `desktop.*` skill on non-Windows before consulting the approval callback or validating arguments, so the safety tests (approval denial, URL scheme check, allow-list, key allow-list) could not pass on other platforms | The blanket platform gate was removed from `execute()`. Windows-only steps (`list_windows`, `focus_window`, `type_text`, `press_keys`) now validate arguments and approvals first and only then report the platform limitation; `open_url` and `open_app` work cross-platform (`webbrowser` / `os.startfile`). Verified locally by simulating `sys.platform = "linux"` against the three scenarios |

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

## 6.1 Desktop app (JARVIS.exe, installer, `--app` mode)

The packaged app is the Mark VII cockpit in a native window, not a web page: the frozen entry
point starts the local server with a per-run bearer token and opens
`http://127.0.0.1:<port>/#token=<token>` in a chromeless Edge/Chrome app window (`--app`,
dedicated `browser-profile`, `--window-size=1440,940`). The cockpit consumes the token before its
first API call, keeps it in `sessionStorage` and scrubs it from the URL.

| Check | Result |
|---|---|
| `python scripts/build_installer.py` (PyInstaller 6.22.3, Python 3.13, `.NET csc.exe`) | `dist/JARVIS/JARVIS.exe` (842 files, 82.3 MB), `dist/JARVIS-Portable-2.0.0.zip` (41.2 MB), `dist/JARVIS-Setup-2.0.0.exe` (41.3 MB) |
| EXE icon + version resource | reactor icon 16–256 px (`packaging/jarvis.ico`); `FileDescription` "JARVIS Mark VII - local-first AI cockpit", `FileVersion` 2.0.0, `ProductName` JARVIS |
| `JARVIS.exe --port 8790 --no-browser` (isolated data dir) | `/health` → `{"status":"ok","version":"2.0.0"}`; `/` → 332,741 bytes with `MARK VII` and `consumeLaunchToken`; `/api/v1/tools` → 11 tools |
| `JARVIS.exe --port 8791` (default launch, no `JARVIS_DEV`) | Edge app window spawned with `--app=http://127.0.0.1:8791/#token=<43-char token>`, `--user-data-dir=…/browser-profile`, `--window-size=1440,940`; the app window requested `GET /` → 200; `/api/v1/stats` with the launch token → 200, without → 401; closing/killing the window ended the server |
| `JARVIS-Setup-2.0.0.exe --silent --dir <tmp> --no-launch --no-registry --no-desktop-shortcut --no-start-menu-shortcut` | exit 0; 843 files (82.3 MB) installed; installed `JARVIS.exe --port 8792 --no-browser` → `/health` ok v2.0.0, cockpit serves `MARK VII` |
| Headless Chrome launch-token handoff (`check-token-url.mjs`, auth-enabled instance) | first load unlocked (no lock screen), `location.hash` scrubbed to `#/home`, token absent from the address bar, `sessionStorage` holds it, `/api/v1/stats` → 200; reload keeps the session; a clean tab without the token still shows the lock screen; zero console errors |
| `python -m jarvis --app --port 9124` (source mode) | entrypoint tests: generates an ephemeral token, requests the app window, respects `JARVIS_DEV=1` / `JARVIS_CLIENT_TOKEN`; `--open-browser` stays a regular tab; `--app --no-browser` opens nothing |
| Release assets | `JARVIS-Setup-2.0.0.exe` and `JARVIS-Portable-2.0.0.zip` attached to the `v2.0.0` GitHub release |

## 7. Release decision

All required gates pass: lint, type check, 344 tests (including the Hypothesis property tests),
cockpit build, headless UI verification, API smoke checks and the desktop app build/install/launch
checks. The release is approved as **v2.0.0 (Mark VII)**.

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
