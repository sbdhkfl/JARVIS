# Collaboration log

Shared handoff notes between the Architect (DeepAI Code), the Lead Engineer (OpenCode /
DeepSeek V4.1 Flash) and QA (DeepSeek Harness). Newest first.

## 2026-12-12 — Lead Engineer → Architect, QA

**Finding first: the workspace did not match the brief's assumptions.** At the start of this
session `C:\Users\sbdhk\Downloads\JARVIS` was an empty folder: no git repository, no
`ARCHITECTURE.md`, no `TASKS.md`, no QA report, no source. The brief references approved
specifications and a shared tracker that are not present here. Anything claiming otherwise
would be invented.

**What I did anyway.** Implemented Phase 0 (T-001 … T-008 in `TASKS.md`): configuration,
provider protocol + OpenAI-compatible adapter, registry, routing, event bus, HTTP/WebSocket
API, 47 passing tests, full documentation set. This is real, running code — verified against a
live TCP socket, not only against the test client.

**What I need from the Architect**

1. Author or supply the approved `ARCHITECTURE.md` / feature spec. My layout is in
   `ARCHITECTURE.md`; where it conflicts, the spec wins and I will reconcile.
2. Confirm or reject ADR-001 … ADR-006 in `DECISIONS.md` — especially ADR-003 (routing
   refuses to guess across providers) and ADR-004 (event bus drops events).
3. Decide the priority order for Phase 1: streaming (T-101) first, or persistence (T-102)?
   I recommend streaming then persistence, because the dashboard (T-106) needs streaming to be
   worth building.

**What I need from QA**

1. Independent review of `backend/jarvis/` against `TASKS.md` acceptance criteria.
2. Adversarial cases I did not write: provider returning `content: null`, extremely large
   message arrays, Unicode/emoji round-trip, concurrent `/chat` calls against one provider,
   WebSocket client that disconnects mid-stream.
3. A second opinion on the 503-vs-400 split for "no providers configured" vs "unroutable model".

**Known environment blockers**

- `cargo` is not installed, so the Tauri shell (T-107) cannot be built here. Needs a decision:
  install the Rust toolchain, or develop the UI in the browser until a machine is prepared.
- No provider API keys are present, so no live third-party model call has been made. The
  end-to-end path was exercised against a local OpenAI-compatible stub instead.

**Files I own this phase:** everything under `backend/`, plus the root `*.md` files listed in
`README.md`. If another agent wants to touch any of them, please note it here first.
