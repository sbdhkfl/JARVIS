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

## ADR-006 — Windows `.venv`, no packaging step yet

**Decision.** Dependencies installed into a project-local `.venv`; `pyproject.toml` exists for
future `pip install -e .` but nothing is published or deployed.
**Tradeoff.** CI and Linux verification still pending (K-11).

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

## ADR-011 — Static client token is opt-in, not a substitute for pairing

**Context.** ARCH-R03 requires authorization before any exposure; the architecture sanctions a
"per-install client token" for privileged routes while a pairing design is pending.
**Decision.** `JARVIS_CLIENT_TOKEN` enables bearer auth on all privileged routes (health stays
open). Unset means open on loopback, which is the documented local dev mode, not a claim of
security. Constant-time comparison, no echo, no logging.
**Tradeoff.** Open by default keeps first-run friction low but means any local process can call
`/chat`; T-117 (Host/Origin checks, rate limits, pairing) must land before the app is exposed
beyond a trusted local machine or ships to non-technical users.
