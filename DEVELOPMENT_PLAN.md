# Development plan

Phases are ordered so each one is useful on its own and testable without the next.

| Phase | Goal | Exit criteria | Tasks |
| --- | --- | --- | --- |
| 0 — done | Core backend: providers, routing, events, API | 47 tests pass; real server serves `/health`, `/providers`, `/chat`; documented | T-001 … T-008 |
| 1 | Streaming + persistence + auth | Tokens stream over WS; conversations survive restart; unauthenticated callers rejected | T-101, T-102, T-103 |
| 2 | Provider breadth and capability routing | Anthropic + Gemini adapters; per-model capabilities (vision, tools, JSON); router can demand a capability | T-104, T-105 |
| 3 | Frontend | React/TypeScript dashboard (chat, provider status, event log) with a Playwright round-trip | T-106 |
| 4 | Desktop shell | Tauri window boots the dashboard against the local backend — **blocked: no Rust toolchain** | T-107 |
| 5 | Voice and perception | Wake word, STT, TTS, screen capture with explicit consent, events on the bus | T-108, T-109 |
| 6 | Agents and automation | Typed tool registry, permission gates, dry-run mode, scripted end-to-end test | T-110, T-111 |

Rules for every phase: tests before "done", one shared doc update per phase, no feature
shipped without its error path and its entry in `KNOWN_ISSUES.md`.
