# Development plan

Phases are ordered so each one is useful on its own and testable without the next.

| Phase | Goal | Exit criteria | Tasks |
| --- | --- | --- | --- |
| 0 — done | Core backend: providers, routing, events, API | 47 tests pass; real server serves `/health`, `/providers`, `/chat`; documented | T-001 … T-008 |
| 1 — done | Persistence, streaming, adapter fidelity (+ auth) | **Order per ADR-013: T-102 → T-101 → T-104.** Ran 2026-12-13: conversations, messages, runs and events survive a restart (verified across two real server processes); tokens stream as `run.delta` events over the existing SSE/WS path and stay readable afterwards; unauthenticated callers rejected; the adapter streams, retries only 429 and labels estimated usage | T-101, T-102, T-103, T-104, T-117 R-1 (done) |
| 2 | Provider breadth and capability routing | Anthropic + Gemini native adapters **when a native-only feature is proven missing** (compatible endpoints already cover them); per-model capabilities (vision, tools, JSON); router can demand a capability (done: T-105) | T-104 (after T-102; before/with T-110), T-105 (done) |
| 3 | Frontend | React/TypeScript dashboard (chat, provider status, event log) with a Playwright round-trip | T-106 |
| 4 | Desktop shell | Tauri window boots the dashboard against the local backend — **blocked: no Rust toolchain** | T-107 |
| 5 | Voice and perception | Wake word, STT, TTS, screen capture with explicit consent, events on the bus | T-108, T-109 |
| 6 | Agents and automation | Typed tool registry, permission gates, dry-run mode, scripted end-to-end test | T-110, T-111 |

Rules for every phase: tests before "done", one shared doc update per phase, no feature
shipped without its error path and its entry in `KNOWN_ISSUES.md`.

## Phase 2–6: the minimum slice, not the framework

Each phase below has one *minimum usable slice* and an explicit "not in the slice". The slice is
what a person can actually use; anything not listed is named so that nobody builds it early.
Full acceptance rows and effort tags: [`docs/qa/PHASE1_ACCEPTANCE.md`](docs/qa/PHASE1_ACCEPTANCE.md).

| Phase | Minimum slice | Not in the slice |
| --- | --- | --- |
| 3 (T-106) | Chat + provider status + event log, one Playwright round-trip against the local backend | Theming, i18n, settings UI, offline mode |
| 4 (T-107) | A PWA (installable, offline shell) unless a desktop-only capability is accepted | Tauri, auto-update, tray, autostart |
| 5 (T-108, T-109) | Push-to-talk STT + TTS with an explicit permission prompt; one-shot, consent-gated screen capture | Wake word, continuous listening, video, OCR pipeline |
| 6 (T-110, T-111) | One write-capable tool behind an approval gate; dry-run of one automation | Multi-agent planning, tool marketplace, unattended automation |

Standing rule for phase 2–6: models are remote APIs, so any phase that sends content off the machine
shows **what** is sent and **to whom** before the first request. No feature may delete or overwrite
user data without a dry run. Remote exposure (T-117) stays frozen until ADR-016's conditions are
accepted — a PWA or desktop shell that is reachable from another machine would widen the attack
surface the security review has not covered.
