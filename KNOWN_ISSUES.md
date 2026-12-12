# Known issues and limitations

State as of 2026-12-12 (Phase 0). Each item is a real limitation, not a to-do wish list.

| ID | Limitation | Impact | Planned fix |
| --- | --- | --- | --- |
| K-01 | No API authentication | Anyone who can reach the port can spend the user's provider credits | T-103 |
| K-02 | Chat is non-streaming | Responses arrive only when the provider finishes; poor UX for long answers and blocks early voice output | T-101 |
| K-03 | No persistence | Conversations are stateless; nothing survives a restart | T-102 |
| K-04 | Event bus is in-process | Events are lost if a subscriber is not attached at publish time (no replay buffer); multi-worker deployments do not share events | T-102 / Redis-style broker if scaling |
| K-05 | Slow WebSocket clients lose events | Queue overflow drops the newest event by design; `EventBus.dropped` counts it but nothing exposes it over HTTP yet | add metric to `/health` |
| K-06 | Only the OpenAI wire format is supported | Anthropic and Gemini native APIs need an adapter (OpenAI-compatible gateways work today) | T-104 |
| K-07 | Only text chat is implemented | No tools, no function calling, no images | T-105, T-110 |
| K-08 | `models` in provider config is hand-written | Nothing discovers models from the provider; a wrong list only affects routing hints | T-105 |
| K-09 | WebSocket idle keepalive is 30 s | A client that disconnects while idle holds its subscription until the next send fails | acceptable for now; revisit with T-101 |
| K-10 | No Tauri shell, no React UI | There is no user-facing application yet, only an HTTP API | T-106, T-107 (blocked: Rust toolchain absent) |
| K-11 | Windows-only verification so far | The Python code is portable, but Linux and macOS runs are unverified | verify on CI in T-101+ |
