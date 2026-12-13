# Known issues and limitations

State as of 2026-12-13, after T-101 (streaming), T-102 (persistence) and T-104 (adapter fidelity),
the T-117 loopback bind enforcement and the mandatory-token policy. Each item is a real limitation,
not a wish list. Items closed by the review are recorded in `IMPLEMENTATION_LOG.md` and
`COLLABORATION_LOG.md`.

| ID | Limitation | Impact | Planned fix |
| --- | --- | --- | --- |
| K-01 | ~~No OS-level loopback bind enforcement~~ | **closed (T-117 R-1)**: `python -m jarvis` refuses any non-loopback `--host` before Uvicorn opens the socket and binds `127.0.0.1` by default. Starting `uvicorn` by hand still bypasses this; the middleware keeps refusing non-loopback peers either way | — |
| K-02 | ~~No `/api/v1` run endpoints~~ | **closed (T-116)**: start, poll, SSE events and cancel exist | — |
| K-03 | ~~Chat is non-streaming~~ | **closed (T-101)**: `stream: true` on `POST /api/v1/runs` emits one `run.delta` per upstream chunk over the existing SSE path; the snapshot carries the replay | — |
| K-04 | ~~No persistence~~ | **closed (T-102)**: runs, events, conversations and messages live in `data/jarvis.db` (stdlib `sqlite3`, ordered migrations, retention). `facts` still waits for the memory milestone (ADR-013) | — |
| K-05 | Event bus is in-process and non-durable | Late subscribers still miss live events, but `GET /api/v1/events` (with `Last-Event-ID`) replays stored run events after a restart. Not an audit log | durable broker only if scaling |
| K-06 | Slow WebSocket clients lose events | Overflow drops the newest event by design; the counter is exposed only on `/api/v1/health` | acceptable; add metrics later |
| K-23 | ~~Capability filtering for ambiguous bare models is test-only~~ | **closed (T-101)**: `api.py` passes `allow_guess=bool(required)`; a streamed request narrows `shared` to the provider that supports streaming (tested end to end) | — |
| K-24 | No remote access path by decision | Non-loopback binds, pairing and proxy support are unimplemented and frozen (ADR-016); the app is loopback-only | product decision |
| K-07 | Native Anthropic/Gemini APIs are still not first-class | Their OpenAI-compatible gateways work today, and fidelity gaps are covered by T-104 (streaming, transient retry, labelled token estimates). A native-only feature would need its own adapter | T-104 follow-up when a native-only need is proven |
| K-21 | Hypothesis property tests are not executed on Windows dev runs | The `.venv` has no Hypothesis (sandbox blocks `pip` temp writes), so only CI's Ubuntu legs execute them; a property-test regression could reach a Windows-only run unnoticed | run `pip install -e ".[dev]"` outside the sandbox, or keep using CI as the proof |
| K-22 | ~~Pydantic floor (`>=2.8`) older than the version in use~~ | **closed (ADR-017)**: the floor is now `>=2.11`, the version whose rename caused the silent validation loss; the shim in `config.py` keeps 2.11+ working | — |
| K-25 | Streaming currently shows no time-to-first-token metric and no backpressure on the client | A very slow SSE reader is buffered in memory by Starlette; the run itself is complete before that matters, and the 1000-event cap bounds memory | add a per-run metric with the dashboard (T-106) |
| K-26 | A gateway that reports no `usage` gets `*_tokens_estimated` (4-chars-per-token heuristic) | Cost dashboards must read the `*_estimated` keys separately; estimates are never mixed into `prompt_tokens` | real adapters or a tokenizer dependency if accuracy matters |
| K-27 | Transient retry covers only HTTP 429 and is capped at one attempt | 5xx is not retried on purpose (the request may have already reached the model); transport errors are reported, not retried | revisit with T-110 (tool calls) |
| K-08 | Capabilities report `false` for vision/tools/embeddings | Correct but unhelpful: the adapter truly lacks these, so clients cannot select a capable model yet. Streaming is the one capability this adapter implements (`reported`, never `verified`) | T-104 follow-up, T-110 |
| K-09 | No tools, function calling or images | Text chat only | T-110 |
| K-10 | `models` in provider config is hand-written | Nothing discovers models from the provider | T-105 |
| K-11 | WebSocket idle keepalive is 30 s | A client that disconnects while idle holds its subscription until the next send fails | revisit with the dashboard (T-106) |
| K-12 | No frontend or desktop shell | There is no user-facing application yet, only an API | T-106, T-107 (deferred: PWA unless a desktop-only need appears) |
| K-13 | Windows-only verification | Cross-platform claims are untested; a CI workflow exists but has never run on GitHub | T-115 (needs the push; no credentials in this session) |
| K-14 | Legacy routes have no deprecation date | Two surfaces (`/chat`, `/conversations` and `/api/v1/runs`) coexist; clients need a schedule | set when the dashboard lands (T-106) |
| K-15 | Capability evidence is still `adapter_static` | No probe-based verification against a real vendor: implemented code paths are reported, not verified | T-104 follow-up (probes) |
| K-16 | ~~Rejected provider URL may be echoed in configuration errors~~ | **closed (T-118)**: `ConfigError` is built from location + validator text only and drops the exception chain | — |
| K-17 | ~~Browser WebSocket cannot send an `Authorization` header~~ | **closed for local browser clients (T-117 first slice)**: `/api/v1/ws-ticket` issues a 30-second, one-use ticket after bearer auth | — |
| K-18 | ~~Run state is in-memory and never evicted~~ | **closed (T-102)**: runs are written to SQLite at every transition, an interrupted run is recovered as `failed`/`interrupted`, and retention deletes terminal runs older than 30 days | — |
| K-19 | ~~SSE events cannot be resumed~~ | **closed (T-102)**: every event has a stable `event_id`, `Last-Event-ID` resumes a run stream, and `GET /api/v1/runs/{id}` returns the stored replay | — |
| K-20 | Runs have no session ownership model | Non-null `session_id` is explicitly rejected with 422; run access is scoped only to the shared bearer token, not to per-session ownership | define authenticated session identity/ownership before accepting session IDs (T-102 follow-up) |

Closed this round: T-101 (token streaming end to end), T-102 (SQLite persistence, restart recovery,
retention, replay), T-104 (streaming in the real adapter, bounded transient retry, labelled token
estimates), T-117 R-1 (refuse a non-loopback bind), K-23, K-22.

Not closed this round: T-115 (push unavailable), T-106/T-107 (frontend/shell), T-110 (tools).

