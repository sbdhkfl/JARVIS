# Known issues and limitations

State as of 2026-12-12, after T-009/T-112/T-113/T-114. Each item is a real limitation, not a
wish list. Items closed by the review are recorded in `IMPLEMENTATION_LOG.md`.

| ID | Limitation | Impact | Planned fix |
| --- | --- | --- | --- |
| K-01 | Auth is opt-in (`JARVIS_CLIENT_TOKEN`); no rate limiting or Host/Origin checks | With the token unset, any local process can call `/chat` and spend credits; a browser page can reach the loopback API | T-117 (pairing, origin checks, rate limits) |
| K-02 | No `/api/v1` run endpoints | The versioned surface can report status and models but cannot start a chat run; clients must still use legacy `/chat` | T-116 (`POST /runs`, `GET /runs/{id}`, SSE, cancel) |
| K-03 | Chat is non-streaming | Responses arrive only when the provider finishes; poor UX for long answers and blocks early voice output | T-101 |
| K-04 | No persistence | Conversations are stateless; nothing survives a restart | T-102 |
| K-05 | Event bus is in-process and non-durable | No replay for late subscribers; workers do not share events; unsuitable as an audit log | T-102 / durable broker if scaling |
| K-06 | Slow WebSocket clients lose events | Overflow drops the newest event by design; the counter is exposed only on `/api/v1/health` | acceptable; add metrics later |
| K-07 | Only the OpenAI wire format is supported | Anthropic and Gemini native APIs need adapters (their OpenAI-compatible gateways work today) | T-104 |
| K-08 | Capabilities report `false` for streaming/vision/tools/embeddings | Correct but unhelpful: the adapter truly lacks these, so clients cannot select a capable model yet | T-104, T-105 |
| K-09 | No tools, function calling or images | Text chat only | T-105, T-110 |
| K-10 | `models` in provider config is hand-written | Nothing discovers models from the provider | T-105 |
| K-11 | WebSocket idle keepalive is 30 s | A client that disconnects while idle holds its subscription until the next send fails | revisit with T-101 |
| K-12 | No frontend or desktop shell | There is no user-facing application yet, only an API | T-106, T-107 (blocked: Rust toolchain absent) |
| K-13 | Windows-only verification | Cross-platform claims are untested; a CI workflow exists but has never run on GitHub | T-115 (run the workflow) |
| K-17 | Browser WebSocket cannot send an `Authorization` header | The React/Tauri dashboard cannot authenticate `/ws/events` with the bearer token; it will need a subprotocol, cookie or pairing mechanism | T-117 |
| K-14 | Legacy routes have no deprecation date | Two surfaces (`/chat` and future `/runs`) will coexist; clients need a schedule | set when T-116 lands |
| K-15 | Capability evidence is `adapter_static` only | No probe-based verification; a user override is reported, never verified | T-105 |
| K-16 | ~~Rejected provider URL may be echoed in configuration errors~~ | **closed (T-118)**: `ConfigError` is built from location + validator text only and drops the exception chain | — |

Closed this round: ARCH-R01 (ambiguous bare model routing), ARCH-R02 (raw upstream error bodies),
T-114 (credential/query URLs are rejected), T-118 (configuration errors no longer echo the
submitted URL or any part of a credential), plus the CI workflow repair (T-115, not yet run).
