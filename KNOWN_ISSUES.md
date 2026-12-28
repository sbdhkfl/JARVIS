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
| K-07 | Native Gemini API is now supported (`type: "gemini"`); NVIDIA and local runtimes use the OpenAI-compatible adapter | Anthropic remains unadapted; NVIDIA/Gemini live calls were not exercised in this environment (mock-transport tests only). Provider secrets are stored in the local `providers.json` file; API responses expose only `has_api_key` | add Anthropic only when needed; consider OS keychain storage |
| K-21 | Hypothesis property tests are not executed on Windows dev runs | The `.venv` has no Hypothesis (sandbox blocks `pip` temp writes), so only CI's Ubuntu legs execute them; a property-test regression could reach a Windows-only run unnoticed | run `pip install -e ".[dev]"` outside the sandbox, or keep using CI as the proof |
| K-22 | ~~Pydantic floor (`>=2.8`) older than the version in use~~ | **closed (ADR-017)**: the floor is now `>=2.11`, the version whose rename caused the silent validation loss; the shim in `config.py` keeps 2.11+ working | — |
| K-25 | Streaming currently shows no time-to-first-token metric and no backpressure on the client | A very slow SSE reader is buffered in memory by Starlette; the run itself is complete before that matters, and the 1000-event cap bounds memory | add a per-run metric with the dashboard (T-106) |
| K-26 | A gateway that reports no `usage` gets `*_tokens_estimated` (4-chars-per-token heuristic) | Cost dashboards must read the `*_estimated` keys separately; estimates are never mixed into `prompt_tokens` | real adapters or a tokenizer dependency if accuracy matters |
| K-27 | Transient retry covers only HTTP 429 and is capped at one attempt | 5xx is not retried on purpose (the request may have already reached the model); transport errors are reported, not retried | revisit with T-110 (tool calls) |
| K-08 | Vision is reported as implemented (`supported: true`, `adapter_static`/`reported`); tools/embeddings remain `false`. Streaming is the one capability this adapter implements (`reported`, never `verified`) | T-104 follow-up, T-110 |
| K-09 | ~~No tools, function calling or images~~ | **closed (T-109, T-110, T-111, T-123)**: images (OpenAI-compatible `image_url`, Gemini `inline_data`), permission-gated built-in skills and MCP stdio tools are wired into the desktop chat loop. Provider-native function calling is not used; the model replies with a JSON tool object that JARVIS parses | — |
| K-29 | Microphone STT unverified on this machine | `recognize_speech` uses Windows System.Speech default audio input; this environment returns "Speech Recognition is not available on this system" and the Talk button shows that message. TTS was verified speaking aloud | run on a machine with a microphone / Windows Speech input configured |
| K-30 | Skills are permission-gated and allow-listed, not a full desktop agent | Only the built-in allow-listed actions and user-configured MCP tools exist: no shell, no arbitrary hotkeys, no mouse clicking, no file tools, no dry-run mode. `type_text`/`press_keys` act on the previously focused window and were verified with stubs only | extend the allow-list deliberately (T-111 follow-up) |
| K-31 | MCP support is stdio tools only | Only `initialize`, `tools/list`, `tools/call` over newline-delimited JSON-RPC; no SSE/HTTP transport, resources/prompts/sampling or OAuth. Server env values are stored in plain `mcp.json` in the app data folder | add transports when a real server needs them |
| K-32 | Wake word / continuous listening not implemented | Voice input is push-to-talk (Talk button, up to 10 s); "Hey JARVIS" wake word, barge-in and streaming STT are open | T-108 follow-up |
| K-33 | New voice/vision/skills/MCP code lacks live vendor verification | Covered by unit tests and a scripted UI run against a local OpenAI-compatible stub; a live NVIDIA/Gemini turn per vendor is still needed | run once with a provider key entered in the app (never written to project files) |
| K-10 | `models` in provider config is hand-written | Nothing discovers models from the provider | T-105 |
| K-11 | WebSocket idle keepalive is 30 s | A client that disconnects while idle holds its subscription until the next send fails | revisit with the dashboard (T-106) |
| K-12 | Native PySide6/Qt desktop app exists (T-122) with Home/Chat/Memory/Settings and a local HTML dashboard fallback (T-120); native no-temp installer and portable ZIP exist (T-121); React/TypeScript dashboard and Tauri shell are still not built | The Windows desktop app is usable without a browser, but T-106 React/build/Playwright acceptance and T-107 Tauri shell remain open | T-106, T-107 (deferred: PWA unless a desktop-only need appears) |
| K-13 | Windows-only verification | Cross-platform claims are untested; a CI workflow exists but has never run on GitHub | T-115 (needs the push; no credentials in this session) |
| K-14 | Legacy routes have no deprecation date | Two surfaces (`/chat`, `/conversations` and `/api/v1/runs`) coexist; clients need a schedule | set when the dashboard lands (T-106) |
| K-15 | Capability evidence is still `adapter_static` | No probe-based verification against a real vendor: implemented code paths (streaming, vision) are reported, not verified. Vision and the tool loop were exercised only against a local stub and MockTransport | T-104 follow-up (probes) |
| K-16 | ~~Rejected provider URL may be echoed in configuration errors~~ | **closed (T-118)**: `ConfigError` is built from location + validator text only and drops the exception chain | — |
| K-17 | ~~Browser WebSocket cannot send an `Authorization` header~~ | **closed for local browser clients (T-117 first slice)**: `/api/v1/ws-ticket` issues a 30-second, one-use ticket after bearer auth | — |
| K-18 | ~~Run state is in-memory and never evicted~~ | **closed (T-102)**: runs are written to SQLite at every transition, an interrupted run is recovered as `failed`/`interrupted`, and retention deletes terminal runs older than 30 days | — |
| K-19 | ~~SSE events cannot be resumed~~ | **closed (T-102)**: every event has a stable `event_id`, `Last-Event-ID` resumes a run stream, and `GET /api/v1/runs/{id}` returns the stored replay | — |
| K-28 | ~~Packaged app opens its dashboard in an Edge/Chrome app window~~ | **closed (T-122)**: frozen no-arg launch opens a native PySide6/Qt desktop window directly; installed copy verified running with local backend ready and no browser | — |
| K-20 | Runs have no session ownership model | Non-null `session_id` is explicitly rejected with 422; run access is scoped only to the shared bearer token, not to per-session ownership | define authenticated session identity/ownership before accepting session IDs (T-102 follow-up) |

