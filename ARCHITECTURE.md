# Architecture

## Scope of this document

This describes **what exists in the repository today**. JARVIS has no architect-authored
specification checked in yet: the workspace was an empty folder at the start of this work.
The layout below follows the stack named in the project brief (Python, FastAPI, Pydantic,
SQLite, WebSockets, pytest; React/TypeScript/Tauri for later phases) and is deliberately
small enough to extend rather than rewrite.

**Open gap:** if the Chief Architect's `ARCHITECTURE.md` differs from this shape, it wins;
this file must then be reconciled before Phase 2 starts.

## Layout

```
backend/
  jarvis/
    config.py                typed settings from env (JARVIS_*)
    events.py                in-process event bus, WebSocket fan-out
    routing.py               model string -> (provider, model)
    api.py                   FastAPI app factory, routes, WS endpoint
    providers/
      base.py                Provider protocol, Message/ChatRequest/ChatResponse, ProviderError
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
2. **No silent misrouting.** A bare model name is only sent to a provider that advertises it,
   or to the sole configured provider. With several providers and an unadvertised name the
   caller gets a `400` telling them to use `provider/model`.
3. **The event bus never blocks the request path.** Slow WebSocket subscribers drop events
   (counted in `EventBus.dropped`) instead of stalling chat.
4. **Secrets are environment-only and never serialised.** `api_key` is not in any response
   model, log line or error string.

## Planned layers (not built)

| Layer | Intended module | Notes |
| --- | --- | --- |
| Persistence | `jarvis/memory.py` | SQLite: conversations, messages, facts; SQL migrations |
| Streaming | `api.py` + provider `stream()` | SSE and WS token streaming |
| Agents & tools | `jarvis/agents/`, `jarvis/tools/` | registry + typed tool schemas + permission gates |
| Perception | `jarvis/perception/` | STT/TTS, wake word, screen capture |
| Frontend | `frontend/` | React + TypeScript dashboard, talks to the same API |
| Desktop shell | `src-tauri/` | Tauri; requires the Rust toolchain |

Each of these is a separate phase with its own tests, per
[DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md).
