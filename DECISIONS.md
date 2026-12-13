# Decisions

ADRs are short: context, decision, tradeoff. The Chief Architect can override any of these;
overrides should be recorded here rather than applied silently.

## ADR-001 — OpenAI-compatible wire format as the first provider adapter

**Context.** JARVIS must reach many providers (local and cloud) with the least duplicated code.
**Decision.** Implement one adapter against `POST {base_url}/chat/completions`. OpenAI, Ollama
(`/v1`), LM Studio, vLLM, llama.cpp server and OpenRouter all speak it.
**Tradeoff.** Lossy for vendors whose native API differs (Anthropic messages, Gemini
`generateContent` — both reachable through their OpenAI-compatible endpoints today, with some
feature gaps). Native adapters come in T-104.

## ADR-002 — App factory with injected providers

**Context.** Tests must not hit the network, and multiple instances must coexist.
**Decision.** `create_app(settings=None, providers=None)`; production builds the registry from
env, tests inject fakes.
**Tradeoff.** One extra parameter, and the app is not importable as a single global with fixed
config — acceptable, `jarvis.api:app` still provides the default instance for uvicorn.

## ADR-003 — Routing never guesses across vendors

**Context.** Silent misrouting sends a user's prompt to the wrong vendor under the wrong key.
**Decision.** `provider/model` is explicit. A bare model resolves only when exactly one
advertised provider offers it, or when exactly one provider is configured at all. A name
advertised by several providers is an error requiring `provider/model`; config order is never a
tie-break (enforced by T-112 after ARCH-R01).
**Tradeoff.** Users with several providers must qualify models that are not uniquely advertised.
Clear error message mitigates it.

## ADR-004 — Event bus drops instead of blocking

**Context.** An in-process pub/sub can be blocked by one slow consumer.
**Decision.** Per-subscriber bounded queue (256); on overflow the newest event is dropped and
counted; the publisher never awaits.
**Tradeoff.** A slow client can miss events. When at-least-once delivery matters (persistence,
agent traces) the bus will need a durable log (T-102).

## ADR-005 — Pydantic models for settings, plain dataclasses for the provider contract

**Context.** Settings are a trust boundary (env, possibly user-edited); provider messages are
internal and hot.
**Decision.** Validate settings with Pydantic; keep `Message`/`ChatRequest`/`ChatResponse` as
frozen dataclasses.
**Tradeoff.** Two styles in one codebase; justified by validation needs on one side and zero
overhead on the other.

## ADR-006 — Windows `.venv`, editable install via `pyproject.toml`

**Decision.** Dependencies are installed into a project-local `.venv`;
`pip install -e ".[dev]"` works from the repo root with setuptools, `package-dir = {"" = "backend"}`
and a `[tool.mypy]` config. Nothing is published or deployed.
**Tradeoff.** the editable install is what CI uses, so packaging cannot silently rot — but the
package is still local-only and untested on Linux/macOS until T-115 runs.

## ADR-007 — Begin with a modular monolith

**Decision owner:** Chief Architect. **Status:** Accepted; team review requested.

Start with one local backend process organized into explicit transport, application/domain,
provider/tool/platform adapter and persistence modules. Split a module into another process
only when a concrete isolation, lifecycle, reliability or scaling requirement justifies it.

**Tradeoff.** This keeps local deployment and testing simpler and reduces network surfaces,
but requires dependency boundaries, bounded work, cancellation and worker isolation to avoid
coupling or process contention. Full context and alternatives: [`docs/decisions/ADR-007-modular-monolith.md`](docs/decisions/ADR-007-modular-monolith.md).

## ADR-008 — Capability metadata is adapter-static by default, overrides are reported

**Context.** `docs/architecture/provider-contract.md` requires per-model capability records with
provenance; nothing may claim a capability the adapter cannot deliver.
**Decision.** Each capability is `true`/`false`/`null` plus evidence. Defaults come from the
adapter (`adapter_static`, `verified`): streaming, vision, embeddings, tool calling, structured
output and audio are `false` today because the adapter does not implement them. A config
override is recorded as `user_override`/`reported` and is never presented as verified.
**Tradeoff.** Capability-aware routing (T-105) cannot select a "streaming" model until an
adapter implements streaming — the honest state, not a blocker.

