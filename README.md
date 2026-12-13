# JARVIS

Personal AI assistant. This repository contains the Phase 0 core backend plus the Phase 1 slices:
capability routing, the durable runs API, token streaming, SQLite persistence, provider adapter
fidelity and local request hardening. Most product features—
voice, vision, memory, agents, automation, dashboard, desktop shell—are still tracked in
[TASKS.md](TASKS.md) and are **not implemented yet**.

## Status at a glance

| Area | State |
| --- | --- |
| FastAPI app with `/health`, `/providers`, `/chat`, `/ws/events` | working, tested (legacy surface, kept unchanged) |
| `/api/v1` foundation: health, providers, models, error envelope, correlation ids | working, tested |
| Universal provider adapter (OpenAI-compatible: OpenAI, Ollama, LM Studio, vLLM, OpenRouter, …) | working, tested |
| Model routing (`provider/model`, unique bare model, default model) | working, tested; ambiguous bare names are rejected |
| Per-model capability records with provenance | working; streaming is `supported` as `reported` (implemented here, not yet observed from a real vendor), everything else `false` until an adapter implements it |
| Event bus with WebSocket fan-out | working, tested |
| Chat streaming (`stream: true`, `run.delta` events over SSE/WS) | working, tested |
| Runs API (`POST /api/v1/runs`, SSE events, cancel) | working, tested; runs are durable (SQLite) |
| Memory / SQLite persistence (runs, events, conversations, messages, retention) | working, tested; `facts` (long-term memory) is still out of scope (ADR-013) |
| Voice, vision, perception | not started |
| Agents, tools, automation | not started |
| React dashboard, Tauri shell | not started (Tauri deferred: PWA unless a desktop-only need is accepted) |
| Bearer client-token auth | required on privileged routes at startup unless `JARVIS_DEV=1`; health stays open |
| Local request hardening | loopback-peer + Host/Origin checks, bounded per-peer rate/concurrency limits, one-use browser WebSocket tickets, and `python -m jarvis` refuses a non-loopback bind; remote pairing and proxy support are not implemented—do not expose directly or through a proxy |

## Requirements

- Python 3.11+ (verified on 3.13.14)
- No database or API key required to start

---

## 🚀 Tutorials

### Tutorial 1: First Chat with Ollama (Local)

```powershell
# 1. Install Ollama and pull a model
winget install Ollama.Ollama
ollama pull llama3.2

# 2. Start Ollama server (in a separate terminal)
ollama serve

# 3. Set up JARVIS environment
cd C:\Users\sbdhk\Downloads\JARVIS
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 4. Configure JARVIS to use Ollama
$env:JARVIS_PROVIDERS='[{"name":"ollama","base_url":"http://localhost:11434/v1","models":["llama3.2"]}]'
$env:JARVIS_DEFAULT_MODEL="llama3.2"

# 4b. Dev mode (no auth required) - for local testing
$env:JARVIS_DEV=1

# 5. Start JARVIS (use the CLI launcher - it enforces loopback-only binding)
cd backend
..\.venv\Scripts\python.exe -m jarvis --port 8000
# Server starts on http://127.0.0.1:8000
```

**Test it:**
```powershell
# Health check
curl http://127.0.0.1:8000/health

# Simple chat (legacy endpoint)
curl -X POST http://127.0.0.1:8000/chat -H "content-type: application/json" `
  -d '{"messages":[{"role":"user","content":"Hello! What is 2+2?"}]}'
```

---

### Tutorial 2: Using the v1 Runs API (Production Pattern)

The v1 API uses **runs** with SSE streaming — the production-ready pattern.

```powershell
# 1. With auth (production mode - no JARVIS_DEV)
$env:JARVIS_CLIENT_TOKEN = "your-32-char-minimum-token-here"

# 2. Start server (same as above)
cd backend
..\.venv\Scripts\python.exe -m jarvis --port 8000

# 3. Create a run (idempotent - safe to retry)
$key = "my-chat-001"
$body = @{
  operation = "chat"
  model_id = "llama3.2"
  messages = @(@{role="user"; content=@(@{type="text"; text="Explain quantum computing simply"})})
  options = @{temperature=0.7; max_output_tokens=512}
  stream = $true
} | ConvertTo-Json -Depth 5

