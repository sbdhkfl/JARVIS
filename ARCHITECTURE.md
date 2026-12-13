# Architecture

## Scope of this document

This file summarizes **what exists in the repository today**. The workspace began empty, but now has a Phase 0 Python/FastAPI backend and a separate target architecture specification. The detailed modular boundaries, versioned API, provider capabilities, logical data model, security rules, and agent protocol are documented in [`docs/architecture/README.md`](docs/architecture/README.md), [`docs/api/v1.md`](docs/api/v1.md), and the related specifications in `docs/architecture/`.

The implementation stack currently uses Python, FastAPI, Pydantic, HTTPX and pytest. SQLite, React/TypeScript, and Tauri are tracked as implementation proposals/tasks, not settled architecture decisions. See [`DECISIONS.md`](DECISIONS.md) and the ADRs for decision status.

## Layout

```
backend/
  jarvis/
    config.py                typed settings from env (JARVIS_*)
    capabilities.py          per-model capability records + evidence
    errors.py                stable error codes, envelope, request handlers
    urls.py                  base-URL hardening (no credentials/query/fragment)
    events.py                in-process event bus, WebSocket fan-out
    routing.py               model string -> (provider, model)
    api.py                   FastAPI app factory, legacy + /api/v1 routes, WS endpoint
    providers/
      base.py                Provider protocol, ProviderDescriptor, Message/ChatRequest/ChatResponse, ProviderError
      openai_compat.py       OpenAI wire format (covers most vendors + local runtimes)
      registry.py            name -> provider, built from settings
  tests/                     pytest suite (unit + API + provider via httpx.MockTransport)
```

## Request flow

```
POST /chat
  -> ChatIn validation (Pydantic)
  -> ModelRouter.resolve(model)          routing.py
       provider/model  -> registry.get(provider)
       bare model      -> provider advertising it
       no model        -> JARVIS_DEFAULT_MODEL
  -> Provider.chat(ChatRequest)          providers/*.py
  -> EventBus.publish("chat.completed")  events.py
  -> ChatOut
```

`ProviderError` becomes HTTP `502` and publishes `chat.failed`. Unroutable models become
`HTTP 400`; zero configured providers becomes `HTTP 503`.

## Design rules already applied

1. **One adapter shape, many vendors.** OpenAI chat-completions is supported by OpenAI,
   Ollama (`/v1`), LM Studio, vLLM, llama.cpp server and OpenRouter. That gives the broadest
   provider coverage with one file; vendor-specific adapters (Anthropic, Gemini) slot in behind
   the same `Provider` protocol later.
2. **No silent misrouting.** A bare model name resolves only when exactly one configured
   provider advertises it, or when exactly one provider is configured at all. Names advertised
   by several providers are rejected with an ambiguity error that requires `provider/model`
   (T-112, after ARCH-R01).
3. **The event bus never blocks the request path.** Slow WebSocket subscribers drop events
   (counted in `EventBus.dropped`) instead of stalling chat. It is best-effort and not an audit log.
4. **Errors and secrets are bounded.** Upstream HTTP bodies are never copied into API responses,
   events or logs: adapters raise `ProviderError` carrying only provider name, upstream status,
   a stable code and retryability (T-113). Provider URLs may not embed credentials, query strings
   or fragments, and descriptors expose hostname+port only (T-114). API keys stay in environment
   configuration and never appear in responses.
5. **Capabilities are declared per model with provenance.** `supported` is `true`/`false`/`null`
   plus an evidence record (`adapter_static`/`probe`/`provider_metadata`/`user_override` and
   `verified`/`reported`/`unknown`), per `docs/architecture/provider-contract.md`.

## Planned layers (not built)

| Layer | Intended module | Notes |
| --- | --- | --- |
| Persistence | Storage port + adapter (module TBD) | Versioned local conversations, messages, memory and audit; storage engine requires an ADR |
| Streaming | `api.py` + provider stream port | SSE/WS or another transport after the run/event contract is reviewed |
| Agents & tools | Agent/tool modules (layout TBD) | Registry, typed schemas, independent permission checks, approvals and sandbox adapters |
| Perception | Platform/media adapters (layout TBD) | STT/TTS, camera/screen capture only with explicit consent and capability checks |
| Client | Cross-platform client (framework TBD) | Web/desktop UI consumes the same versioned API; evaluate accessibility and local API trust |
| Desktop shell | Packaging/platform adapter (technology TBD) | Tauri is a candidate task, not a settled choice; platform toolchain and security review required. Architect (2026-12-13): not needed yet — Tauri only for desktop-only capabilities (OS keychain, no attachable browser debug port, signed updates, tray/autostart, screen-capture consent); otherwise a PWA is the shell. See T-107 / B-002 |

Each of these is a separate phase with its own tests, per
[DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md).
