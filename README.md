# JARVIS

Personal AI assistant. This repository currently contains **Phase 0: the core backend** —
provider registry, model routing, event bus and HTTP/WebSocket API. Everything else
(voice, vision, memory, agents, automation, dashboard, desktop shell) is tracked in
[TASKS.md](TASKS.md) and is **not implemented yet**.

## Status at a glance

| Area | State |
| --- | --- |
| FastAPI app with `/health`, `/providers`, `/chat`, `/ws/events` | working, tested |
| Universal provider adapter (OpenAI-compatible: OpenAI, Ollama, LM Studio, vLLM, OpenRouter, …) | working, tested |
| Model routing (`provider/model`, advertised models, default model) | working, tested |
| Event bus with WebSocket fan-out | working, tested |
| Chat streaming | not started |
| Memory / SQLite persistence | not started |
| Voice, vision, perception | not started |
| Agents, tools, automation | not started |
| React dashboard, Tauri shell | not started (Rust toolchain not installed on this machine) |
| API authentication | not started — see [SECURITY_REVIEW.md](SECURITY_REVIEW.md) |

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

.\.venv\Scripts\python.exe -m uvicorn jarvis.api:app --app-dir backend --port 8000
```

```powershell
curl http://127.0.0.1:8000/health
# {"status":"ok","version":"0.1.0","providers":["ollama"],"event_subscribers":0}

curl -X POST http://127.0.0.1:8000/chat -H "content-type: application/json" `
  -d '{"messages":[{"role":"user","content":"hello"}]}'
# {"content":"...","model":"llama3.2","provider":"ollama","usage":{}}
```

## Configuration

All configuration is environment based; nothing is read from files, nothing is logged.

| Variable | Meaning |
| --- | --- |
| `JARVIS_PROVIDERS` | JSON array of `{"name", "base_url", "api_key"?, "models"?}` |
| `JARVIS_DEFAULT_MODEL` | Model used when a request omits `model`; `provider/model` or a bare name |
| `JARVIS_REQUEST_TIMEOUT` | Per-request timeout in seconds (default `60`) |

With no providers configured the API still starts; `/chat` returns `503`.

## API

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/health` | status, version, provider names, live event subscribers |
| GET | `/providers` | `[{"name", "models"}]` |
| POST | `/chat` | `{messages, model?, temperature?, max_tokens?}` → `{content, model, provider, usage}`; `400` unroutable model, `502` provider failure, `503` no providers |
| WS | `/ws/events` | JSON events: `chat.completed`, `chat.failed`, `keepalive` |

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Current result and evidence: [TEST_REPORT.md](TEST_REPORT.md).

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — module layout and data flow
- [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) — phase order
- [TASKS.md](TASKS.md) — task tracker
- [IMPLEMENTATION_LOG.md](IMPLEMENTATION_LOG.md) — what changed, when
- [DECISIONS.md](DECISIONS.md) — architectural decisions and tradeoffs
- [SECURITY_REVIEW.md](SECURITY_REVIEW.md) — security posture
- [KNOWN_ISSUES.md](KNOWN_ISSUES.md) — open limitations
- [COLLABORATION_LOG.md](COLLABORATION_LOG.md) — multi-agent handoffs
