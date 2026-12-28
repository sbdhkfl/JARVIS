# Architecture

## Scope of this document

This file summarizes **what exists in the repository today** (JARVIS **v2.0.0 / Mark VII**).
The detailed module boundaries, versioned API, provider capabilities, logical data model,
security rules, agent protocol and the Mark VII internals are documented in
[`docs/architecture/README.md`](docs/architecture/README.md),
[`docs/architecture/mark-vii.md`](docs/architecture/mark-vii.md),
[`docs/api/v1.md`](docs/api/v1.md) and the related specifications in `docs/architecture/`.

The implementation stack is Python 3.11+, FastAPI, Pydantic, HTTPX, SQLite (stdlib `sqlite3`) and
pytest, with a zero-build single-file web cockpit served by the backend and a PySide6 desktop
shell for Windows. See [`DECISIONS.md`](DECISIONS.md) and the ADRs for decision history.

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
    security.py              loopback middleware, Host/Origin checks, rate limits, WS tickets
    storage.py               SQLite persistence (schema v2; migrations 1 -> 2)
    runs.py                  durable runs lifecycle
    api.py                   FastAPI app factory, legacy + /api/v1 routes, SSE, WS endpoint
    assistant.py             agentic chat orchestrator (SSE, tools, approvals, mem, RAG)
    tools.py                 11 built-in tools with JSON schema + risk tiers
    agents.py                7 built-in agents + custom agent CRUD
    knowledge.py             tokenizer, chunker, BM25 index
    automation.py            TaskScheduler, schedule validation, next-run computation
    export.py                Markdown / JSON workspace export
    web/index.html           self-contained Mark VII cockpit (inline CSS/JS/SVG, ~324 KB)
    desktop/                 PySide6 Windows shell: voice, vision, skills, MCP servers
    providers/
      base.py                Provider protocol, ProviderDescriptor, request/response models
      openai_compat.py       OpenAI wire format (NVIDIA, OpenAI, Ollama, LM Studio, vLLM, ...)
      gemini.py              native Google Gemini adapter
      registry.py            name -> provider, built from settings + provider settings file
  tests/                     pytest suite (337 tests)
```

## Request flow — legacy chat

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

## Request flow — agentic chat (Mark VII)

```
POST /api/v1/assistant/chat  (stream=true → text/event-stream)
  -> api.v1_assistant_chat
  -> AssistantOrchestrator.stream(AssistantRequest)
       1. resolve agent + model, load/create conversation, build history window
       2. "Remember that..." capture → memory.saved
       3. BM25 knowledge retrieval → [K1..K4] passages; memory context (pinned + relevant)
       4. stream model deltas → assistant.delta
       5. tool call JSON → validate → approval gate (ask mode) → tool.started/completed
          → feed "TOOL RESULT for <tool>" back → repeat (max 5 steps)
       6. persist assistant message + metadata (sources, memories, tool_trace, usage, model)
       7. assistant.completed → done
```

Tool approvals are resolved through `POST /api/v1/approvals/{approval_id}`; cancellation through
`POST /api/v1/assistant/cancel/{run_id}`. Scheduled tasks run through the same orchestrator via
`TaskScheduler` (`automation.py`) with `approval_mode="auto"`.

## Design rules applied

1. **One adapter shape, many vendors.** OpenAI chat-completions covers OpenAI, NVIDIA API,
   Ollama, LM Studio, vLLM, llama.cpp server and OpenRouter; Gemini has a native adapter behind
   the same `Provider` protocol.
2. **No silent misrouting.** A bare model name resolves only when exactly one configured
   provider advertises it (or exactly one provider exists); ambiguous names are rejected and
   require `provider/model`.
3. **The event bus never blocks the request path.** Slow WebSocket subscribers drop events
   (counted, not queued unboundedly). The assistant stream is its own SSE channel.
4. **Errors and secrets are bounded.** Upstream HTTP bodies are never copied into API responses,
   events or logs; provider descriptors expose hostname+port only; API keys are never returned.
5. **Capabilities are declared per model with provenance** (`adapter_static` / `probe` /
   `provider_metadata` / `user_override`; `verified` / `reported` / `unknown`), per
   `docs/architecture/provider-contract.md`.
6. **Tools are untrusted proposals.** The model can only propose a tool call; the runtime
   validates the name against the agent's belt and the JSON-schema arguments, enforces the risk
   tier and asks for approval when required.
7. **Local data is plain and portable.** SQLite file + JSON provider settings + a workspace
   folder; Markdown/JSON export; nothing leaves the machine unless the user configures a remote
   provider or tool.
8. **The cockpit is one file.** No build step, no CDN, no external fonts or scripts: the UI is
   regenerated into `backend/jarvis/web/index.html` from source parts and served with
   `cache-control: no-store`.

## Layers (as built)

| Layer | Module(s) | Notes |
| --- | --- | --- |
| Transport | `api.py`, `security.py` | Legacy + `/api/v1` routes, SSE, WebSocket events, loopback hardening |
| Orchestration | `assistant.py`, `automation.py`, `runs.py` | Agent loop, approvals, scheduler, durable runs |
| Tool runtime | `tools.py` | 11 tools, risk tiers, SSRF/path guards, Python sandbox directory |
| Domain services | `agents.py`, `knowledge.py`, `export.py` | Agent registry, BM25 RAG, exports |
| Persistence | `storage.py` | SQLite schema v2 with additive migrations and retention sweeps |
| Providers | `providers/` | OpenAI-compatible + native Gemini adapters, registry, settings store |
| Clients | `web/index.html`, `desktop/` | Single-file web cockpit; native PySide6 shell with voice/vision/skills/MCP |

## Planned layers (not built)

| Layer | Notes |
| --- | --- |
| MCP in the web core | Desktop shell has MCP over stdio; expose it through `/api/v1` next |
| Browser voice | Web Speech API push-to-talk / TTS in the cockpit |
| Hybrid retrieval | Optional embedding index alongside BM25 |
| Artifact versioning | Snapshot history per workspace write |
| Event triggers | File-change / webhook-started automations |

Each of these is tracked in the roadmap section of [`README.md`](README.md) and
[`docs/BENCHMARK.md`](docs/BENCHMARK.md).