## ADR-009 — `/api/v1` is added beside the legacy routes, not instead of them

**Context.** `docs/api/v1.md` defines the target contract (`/api/v1`, error envelope, runs) but
also forbids silently changing existing response formats.
**Decision.** v1 lives under `/api/v1` with the contract envelope; `/health`, `/providers`,
`/chat` and `/ws/events` keep their current shapes until a documented deprecation period ends.
No v1 chat route is invented: the contract defines `/runs`.
**Tradeoff.** Two surfaces to maintain briefly; the alternative (breaking local clients) is worse.

## ADR-010 — Upstream provider bodies never cross the adapter boundary

**Context.** ARCH-R02: provider/proxy error bodies can echo prompt text, account ids or tokens.
**Decision.** The adapter maps failures to `ProviderError(message, code, retryable,
upstream_status)` where the message contains at most the provider name and HTTP status. The API
returns that safe message; `chat.failed` events carry only `provider`, `model`, `code`,
`retryable`, `upstream_status`.
**Tradeoff.** Less debugging detail from upstream. If diagnostics are needed later, add an
opt-in, redacted debug channel — never the raw body in default paths.

## ADR-011 — Client token is mandatory outside an explicit dev flag, not a substitute for pairing

**Context.** ARCH-R03 requires authorization before any exposure; the architecture sanctions a
"per-install client token" for privileged routes while a pairing design is pending.
**Decision (updated 2026-12-12, supersedes the opt-in wording).** `JARVIS_CLIENT_TOKEN` is
**required at startup** on all privileged routes (health stays open); `load_settings()` refuses to
start without it unless `JARVIS_DEV=1`, which bypasses authentication for development only.
It does not enforce a loopback socket bind. T-117 now rejects non-loopback peers and validates
local Host/Origin, but the operator must still bind to `127.0.0.1`; remote pairing is not
implemented. Constant-time comparison, no echo, no logging. Programmatic `Settings()` defaults to
dev mode so tests and embedded use stay simple; a real server goes through `load_settings()`.
**Tradeoff.** First run now needs one token, or an explicit dev flag. That friction is the point:
the old default let any local process spend the user's credits. T-117's local Host/Origin checks,
rate limits and browser ticket are implemented; remote pairing and socket-bind enforcement remain
open before any exposure beyond a trusted local machine.

### T-117 decision — Remote API access stays disabled until explicit pairing

**Context.** A per-install bearer token is not a user identity, browsers cannot attach that token
to WebSocket handshakes, and an operator may accidentally bind the service to a public interface.
**Decision.** Accept API and WebSocket traffic only from loopback peers with local matching
Host/Origin values. Apply bounded per-peer rate/concurrency limits. Browser WebSockets obtain a
30-second one-use ticket from a bearer-protected endpoint; the ticket is peer-bound and sent via a
WebSocket subprotocol, not a URL. Refuse all non-loopback peers until a separately reviewed pairing
flow and bind enforcement exist. Operators must still bind Uvicorn to `127.0.0.1` and must not
expose the service through a proxy.
**Tradeoff.** No LAN/remote use is supported yet; the request guard cannot prevent a socket from
listening on a public interface. The simple local ticket does not establish per-user or session
ownership.

## ADR-012 — Runs are in-memory, terminal-safe and idempotent

**Context.** The v1 contract defines `/runs` but no data model is settled; ARCH's final sync asked
for `Idempotency-Key` in the first slice and accepted in-memory state before T-102 persistence.
**Decision.** `RunStore` holds runs and their event history in process memory. A run is one
asyncio task; terminal states are immutable; events use a versioned envelope and the SSE stream
emits keepalives and ends after the terminal event. `Idempotency-Key` is mandatory (8–128 chars);
a replay returns the first run with `idempotent-replay: true`, and the same key with a different
body is `409`. Required capabilities are checked before the provider is called.
**Tradeoff.** A restart loses queued/running/finished runs and retention is unbounded (K-18), and
SSE cannot resume from `Last-Event-ID` (K-19). Accepted because persisting runs before the data
model is settled would bake in the wrong schema; T-102 replaces this store.

