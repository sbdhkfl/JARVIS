# Test report

**Date:** 2026-12-12
**Environment:** Windows 11, Python 3.13.14, pytest 9.2.0, pytest-asyncio 1.5.0,
FastAPI 0.168.0, httpx 0.29.0, Pydantic 2.14.4, ruff 0.17.7, mypy 2.4.1. Project `.venv`.

This file records what was actually executed. It supersedes the bootstrap note that the venv
lacked dependencies; that note was accurate before the environment was created.

## Automated suite

```powershell
.\.venv\Scripts\python.exe -m pytest
```

```
108 passed, 1 warning in 1.67s
```

The one warning comes from third-party code (`fastapi.testclient` importing
`starlette.testclient`, which prefers `httpx2`). No test is skipped or xfailed.

| File | Tests | Coverage focus |
| --- | --- | --- |
| `test_config.py` | 19 | env parsing, provider duplicates, bad JSON/type/scheme/port/credentials/query, timeouts, capability overrides, client-token strength, ConfigError input/URL redaction (long + short sentinel) |
| `test_auth.py` | 8 | bearer token on privileged routes, 401 envelope vs legacy `detail` shape, health stays open, token never echoed, WebSocket close 4401 |
| `test_urls.py` | 10 | base-URL hardening: credentials, query, fragment, missing host, invalid port, IPv6 host rendering |
| `test_capabilities.py` | 8 | adapter-static defaults, user-override provenance, config validation errors |
| `test_events.py` | 6 | fan-out, unsubscribe, overflow drop policy, non-blocking publish |
| `test_openai_compat.py` | 18 | request mapping, auth header presence, sanitized HTTP errors with sentinel secret, retryability, timeouts, malformed bodies, descriptor/endpoint kind, URL rejection |
| `test_routing.py` | 14 | qualified routing, unique bare model, **ambiguous bare model error**, single-provider fallback, default model, registry rules |
| `test_api.py` | 11 | legacy routes: health, providers, chat 200/400/502/503/422, WebSocket event delivery, `chat.failed` payload contains no message body, `502` detail composed from structured fields only (adapter free text with a sentinel secret never echoed) |
| `test_api_v1.py` | 14 | `/api/v1/health` ok/degraded, descriptors without secrets, `/api/v1/models` capabilities + evidence, 404 envelope, correlation-id echo/replacement, validation envelope, legacy error shape preserved, payload limits |

## Static quality gates

```powershell
.\.venv\Scripts\python.exe -m ruff check backend
.\.venv\Scripts\python.exe -m mypy          # config lives in pyproject.toml
```

| Gate | Result |
| --- | --- |
| ruff | `All checks passed!` |
| mypy | `Success: no issues found in 12 source files` |
| packaging | `pip install -e ".[dev]"` succeeds; `import jarvis` resolves to 0.1.0 |
| CI workflow | YAML parses; jobs/matrix confirmed locally. **Never executed on GitHub** (T-115). |

## Manual verification over real TCP (not part of the suite)

Server: `uvicorn jarvis.api:app --host 127.0.0.1 --port 8767`, provider pointed at a local
OpenAI-compatible stub, with a capability override for `streaming`.

| Request | Observed |
| --- | --- |
| `GET /api/v1/health` | `{"status":"ok","version":"0.1.0","ready":true,"subsystems":{"providers":{"count":1,"status":"configured"},"events":{"subscribers":0,"dropped":0}}}` |
| `GET /api/v1/providers` | descriptor with `provider_type=openai_compatible`, `endpoint_kind=local`, `endpoint_host=127.0.0.1:8799`, no credential fields |
| `GET /api/v1/models` | `streaming.supported=True` with `evidence.source=user_override`; `vision.supported=False` with `adapter_static` |
| `GET /api/v1/models?provider_id=ghost` | `404` |
| `POST /chat` (legacy) | `{"content":"stub says: v1 check","model":"stub-model","provider":"local","usage":{"total_tokens":5}}` |

## Not covered

No third-party model endpoint was called (no API keys here); the stub speaks the same wire
format but is not a vendor. Bearer-token auth has targeted coverage; rate limiting, Host/Origin validation and pairing do not. No concurrent-load, cancellation, frontend, memory, voice, vision, agent or automation tests exist yet. Linux/macOS runs and CI are not demonstrated (T-115 / ARCH-R06). See `KNOWN_ISSUES.md`.