$response = curl -X POST http://127.0.0.1:8000/api/v1/runs `
  -H "Authorization: Bearer $env:JARVIS_CLIENT_TOKEN" `
  -H "Idempotency-Key: $key" `
  -H "Content-Type: application/json" `
  -d $body

$run = $response | ConvertFrom-Json
$runId = $run.run_id
$eventsUrl = $run.events_url

# 4. Stream the answer via SSE
curl -N -H "Authorization: Bearer $env:JARVIS_CLIENT_TOKEN" `
  "http://127.0.0.1:8000$eventsUrl"

# 5. Get final result
curl -H "Authorization: Bearer $env:JARVIS_CLIENT_TOKEN" `
  "http://127.0.0.1:8000/api/v1/runs/$runId"
```

---

### Tutorial 3: Multiple Providers with Capability Routing

```powershell
$env:JARVIS_PROVIDERS = @'
[
  {"name": "ollama", "base_url": "http://localhost:11434/v1", "models": ["llama3.2", "codellama"]},
  {"name": "openai", "base_url": "https://api.openai.com/v1", "api_key": "sk-...", "models": ["gpt-4", "gpt-3.5-turbo"]},
  {"name": "openrouter", "base_url": "https://openrouter.ai/api/v1", "api_key": "sk-or-...", "models": ["anthropic/claude-3-opus", "google/gemini-pro"]}
]
'@

$env:JARVIS_DEFAULT_MODEL = "ollama/llama3.2"

# Qualified model (explicit provider)
curl -X POST http://127.0.0.1:8000/chat -H "content-type: application/json" -H "Authorization: Bearer $env:JARVIS_CLIENT_TOKEN" `
  -d '{"messages":[{"role":"user","content":"code a python function"}],"model":"openai/gpt-4"}'

# Bare model (auto-routes to provider that advertises it)
curl -X POST http://127.0.0.1:8000/chat -H "content-type: application/json" -H "Authorization: Bearer $env:JARVIS_CLIENT_TOKEN" `
  -d '{"messages":[{"role":"user","content":"hello"}],"model":"llama3.2"}'

# Capability-gated routing (requires streaming capability)
curl -X POST http://127.0.0.1:8000/api/v1/runs -H "Authorization: Bearer $env:JARVIS_CLIENT_TOKEN" -H "Idempotency-Key: key-001" -H "Content-Type: application/json" `
  -d '{"operation":"chat","model_id":"llama3.2","messages":[{"role":"user","content":[{"type":"text","text":"stream this"}]},"stream":true,"required_capabilities":["streaming"]}'
```

---

### Tutorial 4: WebSocket Events (Real-time Monitoring)

```powershell
# 1. Get a browser-compatible WS ticket (30-second, one-use, peer-bound)
$ticketResp = curl -X POST http://127.0.0.1:8000/api/v1/ws-ticket -H "Authorization: Bearer $env:JARVIS_CLIENT_TOKEN"
$ticket = ($ticketResp | ConvertFrom-Json).events_subprotocol

