# JARVIS

Personal AI assistant. This repository contains the Phase 0 core backend plus selected Phase 1
slices (capability routing, the runs API, and local request hardening). Most product features—
voice, vision, memory, agents, automation, dashboard, desktop shell—are still tracked in
[TASKS.md](TASKS.md) and are **not implemented yet**.

## Status at a glance

| Area | State |
| --- | --- |
| FastAPI app with `/health`, `/providers`, `/chat`, `/ws/events` | working, tested (legacy surface, kept unchanged) |
| `/api/v1` foundation: health, providers, models, error envelope, correlation ids | working, tested |
| Universal provider adapter (OpenAI-compatible: OpenAI, Ollama, LM Studio, vLLM, OpenRouter, …) | working, tested |
| Model routing (`provider/model`, unique bare model, default model) | working, tested; ambiguous bare names are rejected |
| Per-model capability records with provenance | working (currently adapter-static `false` for streaming/vision/tools) |
| Event bus with WebSocket fan-out | working, tested |
| Chat streaming | not started |
| Runs API (`POST /api/v1/runs`, SSE events, cancel) | working, tested; state is in-memory (restart loses it) |
| Memory / SQLite persistence | not started |
| Voice, vision, perception | not started |
| Agents, tools, automation | not started |
| React dashboard, Tauri shell | not started (Rust toolchain not installed on this machine) |
| Bearer client-token auth | required on privileged routes at startup unless `JARVIS_DEV=1`; health stays open |
| Local request hardening | loopback-peer + Host/Origin checks, bounded per-peer rate/concurrency limits, one-use browser WebSocket tickets; socket-bind enforcement and remote pairing are not implemented—do not expose directly or through a proxy |

## Requirements

- Python 3.11+ (verified on 3.13.14)
- No database or API key required to start

## Quick start

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# one provider, any OpenAI-compatible endpoint
$env:JARVIS_PROVIDERS='[{"name":"ollama","base_url":"http://localhost:11434/v1","models":["llama3.2"]}]'
$env:JARVIS_DEFAULT_MODEL="llama3.2"

# Generate a fresh token; JARVIS_DEV=1 bypasses auth but does not enforce the bind address.
$env:JARVIS_CLIENT_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"

.\.venv\Scripts\python.exe -m uvicorn jarvis.api:app --app-dir backend --host 127.0.0.1 --port 8000
```

```powershell
curl http://127.0.0.1:8000/health
# {"status":"ok","version":"0.1.0","providers":["ollama"],"event_subscribers":0}

curl -X POST http://127.0.0.1:8000/chat -H "content-type: application/json" `
  -H "authorization: Bearer $env:JARVIS_CLIENT_TOKEN" `
  -d '{"messages":[{"role":"user","content":"hello"}]}'
# {"content":"...","model":"llama3.2","provider":"ollama","usage":{}}
```

## Configuration

All configuration is environment based; nothing is read from files, nothing is logged.

| Variable | Meaning |
| --- | --- |
| `JARVIS_PROVIDERS` | JSON array of `{"name", "base_url", "api_key"?, "models"?, "display_name"?, "capabilities"?}` |
| `JARVIS_DEFAULT_MODEL` | Model used when a request omits `model`; `provider/model` or a bare name |
| `JARVIS_REQUEST_TIMEOUT` | Per-request timeout in seconds (default `60`) |
| `JARVIS_CLIENT_TOKEN` | Bearer token (≥32 chars) for privileged routes; **required at startup** unless dev mode is on; `/health` and `/api/v1/health` stay open |
| `JARVIS_DEV` | `1` bypasses bearer auth for development; request middleware still refuses non-loopback peers. It does **not** enforce the Uvicorn socket bind; bind to `127.0.0.1` and do not expose through a proxy |
| `JARVIS_RATE_LIMIT_PER_MINUTE` | Per-peer token-bucket rate limit (default `120`; range 1–10000) |
| `JARVIS_MAX_CONCURRENT_REQUESTS` | Maximum in-flight requests per peer (default `20`; range 1–1000) |

Base URLs must be plain `http(s)` endpoints: credentials in the URL, query strings, fragments
and invalid ports are rejected. Per-model capabilities can be declared when you know more than
the adapter does:

```json
[{
  "name": "ollama",
  "base_url": "http://localhost:11434/v1",
  "models": ["llama3.2"],
  "capabilities": {"llama3.2": {"streaming": true, "vision": false}}
}]
```

Declared capabilities are reported with `source: "user_override"` and `confidence: "reported"`;
anything omitted keeps the adapter's own `adapter_static` value (`false` for features this
adapter does not implement).

With no providers configured the API still starts; `/chat` returns `503` and
`/api/v1/health` reports `degraded`.

## API

`/api/v1` follows the contract in [docs/api/v1.md](docs/api/v1.md):

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/api/v1/health` | `status`, `version`, `ready`, subsystem summary (provider count, event subscribers, dropped events) |
| GET | `/api/v1/providers` | provider descriptors: type, adapter version, endpoint kind, safe host — no credentials |
| GET | `/api/v1/models?provider_id=` | model ids with per-model capability records and evidence |
| POST | `/api/v1/ws-ticket` | bearer-protected, 30-second one-use peer-bound browser WebSocket ticket |
| POST | `/api/v1/runs` | start a chat run; requires an `Idempotency-Key` header; `202` with `events_url` and `cancel_url` |
| GET | `/api/v1/runs/{id}` | run state (`queued`/`running`/`succeeded`/`failed`/`cancelled`/`timed_out`) and result |
| GET | `/api/v1/runs/{id}/events` | SSE stream: `run.started`, `run.completed`, `run.failed`, `run.cancelled` |
| POST | `/api/v1/runs/{id}/cancel` | idempotent cancel; `202` |

v1 errors use the contract envelope:
`{"error": {"code", "message", "retryable", "correlation_id"}}`; every response carries an
`x-correlation-id` header.

Legacy routes (unchanged, to be deprecated on a documented schedule):

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/health` | status, version, provider names, live event subscribers |
| GET | `/providers` | `[{"name", "models"}]` |
| POST | `/chat` | `{messages, model?, temperature?, max_tokens?}` → `{content, model, provider, usage}`; `400` unroutable/ambiguous model, `502` provider failure, `503` no providers; limits: 200 messages, 400k chars total |
| WS | `/ws/events` | JSON events: `chat.completed`, `chat.failed`, `keepalive`; browser clients use `/api/v1/ws-ticket` and the `jarvis.events.v1` + `jarvis.ticket.*` subprotocols |

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Current result and evidence: [TEST_REPORT.md](TEST_REPORT.md) (178 passing; ruff and mypy clean).

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — module layout and data flow
- [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) — phase order
- [TASKS.md](TASKS.md) — task tracker
- [IMPLEMENTATION_LOG.md](IMPLEMENTATION_LOG.md) — what changed, when
- [DECISIONS.md](DECISIONS.md) — architectural decisions and tradeoffs
- [SECURITY_REVIEW.md](SECURITY_REVIEW.md) — security posture
- [KNOWN_ISSUES.md](KNOWN_ISSUES.md) — open limitations
- [COLLABORATION_LOG.md](COLLABORATION_LOG.md) — multi-agent handoffs
