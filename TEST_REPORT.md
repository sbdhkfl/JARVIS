# Test report

**Date:** 2026-12-12
**Environment:** Windows, Python 3.13.14, pytest 9.2.0, pytest-asyncio 1.5.0,
FastAPI 0.168.0, httpx 0.29.0, Pydantic 2.14.4. Local `.venv`.

## Automated suite

Command:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Result:

```
47 passed, 1 warning in 1.66s
```

The single warning is emitted by third-party code (`fastapi.testclient` importing
`starlette.testclient`, which prefers `httpx2`). It is not our code and does not affect results.

| File | Tests | What is covered |
| --- | --- | --- |
| `backend/tests/test_config.py` | 9 | empty env, JSON parsing, trailing-slash normalisation, invalid JSON, non-array, duplicate names, bad scheme, unknown keys, bad timeout |
| `backend/tests/test_events.py` | 6 | event id/timestamp, fan-out to all subscribers, unsubscribe, overflow drop policy, publish with no subscribers, awaited delivery |
| `backend/tests/test_routing.py` | 12 | prefix routing, advertised model, shared-model tie-break, unadvertised multi-provider error, single-provider fallback, unknown provider, empty model part, default model, missing default, no providers, registry duplicates |
| `backend/tests/test_openai_compat.py` | 11 | request mapping, auth header present/absent, omitted optional fields, HTTP 401, timeout, connect error, non-JSON body, empty `choices`, configured model list, bad base URL |
| `backend/tests/test_api.py` | 9 | `/health`, `/providers`, chat round-trip, provider prefix, unknown provider 400, empty messages 422, no providers 503, provider failure 502, WebSocket receives `chat.completed` |
| `backend/tests/conftest.py` | — | in-memory `FakeProvider` and app fixtures (no network) |

## Manual verification (not part of the suite)

| Check | Result |
| --- | --- |
| `uvicorn jarvis.api:app` with no providers | starts cleanly; `/health` → `{"status":"ok",...,"providers":[]}`; `/providers` → `[]`; `/chat` → 503 |
| Full chat over real TCP against a stub OpenAI-compatible server | `/providers` → `[{"name":"local","models":["stub-model"]}]`; `/chat` → `{"content":"stub says: status report","model":"stub-model","provider":"local","usage":{"total_tokens":5}}` |

## Not covered yet

No test exercises a real third-party LLM endpoint (no API keys on this machine), the
WebSocket endpoint under concurrent load, or any part of the frontend, memory, voice, vision,
agent or automation layers — none of those exist yet. See `KNOWN_ISSUES.md`.