# 2. Connect via WebSocket (use a WS client like websocat or browser JS)
# wscat -c "ws://127.0.0.1:8000/ws/events" -s "jarvis.events.v1" -s "jarvis.ticket.$ticket"
# Or in browser JS:
# const ws = new WebSocket("ws://127.0.0.1:8000/ws/events", ["jarvis.events.v1", "jarvis.ticket.$ticket"]);
# ws.onmessage = e => console.log(JSON.parse(e.data));
```

---

## Configuration Reference

All configuration is environment based; nothing is read from files, nothing is logged.

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `JARVIS_PROVIDERS` | Yes | — | JSON array of provider objects |
| `JARVIS_DEFAULT_MODEL` | No | — | Default model (`provider/model` or bare name) |
| `JARVIS_REQUEST_TIMEOUT` | No | `60` | Per-request timeout (seconds) |
| `JARVIS_CLIENT_TOKEN` | Prod | — | Bearer token (≥32 chars); **required at startup** unless `JARVIS_DEV=1` |
| `JARVIS_DEV` | Dev | `0` | `1` = bypass auth for local dev; still refuses non-loopback |
| `JARVIS_RATE_LIMIT_PER_MINUTE` | No | `120` | Token-bucket rate limit per peer (1–10000) |
| `JARVIS_MAX_CONCURRENT_REQUESTS` | No | `20` | Max concurrent requests per peer (1–1000) |
| `JARVIS_DB_FILE` | No | `data/jarvis.db` | SQLite file for persistence |
| `JARVIS_RETENTION_SWEEP_HOURS` | No | `24` | Retention sweep interval (hours) |
| `JARVIS_RETENTION_RUNS_DAYS` | No | `30` | Run retention days |
| `JARVIS_RETENTION_MESSAGES_DAYS` | No | `7` | Message retention days |
| `JARVIS_RETENTION_SESSIONS_DAYS` | No | `30` | Empty session retention days |

### Provider Object Schema

```json
{
  "name": "ollama",
  "base_url": "http://localhost:11434/v1",
  "api_key": "optional-for-local",
  "models": ["llama3.2", "codellama"],
  "display_name": "Ollama Local",
  "capabilities": {
    "llama3.2": {"streaming": true, "vision": false},
    "codellama": {"streaming": true}
  }
}
```

- **Capabilities**: Override adapter defaults. Declared caps are `source: "user_override"`, `confidence: "reported"`. Omitted caps keep adapter defaults (`adapter_static`/`verified`).
- **URL Safety**: Credentials, query strings, fragments, invalid ports rejected at config + adapter boundaries.

---

## API Reference

### v1 API (Contract: [docs/api/v1.md](docs/api/v1.md))

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| GET | `/api/v1/health` | ❌ | System health, readiness, subsystem status |
| GET | `/api/v1/providers` | ✅ | Provider descriptors (no credentials) |
| GET | `/api/v1/models?provider_id=` | ✅ | Model IDs + capability records with evidence |
| GET | `/api/v1/events` | ✅ | Stored run events (supports `?after=` / `Last-Event-ID`) |
| POST | `/api/v1/ws-ticket` | ✅ | 30s one-use browser WS ticket |
| POST | `/api/v1/runs` | ✅ | Start run (requires `Idempotency-Key`) |
| GET | `/api/v1/runs/{id}` | ✅ | Run state + result + event replay |
| GET | `/api/v1/runs/{id}/events` | ✅ | SSE stream (`run.started` → `run.delta*` → `run.completed/failed/cancelled`) |
| POST | `/api/v1/runs/{id}/cancel` | ✅ | Idempotent cancel |

**Run Request Body:**
```json
{
  "operation": "chat",
  "provider_id": "optional",
  "model_id": "llama3.2",
  "messages": [{"role": "user", "content": [{"type": "text", "text": "hello"}]}],
  "options": {"temperature": 0.7, "max_output_tokens": 512},
  "required_capabilities": ["streaming"],
  "stream": true
}
```

**SSE Events:** `run.started` → `run.delta` (multiple) → `run.completed` / `run.failed` / `run.cancelled` / `run.timed_out`

### Legacy Routes (Deprecated)

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/health` | No auth, basic status |
| GET | `/providers` | Auth required, simple list |
| POST | `/chat` | Auth required, non-streaming |
| WS | `/ws/events` | Auth via ticket subprotocol |

---

## Provider Examples

### Ollama (Local)
```powershell
ollama pull llama3.2
$env:JARVIS_PROVIDERS='[{"name":"ollama","base_url":"http://localhost:11434/v1","models":["llama3.2"]}]'
```

### LM Studio
```powershell
$env:JARVIS_PROVIDERS='[{"name":"lmstudio","base_url":"http://localhost:1234/v1","models":["local-model"]}]'
```

### OpenAI / OpenRouter
```powershell
$env:JARVIS_PROVIDERS='[{"name":"openai","base_url":"https://api.openai.com/v1","api_key":"sk-...","models":["gpt-4","gpt-3.5-turbo"]}]'
```

### Multiple Providers
```powershell
$env:JARVIS_PROVIDERS='[
  {"name":"ollama","base_url":"http://localhost:11434/v1","models":["llama3.2"]},
  {"name":"openai","base_url":"https://api.openai.com/v1","api_key":"sk-...","models":["gpt-4"]}
]'
$env:JARVIS_DEFAULT_MODEL="ollama/llama3.2"
```

