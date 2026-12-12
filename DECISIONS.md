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
**Decision.** `provider/model` is explicit; a bare model must be advertised by a provider, or
be resolvable because exactly one provider is configured. Otherwise `400`.
**Tradeoff.** Users with several providers must name the provider when they use a model that
is not in the config's `models` list. Clear error message mitigates it.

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