## ADR-014 — Ambiguous model + a required capability: narrow, never guess

**Context.** The `ModelRouter` docstring promised that the routing order never guesses a bare,
ambiguous model name (ADR-003). A capability-aware caller then cannot express "any provider that can
do streaming for model X", which is the normal client request. The QA contracts
(`docs/qa/PHASE1_TEST_STRATEGY.md`, `docs/qa/PHASE1_ACCEPTANCE.md`) also assume a filter. The code
had no filter (found by ARCH while reviewing the CI property test): with two providers advertising
`shared`, a request requiring `streaming` raised `RouterError` even when exactly one provider
supported it.

**Decision.** `resolve(model, required, allow_guess=False)` gets a narrow exception: when the bare
name is ambiguous **and** `required` is non-empty, the providers that can serve *all* required
capabilities are considered; exactly one → that provider. Zero or several → the same ambiguity
`RouterError`. A bare name **without** `required` is still never guessed, and qualified
`provider/model` names stay capability-checked. `allow_guess` is internal (no API field): the API
passes `allow_guess=True` because it has already validated the capability names and owns the
`capability_*` error mapping.

**Tradeoff.** Two ways to reach the same model string; documented here and in the module docstring,
and covered by three tests (with/without requirement, qualified name). Slightly more router code in
exchange for not forcing clients to know provider names.

## ADR-015 — CI must not assert a weaker rule than the product

**Context.** While porting the suite to CI (T-115), ARCH read the two Hypothesis property tests in
`test_phase1_adversarial.py`. They encode the assumption "an ambiguous bare model is resolved by
capabilities". That assumption is the *narrow* ADR-014 behaviour, not the general one: with no
capability requirement, ambiguity must fail. They also could never have passed on the Ubuntu legs
where Hypothesis is installed. The product code was quiet only because every adapter capability is
`false` (ADR-008), so a capability filter could never have been exercised: green tests over dead
code.

**Decision.** (1) Test code may not claim a guarantee the product does not provide; a property test
asserts the *safety* clause (never route to a provider lacking a required capability) and the
ambiguity rule, not a convenience behaviour. (2) When a contract document (QA strategy) describes
a behaviour the code does not have, the code is fixed to match the contract rather than the
contract being relaxed — here ADR-014. (3) `FakeProvider` reports declared support as
`confidence="reported"` (`capabilities.test_only_capabilities`), because no model can be trusted
yet; otherwise a test would assert the *unverified* case while claiming the verified one (ADR-008).

**Tradeoff.** Tests are slightly longer and the router gained an internal flag. In exchange the
capability filter is now proven on Windows, and a future adapter that flips `streaming` to `true`
will not be the first code path to exercise it.

## ADR-016 — Remote exposure is not a feature yet; the app stays loopback-only

**Context.** T-117 closed the local attack surface (peer/Host/Origin checks, rate and concurrency
limits, one-use WS tickets) but three items from `SECURITY_REVIEW.md` stay open: OS-level loopback
bind enforcement, a pairing flow for non-loopback use, and proxy handling (`X-Forwarded-For`,
Host rewriting). Each one assumes an answer to "is remote access a product requirement?". Nothing
in the plan says it is.

**Decision.** Remote access is **not** scheduled. (1) `T-117` R-1 (refuse to start on a
non-loopback bind) is the only item to implement, because it removes a footgun without assuming a
product. (2) Pairing (R-2) and proxy support (R-3/R-4) stay unimplemented and listed in
`KNOWN_ISSUES.md` until a product decision is recorded here. (3) No phase 2–6 feature may require
a non-loopback bind to work.