Closed this round: T-101 (token streaming end to end), T-102 (SQLite persistence, restart recovery,
retention, replay), T-104 (streaming in the real adapter, bounded transient retry, labelled token
estimates), T-117 R-1 (refuse a non-loopback bind), K-23, K-22.

Not closed this round: T-115 (push unavailable), T-106/T-107 (React dashboard/Tauri shell), T-108-T-111 (voice/vision/agents/automation), live vendor verification of NVIDIA/Gemini calls. Native desktop shell, streaming chat via local stub, memory injection, onedir app and no-temp installer were verified (T-121/T-122).

---

## Mark VII (v2.0.0) — known limitations

State as of 2026-12-28, after the Mark VII cockpit release. These are real, documented limits of
the shipped code — not a wish list. Planned work is tracked in the roadmap of
[`README.md`](README.md) and [`docs/BENCHMARK.md`](docs/BENCHMARK.md).

| ID | Limitation | Impact | Planned fix |
| --- | --- | --- | --- |
| K-40 | MCP client exists only in the native desktop shell (stdio) | The web core cannot call MCP servers; its tools are the 11 built-ins | Expose the MCP registry through `/api/v1` and the cockpit tool catalog |
| K-41 | No voice in the web cockpit | Push-to-talk / speak replies live in the desktop shell (Windows speech; STT unverified here, see K-29) | Web Speech API push-to-talk + TTS in the cockpit |
| K-42 | `run_python` is not an OS sandbox | `python -I` in a fresh temp dir with reduced env and 10 s timeout, but the subprocess can still reach the network; disabled in frozen packaged builds. The high-risk approval gate is the control | Optional subprocess/Job Object or container isolation |
| K-43 | Retrieval is BM25 only; knowledge has no incremental re-index | Good keyword recall with zero dependencies; paraphrased or semantic queries may be missed; editing a document means delete + re-add | Optional local embedding index alongside BM25; document update endpoint |
| K-44 | Single-user by design | One bearer token, no accounts, roles or per-session ownership; loopback only (see K-20, K-24) | Out of scope for the personal cockpit |
| K-45 | Artifacts have no version history | `workspace_write` overwrites a file in place; no snapshots or sharing links | Snapshot each write in SQLite and expose revisions |
| K-46 | Automations are prompt schedules only | `once` / `interval` / `daily` runs; no event triggers (file change, webhook) and no visual workflow graph | Add a `watch` schedule type and trigger sources |
| K-47 | Live vendor APIs not exercised in this environment | NVIDIA / Gemini / Ollama / LM Studio adapters are covered by mock-transport tests, the local OpenAI-compatible stub and a probe endpoint; a live vendor key was not used for verification | Run one live turn per vendor on a machine with keys |
| K-48 | English-only, dark-only cockpit | No i18n framework or light theme | Add a string table and theme tokens if requested |
| K-49 | No licence file in the repository | Others may not know under what terms they can reuse the code | Owner decision — MIT or Apache-2.0 recommended |
| K-50 | Legacy unversioned routes remain (see K-14) | `/chat`, `/conversations*`, `/providers`, `/health` coexist with `/api/v1` | Deprecation notice once clients have migrated |
