# Known issues and limitations

State as of 2026-12-12, after T-009/T-105/T-112/T-113/T-114/T-116/T-118 and the mandatory-token
policy. Each item is a real limitation, not a wish list. Items closed by the review are recorded in
`IMPLEMENTATION_LOG.md`.

| ID | Limitation | Impact | Planned fix |
| --- | --- | --- | --- |
| K-01 | No OS-level loopback bind enforcement or remote pairing | The API rejects non-loopback peers, but Uvicorn may still open a non-loopback socket; do not expose directly or through a proxy. Remote use remains disabled pending a reviewed pairing flow | T-117 (bind enforcement and pairing) |
| K-02 | ~~No `/api/v1` run endpoints~~ | **closed (T-116)**: start, poll, SSE events and cancel exist | — |
| K-03 | Chat is non-streaming | Responses arrive only when the provider finishes; poor UX for long answers and blocks early voice output | T-101 |
| K-04 | No persistence | Conversations are stateless; nothing survives a restart | T-102 (**next**, ADR-013; facts moved to the memory milestone) |
| K-05 | Event bus is in-process and non-durable | No replay for late subscribers; workers do not share events; unsuitable as an audit log | T-102 / durable broker if scaling |
| K-06 | Slow WebSocket clients lose events | Overflow drops the newest event by design; the counter is exposed only on `/api/v1/health` | acceptable; add metrics later |
| K-23 | Capability filtering for ambiguous bare models is test-only for now | ADR-014 added the filter, but `api.py` calls `resolve()` without `allow_guess`, so a client cannot yet benefit; wire it with T-101 | T-101 (Lead Engineer) |
| K-24 | No remote access path by decision | Non-loopback binds, pairing and proxy support are unimplemented and frozen (ADR-016); the app is loopback-only, and T-117 keeps only the "refuse a non-loopback bind" item | product decision |
| K-07 | Only the OpenAI wire format is supported | Anthropic and Gemini native APIs need adapters (their OpenAI-compatible gateways work today). Fidelity, not reachability; T-104 runs after T-102 (ADR-013) | T-104 |
| K-21 | Hypothesis property tests are not executed on Windows dev runs | The `.venv` has no Hypothesis (sandbox blocks `pip` temp writes), so only CI's Ubuntu legs execute them; a property-test regression could reach a Windows-only run unnoticed | run `pip install -e ".[dev]"` outside the sandbox, or keep using CI as the proof |
| K-22 | Pydantic floor (`>=2.8`) is older than the version in use (`2.14`, whose ≥2.11 renamed a config key) | Without the shim in `config.py`, embedded `Settings(...)` silently stopped validating on ≥2.11 (fixed); other 2.8-vs-2.14 API drifts are untested | pin the floor to the newest minor in team use (ADR-013 open item) |
| K-08 | Capabilities report `false` for streaming/vision/tools/embeddings | Correct but unhelpful: the adapter truly lacks these, so clients cannot select a capable model yet | T-104, T-105 |
| K-09 | No tools, function calling or images | Text chat only | T-105, T-110 |
| K-10 | `models` in provider config is hand-written | Nothing discovers models from the provider | T-105 |
| K-11 | WebSocket idle keepalive is 30 s | A client that disconnects while idle holds its subscription until the next send fails | revisit with T-101 |
| K-12 | No frontend or desktop shell | There is no user-facing application yet, only an API | T-106, T-107 (blocked: Rust toolchain absent) |
| K-13 | Windows-only verification | Cross-platform claims are untested; a CI workflow exists but has never run on GitHub | T-115 (run the workflow) |
| K-17 | ~~Browser WebSocket cannot send an `Authorization` header~~ | **closed for local browser clients (T-117 first slice)**: `/api/v1/ws-ticket` issues a 30-second, one-use ticket after bearer auth; pass it in the `jarvis.ticket.*` WebSocket subprotocol. This is not remote pairing or per-user authorization | — |
| K-14 | Legacy routes have no deprecation date | Two surfaces (`/chat` and `/api/v1/runs`) coexist; clients need a schedule | set when the dashboard lands (T-106) |
| K-15 | Capability evidence is `adapter_static` only | No probe-based verification; a user override is reported, never verified | T-104 (real adapters) |
| K-16 | ~~Rejected provider URL may be echoed in configuration errors~~ | **closed (T-118)**: `ConfigError` is built from location + validator text only and drops the exception chain | — |
| K-18 | Run state is in-memory and never evicted | A restart loses queued/running/finished runs, and retention grows without bound while the process lives; duplicate-key records also stay forever | T-102 (persistence + retention policy) |
| K-19 | SSE events cannot be resumed | A client that reconnects with `Last-Event-ID` replays nothing; it must re-read the run and that is the only history | add replay ids when T-102 lands |
| K-20 | Runs have no session ownership model | Non-null `session_id` is explicitly rejected with 422; run access is scoped only to the shared bearer token, not to per-session ownership | define authenticated session identity/ownership before accepting session IDs (T-102/T-117) |

Closed this round: ARCH-R01 (ambiguous bare model routing), ARCH-R02 (raw upstream error bodies),
T-114 (credential/query URLs are rejected), T-118 (configuration errors no longer echo the
submitted URL or any part of a credential), T-116 (runs API), plus the CI workflow repair (T-115,
not yet run).
