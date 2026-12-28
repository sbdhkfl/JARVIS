# Mark VII (v2.0.0) — Architecture Deep Dive

This document describes the modules added for JARVIS **Mark VII** on top of the v1 core
(provider registry, durable runs API, capability routing, Windows desktop shell). It is the
companion to [`README.md`](README.md) (module boundaries) and [`../api/v1.md`](../api/v1.md)
(wire contract).

## 1. Module map

```
backend/jarvis/
  api.py            FastAPI app factory: legacy routes + /api/v1, SSE streams, approvals,
                    workspace artifacts, export, probe, stats          (1433 lines)
  assistant.py      AssistantOrchestrator: agentic chat loop, SSE event generator, memory
                    capture, RAG context, tool loop, approvals, cancellation   (966 lines)
  tools.py          ToolRegistry + 11 tool specs/handlers (datetime, calculator, web_search,
                    web_fetch, knowledge_search, memories, workspace, run_python) (865 lines)
  agents.py         7 built-in AgentProfiles + custom-agent CRUD + validation   (312 lines)
  knowledge.py      Tokenizer, paragraph-aware chunker, BM25 index & ranking    (176 lines)
  automation.py     TaskScheduler, validate_schedule, compute_next_run          (275 lines)
  export.py         Markdown / JSON workspace export                           (155 lines)
  storage.py        SQLite (schema v2): sessions, messages(+metadata), runs, events,
                    idempotency, memories, knowledge docs/chunks, custom agents, tasks (862 lines)
  web/index.html    Self-contained Mark VII cockpit (single file, built offline)  (~324 KB)
  desktop/          Native PySide6 Windows shell (v1) + voice, vision, skills, MCP
```

Cohesion rules: `api.py` owns transport only; `assistant.py` owns orchestration and never talks
HTTP; tools are pure async functions receiving a `ToolContext`; storage is the only module with
SQL.

## 2. Request lifecycle — `POST /api/v1/assistant/chat`

```
client ──POST /api/v1/assistant/chat──▶ api.v1_assistant_chat
                                           │  (stream=true → StreamingResponse text/event-stream)
                                           ▼
                                  AssistantOrchestrator.stream(req)
   1. resolve agent (built-in/custom) + route model (provider/model)
   2. load/create conversation (SQLite), build history window
        MAX_HISTORY_MESSAGES = 20, MAX_HISTORY_CHARS = 24 000
   3. deterministic memory capture: "Remember that…" → memory.saved
   4. context assembly
        • BM25 retrieval over knowledge chunks → top 4 passages → [K1]…[K4]
        • memory context: pinned (≤8) + BM25-ranked others (≤6) → ≤10 entries
        • system prompt = agent.system_prompt + current time + tool contract + contexts
          (bounded by MAX_SYSTEM_CHARS = 30 000)
   5. persist user message (message.created) + optional image metadata
   6. agent loop (≤ MAX_AGENT_STEPS = 5 iterations)
        stream provider deltas → assistant.delta
        if the model emits a tool call JSON instead of prose:
           assistant.reset → validate tool + JSON-schema arguments
           risk tier check → approval gate (ask mode) → tool.started
           run tool (timeout 30 s, result ≤ 6 000 chars) → tool.completed
           feed "TOOL RESULT for <name> (ok=…)" back as a user message
        else finish with prose
   7. persist assistant message + metadata {provider_id, model_id, usage, sources, memories,
        tool_trace, agent_id, duration_ms}; auto-title new conversations
   8. emit assistant.completed → done
```

Cancellation: `POST /api/v1/assistant/cancel/{run_id}` sets the run's cancel flag; the loop
raises `_Cancelled` at the next checkpoint, stores the partial text (if any) and emits
`assistant.cancelled` + `done`. Errors are sanitised into `assistant.failed`
(`status_code`, `error {code, message, retryable}`) and always followed by `done`.