**Tradeoff.** Remote control (phone, second machine) is impossible for now. That is the honest
state of the security model: the API authenticates a *local* client, it does not defend a
network-exposed service.

## ADR-013 — Phase 1 order: T-102 → T-101 → T-104

**Context.** Of the three remaining Phase 1 tasks, persistence is the seam every later feature
depends on, streaming gates the first UI and the capability record, and the native Anthropic/Gemini
adapters add fidelity for vendors already reachable through the compatible adapter.
**Decision.** Persistence (SQLite via stdlib `sqlite3` behind a port with ordered migrations; closes
K-18/K-19/K-20) first, streaming second, native adapters third — and native adapters use `httpx`,
not vendor SDKs, with no new runtime dependencies for any of the three.
**Tradeoff.** Streaming (the most visible demo) waits; native fidelity (K-07) waits longer. Full
rationale, the T-104 constraints and the open items: [`docs/decisions/ADR-013-phase1-work-order.md`](docs/decisions/ADR-013-phase1-work-order.md).

## ADR-017 — T-101/T-104 implementation choices: streaming semantics, retry, token estimates

**Context.** Implementing streaming (T-101) and the adapter fidelity work (T-104) forced six
choices a reviewer should not have to reverse-engineer from the diff.

**Decisions.**

1. **Streaming is a request flag, not a separate endpoint.** `POST /api/v1/runs` accepts
   `stream: bool = false`. When true, the run's deltas are emitted as `run.delta` events on the
   existing `GET /runs/{id}/events` stream and on the WebSocket fan-out: one transport, one way to
   read a run. `stream: true` adds `streaming` to the required capabilities, so routing and the
   capability gate are reused unchanged (and an ambiguous bare model narrows by capability,
   ADR-014). The flag is part of the request fingerprint, so replaying an `Idempotency-Key` with a
   different flag is a `409`, not a silent behaviour change.
2. **A streamed answer is also a stored answer.** The snapshot `GET /runs/{id}` returns `events`
   (the replay) as well as `result`. Without it a streamed answer would be unreadable once the
   stream ended; with it the SSE stream is a live view of data that is already durable (T-102).
3. **The timeout applies between chunks, and partials are kept.** A vendor that trickles tokens
   must not be killed by a total-duration deadline, so the run's backstop reschedules on every
   chunk (the adapter still owns its per-request timeout). When a stream fails mid-answer, the text
   already streamed stays in `run.delta` events and is also returned as `error.partial_content`,
   so the user keeps what they saw. Failures still carry stable codes only (T-113).
4. **Capability evidence: implemented is not verified.**
   `capabilities_for(..., implemented={...}, unverified={...})` reports our own streaming code path
   as `supported: true` with `adapter_static`/`reported`, never `verified`, because no real vendor
   stream has been observed yet (ADR-008). The other capabilities are `reported` too. An explicit
   user override wins over both.
5. **Retry is narrow.** The adapter retries **only** HTTP 429 (transient upstream pressure), at
   most once (`max_retries=1`, backoff 0.25 s doubling, capped at 2 s) and only when the request
   body is at most 64 KiB, because re-sending a large conversation costs as much as the failure.
   5xx is **not** retried: the request may already have reached the model, and the run API's
   Idempotency-Key is the product-level retry, not ours. Surfaced errors keep only the provider
   name and HTTP status (T-113).
6. **Missing usage is estimated, and labelled.** When a gateway reports no token usage the adapter
   records `prompt_tokens_estimated` / `completion_tokens_estimated` (4 characters per token);
   measured fields are never mixed with estimates, and estimates are omitted when the gateway
   reports the real numbers.

**Tradeoff.** `stream` adds one field to the request contract and one event type to the stream;
`partial_content` makes a failed run's payload larger but keeps the user's text. The estimate keys
are a documented heuristic instead of a tokenizer dependency (ADR-013: no new runtime dependency).
Retry improves resilience against 429 only; a flaky 5xx gateway still fails the run, and the client
retries with the same Idempotency-Key.

