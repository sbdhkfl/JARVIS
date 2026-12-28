# JARVIS Mark VII — Competitive Benchmark

**Snapshot:** 2026-12-27/28 · **JARVIS version under test:** 2.0.0 (Mark VII) ·
**Method:** 17 popular open-source AI assistant / agent projects were researched from their
GitHub repositories (stars, language, licence, README and public feature documentation). The ten
most-starred projects that are direct peers of a local AI cockpit were selected for the
feature-by-feature comparison below; the remaining seven are tracked as an extended watchlist.

> Star counts are a point-in-time popularity signal, not a quality score. Peer capability marks
> are based on what each project advertises in the researched materials: ✅ advertised,
> ◐ partial / extension / companion app, — not advertised (it may exist deeper in the product),
> n/d not determined. JARVIS marks are verified against this repository and its test suite.

---

## 1. The ten peers

| # | Project | Stars | Stack | Licence | Famous for | Brought into Mark VII |
|---|---|---|---|---|---|---|
| 1 | [Significant-Gravitas/AutoGPT](https://github.com/Significant-Gravitas/AutoGPT) | 188,773 | Python | Polyform (NOASSERTION) | Autonomous agent "team", platform + self-host, block workflows, scheduled routines | Scheduled automations with a conversation per run; ready-made task templates |
| 2 | [langgenius/dify](https://github.com/langgenius/dify) | 163,833 | Python | NOASSERTION | Agentic workflows, RAG pipelines, tools, model & prompt comparison | Grounded RAG answers with `K1…Kn` citations + a Sources panel; compare-models request mode |
| 3 | [open-webui/open-webui](https://github.com/open-webui/open-webui) | 162,258 | Svelte | NOASSERTION | Feature-rich self-hosted chat UI for Ollama/OpenAI, knowledge bases, pipelines | Zero-build self-contained dashboard served by the backend itself; tool catalog browser |
| 4 | [All-Hands-AI/OpenHands](https://github.com/All-Hands-AI/OpenHands) | 96,516 | TypeScript | MIT | Sandboxed AI software engineer, visible action trajectories | Per-step tool trace (arguments, duration, result preview) stored with the message and restored on reload |
| 5 | [lobehub/lobe-chat](https://github.com/lobehub/lobe-chat) | 86,967 | TypeScript | NOASSERTION | Super-agents, plugin ecosystem, polished multi-model workspace | Agent marketplace-style workspace with icon/accent identity and a one-click "Chat" hand-off |
| 6 | [nomic-ai/gpt4all](https://github.com/nomic-ai/gpt4all) | 77,339 | C++ | MIT | Local LLM desktop app with LocalDocs | Included in the watchlist — its "everything on your PC" promise is the baseline Mark VII is built on |
| 7 | [Mintplex-Labs/anything-llm](https://github.com/Mintplex-Labs/anything-llm) | 69,696 | JavaScript | MIT | Local-first agent workspace: built-in LLM engine, model router, memories, scheduled jobs, intelligent skill selection | Memory Vault categories + pinned facts; provider presets; automation scheduler with auto-approval |
| 8 | [OpenInterpreter/open-interpreter](https://github.com/OpenInterpreter/open-interpreter) | 69,132 | Rust | Apache-2.0 | Coding agent that executes real code locally, computer use, portable | `run_python` tool in an isolated temp directory with a 10 s timeout and an explicit high-risk approval gate |
| 9 | [crewAIInc/crewAI](https://github.com/crewAIInc/crewAI) | 62,316 | Python | MIT | Role-based multi-agent crews and event-driven Flows | Role-based built-in specialists (7) plus user-forged custom agents with their own prompt, tool belt, icon, accent and temperature |
| 10 | [CherryHQ/cherry-studio](https://github.com/CherryHQ/cherry-studio) | 54,860 | TypeScript | AGPL-3.0 | Multi-model desktop workspace, agents with tool permissions, skills, MCP, computer use | Provider preset grid (NVIDIA, Gemini, Ollama, LM Studio, OpenRouter, custom), per-agent tool permissions, connection probe |

### Extended watchlist (studied, not in the top-10 matrix)

| Project | Stars | Relevance |
|---|---|---|
| [danny-avila/LibreChat](https://github.com/danny-avila/LibreChat) | 48,657 | Direct peer: agents, artifacts, automations, scheduled chats, memory, code interpreter. Its Artifacts + Automations language shaped Mark VII's Artifacts workspace and task templates. |
| [agno-agi/agno](https://github.com/agno-agi/agno) | 43,636 | Agent platform / "proactive agents" — confirmed the value of agent-owned memory and tools. |
| [SillyTavern/SillyTavern](https://github.com/SillyTavern/SillyTavern) | 37,190 | Power-user LLM frontend; reminded us that personality and presentation matter as much as plumbing. |
| [letta-ai/letta](https://github.com/letta-ai/letta) | 25,841 | Stateful agents with advanced memory; influenced the pinned-first Memory Vault. |
| [microsoft/autogen](https://github.com/microsoft/autogen) | 62,048 | Multi-agent framework (now archived in favour of Agent Framework); its no-code Studio showed the value of a builder UI. |
| [home-assistant/core](https://github.com/home-assistant/core) | 93,356 | Local-first automation and voice; a north star for the Automation view's local scheduling. |
| [OpenVoiceOS/ovos-core](https://github.com/OpenVoiceOS/ovos-core) | 303 | Fully open voice assistant stack; reference for the desktop shell's push-to-talk and speak-replies features. |

---

## 2. Capability matrix

`J` = JARVIS Mark VII · `OW` Open WebUI · `DF` Dify · `AG` AutoGPT · `OH` OpenHands ·
`LH` LobeChat · `AL` AnythingLLM · `OI` Open Interpreter · `CR` CrewAI · `LC` LibreChat ·
`CS` Cherry Studio

| Capability | J | OW | DF | AG | OH | LH | AL | OI | CR | LC | CS |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Local-first: runs on your machine, no cloud account needed | ✅ | ✅ | ◐ | ◐ | ◐ | ◐ | ✅ | ✅ | ◐ | ◐ | ✅ |
| Single process, no Docker / external database server | ✅ | ◐ | — | — | — | — | ◐ | ✅ | ✅ | — | ✅ |
| OpenAI-compatible providers + local runtimes (Ollama, LM Studio) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Streaming chat | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| RAG over your own documents with citations | ✅ | ✅ | ✅ | ◐ | ◐ | ✅ | ✅ | — | ◐ | ✅ | ✅ |
| Long-term memory vault | ✅ | ◐ | ◐ | ◐ | ◐ | ◐ | ✅ | — | ◐ | ✅ | ◐ |
| Custom agent builder (prompt + tool belt) | ✅ | ◐ | ✅ | ✅ | ◐ | ✅ | ✅ | ◐ | ✅ | ✅ | ✅ |
| Tool calling with a user approval gate | ✅ | ◐ | ◐ | ◐ | ✅ | ◐ | ◐ | ✅ | ◐ | ✅ | ◐ |
| Built-in code execution | ✅ | ◐ | ◐ | ◐ | ✅ | ◐ | ◐ | ✅ | ◐ | ✅ | ✅ |
| Scheduled automations | ✅ | ◐ | ◐ | ✅ | — | ◐ | ✅ | — | ◐ | ✅ | ◐ |
| Artifacts / workspace files | ✅ | ◐ | ◐ | ◐ | ✅ | ◐ | ◐ | ◐ | — | ✅ | ◐ |
| Side-by-side model comparison | ✅ | ◐ | ✅ | — | — | ◐ | ◐ | ◐ | — | ◐ | ◐ |
| MCP client | ◐¹ | ◐ | ◐ | ◐ | ✅ | ✅ | ✅ | ◐ | ◐ | ✅ | ✅ |
| Voice (speech in / out) | ◐¹ | ◐ | ◐ | ◐ | ◐ | ◐ | ◐ | ◐ | ◐ | ✅ | ◐ |
| Multi-user accounts & RBAC | —² | ✅ | ✅ | ✅ | ◐ | ✅ | ✅ | — | — | ✅ | — |

¹ Native Windows desktop shell only (Settings → Skills & MCP, Talk / Speak replies); the web
cockpit is single-user by design.
² Single-user cockpit: loopback binding + local Host/Origin checks + bearer token. See
[Roadmap](#6-gaps-and-roadmap).

### Where Mark VII deliberately leads

1. **Zero-build, zero-dependency cockpit.** One 324 KB `index.html` served by the API: no Node
   toolchain, no bundler, no CDN, no external fonts, no Docker. It works offline from any modern
   browser and ships inside the Python package.
2. **Approval-gated tool runtime with risk tiers.** Every tool has a risk level (`low` / `medium`
   / `high`), validated JSON-schema arguments, a visible tool trace and an approval card with
   *Deny / Allow once / Always allow this tool* (plus auto-approve mode and a timeout). High-risk
   code execution never runs silently in the default `ask` mode.
3. **A complete SSE grammar for agents.** 14 typed events (`run.started` → `memory.saved` →
   `message.created` → `assistant.started/delta/reset` → `tool.*` → `assistant.completed` /
   `cancelled` / `failed` → `done`) with request cancellation and stored metadata, so the UI can
   reconstruct the exact run after a reload.
4. **Compare mode as a first-class control.** Pick up to four models, send the same prompt in
   parallel, compare latency/token counts and copy or return to the conversation.
5. **A real command palette (Ctrl+K)** over every view, conversation and action, plus deep links
   (`#/chat/<session_id>`), keyboard shortcuts, toasts and ARIA-labelled dialogs.
6. **Local-first security posture.** Loopback-only bind, local Host/Origin enforcement, bearer
   token, SSRF-guarded fetch/search, path-confined workspace, iterative tool-loop budget,
   incognito-free approval audit in the message metadata.
7. **Everything is exportable.** Markdown / JSON export of a conversation or the whole workspace;
   SQLite storage; plain files for the workspace and provider settings.

### Where the peers are ahead

| Area | Best peer(s) | Mark VII status |
|---|---|---|
| Multi-user hosting, teams, RBAC, SSO | Open WebUI, Dify, LibreChat, AnythingLLM | Not planned — single-user personal cockpit |
| Visual workflow / DAG builder with 100+ integrations | Dify, AutoGPT, n8n-style tools | Only one-shot / interval / daily scheduled prompts |
| MCP client in the web core | LibreChat, Cherry Studio, LobeChat, AnythingLLM | Desktop shell only; web-core MCP is on the roadmap |
| Voice conversation in the browser | LibreChat, Open WebUI (pipelines) | Desktop shell has Windows TTS + speech recognition; web cockpit does not |
| Model runtimes / model management | GPT4All, AnythingLLM, Open WebUI | Bring your own runtime (Ollama, LM Studio, cloud APIs) |
| Plugin / skill marketplace | LobeChat, Cherry Studio, Open WebUI | Agent builder + built-in tool catalog; no marketplace |
| Artifact versioning & sharing | LibreChat | Artifacts workspace with preview/copy/download/delete; no version history |
| Image generation, computer-use, browser automation | Open Interpreter, Cherry Studio, OpenHands | Not implemented in the web core (desktop shell has allow-listed Windows skills) |
| Mobile / native apps | LobeChat (PWA), Letta (channels) | Responsive PWA-style cockpit with mobile drawers; no native mobile app |
| Ecosystem size & community | All of the above | Small by design — one maintainer, one goal: the best personal local cockpit |

---

## 3. Feature-by-feature: what we borrowed and how it shipped

| Peer feature | Source | Mark VII implementation |
|---|---|---|
| Knowledge base with retrieval-augmented answers | Open WebUI, AnythingLLM, Dify, LibreChat | `knowledge.py` (BM25 over chunked docs, 1,100-char chunks, 160 overlap) + `knowledge_search` tool + automatic retrieval on every chat with `K#` citations and a Sources panel |
| Model comparison | Dify | Compare toggle in the chat header → model picker modal → parallel runs rendered as side-by-side cards with per-model latency/tokens and copy buttons |
| Agents with role, instructions and tools | CrewAI, LibreChat, Cherry Studio, AnythingLLM | 7 built-in specialists + custom agent builder (name, tagline, system prompt, tool belt, icon, accent, temperature) persisted in SQLite |
| Memory about the user | AnythingLLM, Letta, LibreChat | Memory Vault with categories, pinning, search, filters; automatic "Remember that…" capture; `save_memory` / `list_memories` tools; memory chips on answers |
| Scheduled tasks / automations | AnythingLLM, AutoGPT, LibreChat | `TaskScheduler` with once/interval/daily schedules, next-run computation, run-now, pause/resume, templates, per-run conversation |
| Artifacts | LibreChat, OpenHands | Local workspace + Artifacts view: all files created by `workspace_write` / `run_python` / MCP tools; preview modal with Markdown rendering, copy, download, delete |
| Visible action trajectory | OpenHands | Collapsible tool trace per message: tool, description, risk, arguments, status, duration, result preview |
| Approval before risky actions | OpenHands, Open Interpreter, LibreChat | Approval manager inside `assistant.py` + approval card in the SSE stream: deny (default Esc) / allow once / always allow this tool; auto mode available per message |
| Code interpreter | LibreChat, Cherry Studio, Open Interpreter | `run_python`: `python -I` in a fresh temp dir, reduced env, 10 s timeout, 8,000-char limit, high risk → approval |
| Self-contained served UI | Open WebUI | `backend/jarvis/web/index.html` generated from `style.css` + `shell.html` + `app.js` parts; inline SVG sprite, inline data-URI favicon, no network requests besides `/api/v1` |
| Provider onboarding presets | Cherry Studio, AnythingLLM | Settings → provider preset grid (NVIDIA, Gemini, Ollama, LM Studio, OpenRouter, custom endpoint), editable rows, redacted key handling, **Probe model** round-trip test |
| Agent identity | LobeChat | Agent cards with icon glyph, accent colour, tagline, tool count; accent-tinted agent chip in the chat |

---

## 4. Scorecard (editorial)

Weights reflect the goal: *the best local-first personal AI cockpit*. Scores are editorial
(0–10), based on the matrix above and the shipped code in this repository.

| Dimension | Weight | Mark VII | Peer median | Why |
|---|---|---|---|---|
| Local-first & privacy | 20% | 9.5 | 7.0 | Single process, loopback hardening, no telemetry, own data dir, zero external assets |
| Chat & agent UX | 15% | 9.0 | 8.0 | Streaming, Markdown, compare mode, command palette, deep links, mobile drawers, auth lock screen |
| Agents & tools | 15% | 8.5 | 8.0 | Builder + 11 tools + risk tiers + approvals + trace; peers lead on MCP, computer use and marketplaces |
| Knowledge & memory | 15% | 8.0 | 8.0 | Solid BM25 RAG with citations and a real Memory Vault; peers lead on embeddings/vector stores and connectors |
| Automation & artifacts | 10% | 8.0 | 7.0 | Scheduler + run-now + artifacts workspace; peers lead on event triggers and versioning |
| Security posture | 10% | 9.0 | 6.5 | Loopback+Origin+token, SSRF guards, path confinement, approval gate, sanitised errors |
| Setup & distribution | 10% | 9.0 | 6.0 | `pip install -e .` + `python -m jarvis`, Windows installer/portable build, no Docker |
| Ecosystem & extensibility | 5% | 5.5 | 9.0 | MCP + skills exist in the desktop shell; the web core is extensible through agents/tools, not a plugin marketplace |
| **Weighted total** | 100% | **8.8** | **7.4** | |

---

## 5. What "best" meant for this release

The peer research produced six product principles that Mark VII enforces everywhere:

1. **Local by default, cloud by choice.** Every feature works without an account; providers are
   rows in a settings screen, not a gate.
2. **Show the work.** Tool calls, arguments, durations, citations and saved memories are visible
   and persist with the message.
3. **Ask before acting.** Risky work never hides behind a spinner; approvals are explicit and
   remembered only when the user says so.
4. **One screen, zero friction.** The cockpit opens straight onto a greeting, live system stats
   and a composer; Ctrl+K reaches everything else.
5. **Beauty is a feature.** Every view is designed (glass panels, reactor core, tabular numerals,
   consistent iconography) before it is considered done.
6. **No magic infrastructure.** A single Python process, a SQLite file, a workspace folder and
   one HTML file. Nothing else to install, nothing to leak.

---

## 6. Gaps and roadmap

| Priority | Gap | Why it matters | Plan |
|---|---|---|---|
| P1 | MCP client in the web core | Peers support MCP in the main UI; desktop shell already has it | Expose the desktop MCP registry through `/api/v1/mcp`, list server tools in the tool catalog |
| P1 | Voice in the browser (Web Speech API push-to-talk + TTS) | Desktop shell has it; web cockpit should too | Add mic/TTS toggles to the composer when the browser exposes the APIs |
| P2 | Embedding-based retrieval alongside BM25 | Better recall on paraphrased questions | Optional local embedding provider; keep BM25 as the zero-dependency fallback |
| P2 | Artifact versioning | LibreChat keeps artifact history | Keep snapshots per write in the workspace DB |
| P2 | Event-triggered automations (file change, webhook) | LibreChat/AutoGPT trigger on events | Add a `watch` schedule type backed by the scheduler loop |
| P3 | Sub-agents / parallel research | CrewAI, LibreChat | Spawn bounded read-only helper runs from the orchestrator |
| P3 | Plugin marketplace | LobeChat, Cherry Studio | Local tool registry file + import from GitHub |
| P3 | Multi-user mode | Team platforms | Out of scope for the personal cockpit; document the single-user contract |
| P3 | LICENSE file | Currently no licence is declared | Owner decision — MIT or Apache-2.0 recommended |