Tool-call protocol: the model is instructed to reply **only** with a JSON object
`{"tool": "<name>", "arguments": {…}}` (optionally inside a ```json fence) when it needs a tool.
The parser accepts a fenced or bare object, rejects unknown tool names and schema violations, and
feeds the error back to the model as a failed `TOOL RESULT` so it can recover.

## 3. Tool runtime and approvals

- `ToolSpec(name, description, parameters, risk, icon, handler)`; `parameters` is a JSON Schema
  object exposed through `GET /api/v1/tools` and embedded in the system prompt for the agent's
  allowed tool belt (`["*"]` or explicit names).
- Risk tiers: `low` (datetime, calculator, search, fetch, knowledge search, list memories,
  workspace list/read), `medium` (save memory, workspace write), `high` (run_python).
- `ApprovalManager` (inside `assistant.py`): in `ask` mode any tool whose risk is ≥ medium blocks
  the run and emits `tool.approval_required` with `approval_id`, exact arguments, risk and
  expiry (`JARVIS_TOOL_APPROVAL_TIMEOUT`, default 180 s). The client answers
  `POST /api/v1/approvals/{id}` with `allow`/`deny` and optional `remember`.
  `remember: true` allows that tool for the rest of the conversation (`_always_allowed`).
  Timeouts resolve as `timed_out` and the tool is denied. `auto` mode skips the gate.
- Guards: `web_fetch` and `web_search` validate every resolved IP against private/loopback/
  link-local ranges on each hop (SSRF); workspace tools resolve and confine paths to
  `JARVIS_WORKSPACE_DIR`; `calculator` uses a safe AST evaluator (no `eval`); `run_python` runs
  `sys.executable -I` in a fresh `TemporaryDirectory` with a reduced environment, 10 s timeout,
  8,000-char source limit and is disabled in frozen builds. It is **not** an OS sandbox — the
  approval gate is the security control.
- Output bounds: tool result truncated to 6,000 chars, tool timeout 30 s, per-run step budget 5.

## 4. Knowledge base (local RAG)

- `chunk_text(text, max_chars=1100, overlap_chars=160, max_chunks=600)`: normalises newlines,
  strips HTML when `format=html`, splits on paragraph boundaries and packs sentences into
  overlapping chunks.
- `rank_items(query, items, limit, min_score)`: BM25 over `tokenize()` output (lowercase words
  ≥ 2 chars, English stop-word filtered, digits kept). The same ranker serves knowledge chunks
  and memory recall.
- Retrieval runs automatically when `use_knowledge=true` and an index exists. The top 4 chunks
  are injected as `[K1]…[K4]` with an instruction to cite inline. `sources` ride on the
  `assistant.completed` event and in the stored message metadata, so the cockpit can render
  citation chips and the Sources panel after a reload.
- The `knowledge_search` tool gives the model explicit, query-driven access to the same index.

## 5. Memory Vault

- Table `memories(memory_id, content, category, pinned, source, created_at, updated_at)`.
  Categories: `fact`, `preference`, `project`, `person`, `goal`, `note`.
- Sources: `manual` (cockpit/API), `chat` (explicit "Remember that…" / "Don't forget…" /
  "Keep in mind…" / "Note that…" command captured deterministically before the model runs), and
  `tool` (`save_memory`).
- Context assembly: pinned memories first (≤ 8), then BM25-ranked non-pinned hits (≤ 6), capped
  at 10. Every memory injected into the prompt is echoed back as `memories` in the answer
  metadata and shown as chips under the message.
- The cockpit Memory Vault supports filter pills, search, pin toggle, add/edit modal, delete and
  clear-all; `list_memories` / `save_memory` let the model manage memories through the same
  approval rules.

## 6. Agents

- `AgentProfile(agent_id, name, tagline, system_prompt, tools, icon, accent, temperature,
  builtin)`.
- Built-ins (immutable): `jarvis`, `researcher`, `coder`, `analyst`, `writer`, `sentinel`,
  `tutor`.
- Custom agents live in `custom_agents`, ids `custom-<12 hex>`; `create_custom_agent` validates
  the tool list against the registry and rejects duplicate names. The cockpit agent builder
  exposes name, tagline, prompt, icon picker (`reactor, search, code, chart, pen, shield,
  graduation, bot, spark, wrench, rocket`), accent colour, temperature slider and tool belt.
- Each conversation stores its `agent_id` and `model_id`; opening a conversation restores both.

## 7. Automations

- `validate_schedule(schedule_type, schedule_at, every_minutes, time_of_day)`:
  - `once` — ISO-8601 `schedule_at` strictly in the future;
  - `interval` — `every_minutes` 1…10080;
  - `daily` — `time_of_day` `HH:MM` (24 h, local time).
- `compute_next_run(...)` returns the next UTC ISO timestamp after a reference time (daily
  rolls to tomorrow when today's time has passed).
- `TaskScheduler` (started in the FastAPI lifespan, enabled by default; `JARVIS_SCHEDULER=0`
  turns it off) polls every `scheduler_interval` seconds (default 20), claims due enabled tasks,
  runs each through `AssistantOrchestrator.complete` with `approval_mode="auto"`, creates a
  conversation per run and records `last_run_at`, `last_status`, `last_result` (≤ 4,000 chars),
  `run_count` and the next `next_run_at`. A task cannot overlap with itself (`is_running` → 409
  on run-now).
- The cockpit task cards show schedule chips, countdown/next-run, last status/result, enable
  toggle, *Run now* and delete; the builder offers once/interval/daily tabs and three templates.

## 8. Artifacts and workspace

- `JARVIS_WORKSPACE_DIR` (default `<data dir>/workspace`) is the only place the assistant writes
  files. `workspace_write` and `run_python` artifacts land here.
- `GET /api/v1/workspace` walks the tree (max 300 files, newest first, extension → `kind`),
  `GET /api/v1/workspace/file?path=` returns text preview (first 256 KB read, 60,000 chars
  returned, `binary`/`truncated` flags), `DELETE` removes a file. Absolute paths and `..` are
  rejected after `resolve()` + `relative_to()` checks, symlink escapes included.
- Cockpit: Artifacts grid, preview modal with Markdown rendering (`.md`), copy, download via
  blob URL, delete.

## 9. Export

`export.py` renders either the whole workspace or one conversation:
- `format=markdown` — transcript with title, agent, model, timestamps and per-message metadata
  (tool trace summary, sources).
- `format=json` — structured dump of conversations (with messages + metadata), memories,
  knowledge documents, tasks and custom agents.

## 10. Mark VII cockpit (web client)

- **Build model:** `style.css` + `shell.html` + `app.js` (+ `part2b.js`, `part3.js`,
  `part4.js`) are concatenated and inlined into a single `backend/jarvis/web/index.html` by a
  zero-dependency Node script. The result has no external requests: one inline `<script>`, one
  `<style>`, an inline SVG symbol sprite and a data-URI favicon.
- **State:** a single `state` object; `api(path, {method, body})` wraps fetch with bearer auth,
  JSON parsing and error toasts; `streamAssistant()` reads the SSE body with `ReadableStream`
  and dispatches the 14 event types to the chat renderer.
- **Routing:** hash routes `#/home`, `#/chat`, `#/chat/<session_id>` (deep link), `#/agents`,
  `#/knowledge`, `#/memory`, `#/automations`, `#/artifacts`, `#/settings`; back/forward works
  through `hashchange`; streaming start/completion rewrites the hash to the created
  conversation id.
- **Views:** Command Center (greeting, live reactor, quick actions, feature strip, 6 stat
  cards, recent conversations, system status, agents on deck), Conversations (history panel,
  thread, composer, compare mode, run-configuration panel), Agent Workspace (+ builder modal),
  Knowledge Base (single-file preview / bulk index, search, delete), Memory Vault, Automations
  (+ builder), Artifacts (+ preview), Settings (provider presets & rows, connection probe, tool
  catalog, system health, data stats, exports, API surface).
- **Chrome:** command palette (Ctrl/⌘+K, arrows, Enter, Esc) indexing views, conversations and
  actions; toasts; modal system (focus trap, Esc, backdrop click); auth lock overlay;
  responsive layout — conversation list becomes a drawer ≤ 920 px, run panel becomes an overlay
  ≤ 1320 px, both with a shared blurred backdrop; mobile rail drawer ≤ 920 px.
- **Rendering safety:** all model/API text passes through `escapeHtml` / `escapeAttr`; Markdown
  is rendered by a small, dependency-free renderer that escapes first, then emits a fixed tag
  whitelist; `renderMarkdown` handles headings, lists, tables, code fences, inline code, bold,
  italics, links (http/https only), blockquotes and `[K#]` citation chips.
- **Accessibility:** semantic buttons, `aria-label`s on icon-only controls, `role="dialog"` /
  `aria-modal`, visible focus rings, keyboard-operable palette and conversation rows,
  `prefers-reduced-motion` disables animations and background motion.

## 11. Storage schema (v2)

Migration 2 is additive (v1 databases upgrade in place):

| Table | Key columns |
|---|---|
| `sessions` | `session_id`, `title`, `agent_id`, `model_id`, `pinned`, `created_at`, `updated_at` |
| `messages` | `message_id`, `session_id`, `seq`, `role`, `content`, `metadata` (JSON), `created_at` |
| `runs`, `run_events`, `idempotency` | durable runs API (v1) |
| `memories` | `memory_id`, `content`, `category`, `pinned`, `source`, `created_at`, `updated_at` |
| `knowledge_docs` / `knowledge_chunks` | `doc_id`, `title`, `source`, `mime`, `chars`, `chunks` / `chunk_id`, `doc_id`, `seq`, `content` |
| `custom_agents` | `agent_id`, `name`, `tagline`, `system_prompt`, `tools` (JSON), `icon`, `accent`, `temperature` |
| `scheduled_tasks` | `task_id`, `title`, `prompt`, `agent_id`, `model_id`, schedule fields, `enabled`, `next_run_at`, `last_run_at`, `last_status`, `last_result`, `run_count` |

Retention sweeps (`retention_loop`) still evict old runs/messages/empty sessions per the
`JARVIS_RETENTION_*` settings; memories, knowledge, agents, tasks and workspace files are
user-owned and never swept.

## 12. Security posture (Mark VII additions)

| Threat | Control |
|---|---|
| Browser page on another origin calling the local API | Loopback peer check + Host/Origin allow-list + bearer token (unless `JARVIS_DEV=1`) + per-peer rate/concurrency limits |
| Prompt-injected tool abuse | Agent tool belts, JSON-schema argument validation, risk tiers, approval gate with deny-by-default UI, iteration budget |
| SSRF via search/fetch tools | Scheme allow-list (http/https), DNS resolution of every hop checked against private/loopback/link-local/reserved ranges, redirect re-validation, response size cap |
| Workspace path traversal | `resolve()` + `relative_to(workspace)` checks for every file read/write/delete; absolute paths and drive prefixes rejected |
| Code execution | High-risk tier → approval; `python -I` in temp dir, reduced env, 10 s timeout, output truncation; disabled in frozen builds |
| Secret disclosure | Provider keys never returned (`has_api_key`, `has_stored_api_key` only); upstream errors sanitised; no stack traces in responses |
| XSS in cockpit | Escape-first rendering, fixed Markdown whitelist, data-URI-only favicon, no remote assets |
| Runaway automations | Scheduler guarded by enable flag + per-task non-overlap lock; each run is an ordinary approval-auto assistant run with bounded steps |

## 13. Test coverage (339 tests)

- `test_mark_vii.py` — agentic SSE stream, tool loop + approvals, memory capture, knowledge
  citations, agents CRUD, memory CRUD, knowledge CRUD, tasks + scheduler, export, probe, stats,
  workspace artifacts API, deep-link/dashboard surface.
- `test_web_ui.py` — single-file cockpit contract (one inline script, no external assets,
  Mark VII shell markers, all API references present).
- v1 suites — providers, routing, runs, persistence/migrations, security, adversarial
  (Hypothesis), capabilities, SSE/WS, desktop helpers.