---

## Project Structure

```
JARVIS/
├── backend/
│   ├── jarvis/
│   │   ├── api.py          # FastAPI app (legacy + /api/v1)
│   │   ├── config.py       # Pydantic settings from env
│   │   ├── routing.py      # Model routing with capability gating
│   │   ├── runs.py         # In-memory run lifecycle (T-116)
│   │   ├── storage.py      # SQLite persistence (T-102)
│   │   ├── security.py     # Host/Origin, rate limit, WS tickets (T-117)
│   │   ├── providers/      # Provider protocol + OpenAI-compatible adapter
│   │   ├── capabilities.py # Per-model capability records
│   │   ├── events.py       # Event bus with WS fan-out
│   │   └── limits.py       # Payload size limits
│   └── tests/              # 203 tests passing
├── .github/workflows/ci.yml  # CI pipeline (T-115)
├── .github/dependabot.yml    # Dependabot config
└── docs/qa/                  # QA documentation
```

---

## Common Tasks

### Run Tests
```powershell
.\.venv\Scripts\python.exe -m pytest
# Or specific modules:
pytest backend/tests/test_persistence.py -v
pytest backend/tests/test_routing.py -v
```

### Lint & Type Check
```powershell
.\.venv\Scripts\ruff check backend
.\.venv\Scripts\mypy backend/jarvis
```

### Generate Token
```powershell
$env:JARVIS_CLIENT_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

### Database Location
```powershell
# Default: data/jarvis.db (created on first start)
# Override:
$env:JARVIS_DB_FILE = "C:\path\to\jarvis.db"
```

---

## Troubleshooting

| Error | Cause | Fix |
|-------|-------|-----|
| `ConfigError: JARVIS_CLIENT_TOKEN is required` | No token in prod mode | Set `JARVIS_CLIENT_TOKEN` or `JARVIS_DEV=1` |
| `no model providers are configured` | Empty providers | Set `JARVIS_PROVIDERS` with valid JSON |
| `model 'x' is not served by any configured provider` | Model not advertised | Use `provider/model` or check `JARVIS_PROVIDERS` models list |
| `sqlite3.OperationalError: no such table: runs` | Migration not run | Runs `migrate()` automatically on startup |
| `Permission denied` on DB | File locked/readonly | Check `JARVIS_DB_FILE` permissions |
| Port 8000 in use | Another process | Use `--port 8001` or kill process |

---

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — module layout and data flow
- [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) — phase order
- [TASKS.md](TASKS.md) — task tracker
- [DECISIONS.md](DECISIONS.md) — architectural decisions and tradeoffs
- [SECURITY_REVIEW.md](SECURITY_REVIEW.md) — security posture
- [KNOWN_ISSUES.md](KNOWN_ISSUES.md) — open limitations
- [docs/api/v1.md](docs/api/v1.md) — v1 API contract
- [docs/qa/](docs/qa/) — QA reports (architecture, code, test, security, issues)

---

## Tests

```powershell
# All tests (203 core)
.\.venv\Scripts\python.exe -m pytest

# Specific modules
pytest backend/tests/test_persistence.py -v
pytest backend/tests/test_routing.py -v

# Lint & type check
.\.venv\Scripts\ruff check backend
.\.venv\Scripts\mypy backend/jarvis
```

---

## What's Implemented vs. Planned

| Feature | Status |
|---------|--------|
| Core chat (legacy `/chat`) | ✅ |
| v1 Runs API (`/api/v1/runs`) | ✅ |
| SSE streaming for runs | ✅ |
| Idempotency keys | ✅ |
| Capability-gated routing | ✅ |
| SQLite persistence | ✅ |
| Bearer auth + rate limiting | ✅ |
| Host/Origin validation | ✅ |
| WS tickets | ✅ |
| **Streaming (T-101)** | 🚧 Next |
| **Native adapters (T-104)** | 🚧 After T-101 |
| **Frontend (T-106)** | 🚧 After T-101 |
| **Desktop (T-107)** | 🚫 Deferred (PWA first) |
