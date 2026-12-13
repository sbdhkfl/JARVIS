# Test report

**Date:** 2026-12-13 (last run by ARCH)
**Environment:** Windows 11, Python 3.13.14, pytest 9.2.0, pytest-asyncio 1.5.0,
FastAPI 0.168.0, httpx 0.29.0, Pydantic 2.14.4, ruff 0.17.7, mypy 2.4.1. Project `.venv`.
Hypothesis is declared in the dev extra but is **not installed** in this `.venv` (the sandbox
refused `pip`'s temp-file writes); CI installs it.

This file records what was actually executed. It supersedes the bootstrap note that the venv
lacked dependencies; that note was accurate before the environment was created. Older reports
under `docs/qa/` describe earlier snapshots (including a 47-test baseline) and are historical, not
current verification.

## Automated suite

```powershell
.\.venv\Scripts\python.exe -m pytest
```

```
250 passed, 1 warning
```

The one warning comes from third-party code (`fastapi.testclient` importing
`starlette.testclient`, which prefers `httpx2`). The two property-based routing tests in
`test_phase1_adversarial.py` are defined only when Hypothesis imports. It is now declared in the dev
extra, so CI (Ubuntu legs) collects them; this Windows run exercised the no-Hypothesis branch only.
The router assertions were reproduced on both branches' inputs with a finite probe (119 router
cases), but the Hypothesis branch itself was **not executed** here. The adversarial examples are not
a penetration test.

| File | Tests | Coverage focus |
| --- | --- | --- |
| `test_config.py` | 26 | env parsing, provider duplicates, bad JSON/type/scheme/port/credentials/query, timeouts, capability overrides, client-token strength, **mandatory token outside `JARVIS_DEV=1`**, configurable local request limits, ConfigError input/URL redaction + dropped exception chain, programmatic `Settings(...)` keyword validation across Pydantic versions |
| `test_auth.py` | 8 | bearer token on privileged routes, 401 envelope vs legacy `detail` shape, health stays open, token never echoed, WebSocket close 4401 |
| `test_urls.py` | 10 | base-URL hardening: credentials, query, fragment, missing host, invalid port, IPv6 host rendering |
| `test_capabilities.py` | 8 | adapter-static defaults, user-override provenance, config validation errors |
| `test_events.py` | 6 | fan-out, unsubscribe, overflow drop policy, non-blocking publish |
| `test_openai_compat.py` | 28 | request mapping, auth header presence, sanitized HTTP errors with sentinel secret, retryability, timeouts, malformed bodies, descriptor/endpoint kind, URL rejection, **429-only retry with backoff/cap/disable/oversize rules**, **labelled token estimates when usage is absent (measured fields never overwritten)** |
| `test_routing.py` | 23 | qualified routing, unique bare model, **ambiguous bare model error**, single-provider fallback, default model, registry rules, required-capability pass/false/null/unknown, capability-narrowed ambiguity (ADR-014) incl. never-picking-an-incapable provider and no guess without a requirement, implemented-but-unverified evidence |
| `test_persistence.py` | 19 | ordered migrations + failed-migration record/rollback, idempotency claim/release, restart survival through a real reopen, interrupted-run recovery, `Last-Event-ID`/`/api/v1/events` replay, concurrent writes, hostile text, cascade delete, retention (and named conversations spared), 1000-event bound, `session_id` still rejected, closed connections, prod-shape file, `:memory:` store |
| `test_streaming.py` | 28 | stream flag default/off, ordered unique `run.delta` events, snapshot replay, SSE deltas + `Last-Event-ID` resume, capability gate, ADR-014 narrowing on a streamed request, partial text kept on failure, per-chunk timeout, cancel mid-stream, adapter SSE parsing (`[DONE]`, keepalives, malformed chunk, HTTP status mapping, transport error), restart persistence, idempotent replay, 409 on flag change |
| `test_server_entrypoint.py` | 9 | `python -m jarvis` accepts loopback hosts only, refuses `0.0.0.0`/`::`/LAN/name **before** Uvicorn starts, defaults to `127.0.0.1`, forwards host/port to `uvicorn.run` |
| `test_api.py` | 11 | legacy routes: health, providers, chat 200/400/502/503/422, WebSocket event delivery, `chat.failed` payload contains no message body, `502` detail composed from structured fields only (adapter free text with a sentinel secret never echoed) |
| `test_api_v1.py` | 14 | `/api/v1/health` ok/degraded, descriptors without secrets, `/api/v1/models` capabilities + evidence, 404 envelope, correlation-id echo/replacement, validation envelope, legacy error shape preserved, payload limits |
| `test_runs.py` | 22 | idempotency key required/malformed, run completes with mapped options, replay returns the same run and calls the provider once, same key + different body → 409, unknown run 404, SSE started/completed/cancelled, capability gate + override, provider/model consistency, `tool_policy` cannot be enabled, provider free text never echoed, cancel idempotency, auth required, unexpected provider exceptions, non-null `session_id` rejected pending ownership |
| `test_phase1_adversarial.py` | 24 (+2 property tests with Hypothesis) | payload limits (200 msgs/100k/400k), unicode/emoji/CJK/RTL, concurrent runs, WS disconnect, duplicate idempotency key, invalid capabilities, text payload handling, path-like model IDs treated as routing identifiers, sentinel secret leakage, capability casing, multiple capabilities, capability override, malformed idempotency keys. 2026-12-13: made portable (absolute `conftest` import, ASCII-escaped emoji literals) and property tests rewritten to the ADR-003 safety property |
| `test_security.py` | 14 | loopback/Host/Origin validation, duplicate-header ASGI rejection, rate and concurrency limits, bearer-protected ticket issuance, peer binding, expiry, one-use WebSocket handshake |

Note: `FakeProvider` reports a declared capability support with `confidence="reported"`
(`capabilities.test_only_capabilities`), so `/api/v1/models` under `TestClient` shows `reported` for
a user override — the honest state before any model can be trusted (ADR-008 / ADR-015).

## Acceptance contracts

Every open task is verified against `docs/qa/PHASE1_ACCEPTANCE.md` (rows P-*, S-*, A-*, C-*, R-*),
which names the test and the evidence command per row. This report records *results*; that document
records *what must pass*.

## Static quality gates

```powershell
.\.venv\Scripts\python.exe -m ruff check backend
.\.venv\Scripts\python.exe -m mypy          # config lives in pyproject.toml
```

| Gate | Result |
| --- | --- |
| ruff | `All checks passed!` |
| mypy | `Success: no issues found in 17 source files` |
| packaging | `pip install -e ".[dev]"` succeeds; `import jarvis` resolves to 0.1.0 |
| CI workflow | Reviewed line by line on 2026-12-13; known Linux/macOS breakages fixed in this tree (see below). **Never executed on GitHub** — no remote configured, `gh` absent (T-115). `pip-audit` is now enforced (was `continue-on-error`). |

## Manual verification over real TCP (not part of the suite)

Server: `uvicorn jarvis.api:app --host 127.0.0.1 --port 8770`, provider pointed at a local
OpenAI-compatible stub, client token set, capability override for `streaming`.

| Request | Observed |
| --- | --- |
| `GET /api/v1/health` | `{"status":"ok","version":"0.1.0","ready":true,"subsystems":{"providers":{"count":1,"status":"configured"},"events":{"subscribers":0,"dropped":0},"storage":{"status":"ok"}}}` |
| `GET /api/v1/providers` | descriptor with `provider_type=openai_compatible`, `endpoint_kind=local`, `endpoint_host=127.0.0.1:8799`, no credential fields |
| `GET /api/v1/models` | `streaming.supported=True` with `evidence.source=user_override`; `vision.supported=False` with `adapter_static` |
| `GET /api/v1/models?provider_id=ghost` | `404` |
| `POST /chat` (legacy) | `{"content":"stub says: v1 check","model":"stub-model","provider":"local","usage":{"total_tokens":5}}` |
| `POST /api/v1/runs` | `202`, `state=queued`, `events_url`/`cancel_url` present |
| `GET /api/v1/runs/{id}` (after the call) | `succeeded` with `result.content`, provider/model ids and usage |
| `GET /api/v1/runs/{id}/events` | `run.started` and `run.completed` envelopes (`schema_version`, `event_id`, `correlation_id`) |
| repeat `POST /api/v1/runs` with the same key/body | same `run_id`, `idempotent-replay: true`, no second provider call |
| `GET /api/v1/runs/x1` without a token | `401` |

### Restart proof for T-102 persistence (2026-12-13)

`uvicorn jarvis.api:app` against a real SQLite file (`JARVIS_DB_FILE`), two separate processes:

| Step | Observed |
| --- | --- |
| process 1: `POST /conversations` + `POST /conversations/{id}/messages` | conversation `a2e3…` with message `seq=1` |
| process 1: `POST /api/v1/runs` (`Idempotency-Key: real-server-key-01`) | run `3de4…`, `state=queued` |
| process 1 killed, process 2 started on the same file | `schema_version=1` after migration |
| process 2: `GET /conversations/{id}` | `title="real server"`, 1 message, content `survive a restart please` |
| process 2: `GET /api/v1/runs/{id}` | `state=failed`, `error.code=interrupted` (recovered at startup) |

### Loopback bind enforcement (T-117 R-1, 2026-12-13)

| Command | Observed |
| --- | --- |
| `python -m jarvis --host 0.0.0.0 --port 8773` | exit 1, `refusing to bind '0.0.0.0': JARVIS is local-only…`, Uvicorn never started |
| `python -m jarvis --port 8781` (dev) | `GET http://127.0.0.1:8781/api/v1/health` → `status=degraded` (no provider configured), `subsystems.storage.status=ok` |
| same process, `http://192.168.1.100:8781/api/v1/health` | unreachable (bound to loopback only) |

## Adversarial coverage added (QA)

| Category | Tests | Key assertions |
| --- | --- | --- |
| Payload limits | 6 | Exact boundaries (200/100k/400k) accepted, +1 rejected |
| Unicode/Emoji/CJK/RTL | 6 | Round-trip preserved in echo response |
| Concurrency | 1 | Two concurrent runs → different run_ids, both succeed |
| WS disconnect | 1 | Client disconnect mid-stream → run completes |
| Idempotency | 2 | Duplicate key + different body → 409; replay → same run_id |
| Capability gating | 4 | false/null/unknown rejected; override allows; multiple required |
| Security payload examples | 3 | SQLi/XSS text round-trips; path-like model IDs exercise routing only, not filesystem traversal |
| Secret leakage | 1 | Sentinel secret never in run events/results |
| Capability case | 1 | Lowercase is verified; uppercase accepts either success or `capability_unknown`, so case-insensitivity is not a contract |

## Not covered

## Cross-platform (T-115) — status

The CI matrix (Python 3.11/3.12/3.13 × ubuntu/macos/windows) has not run. Four defects that would
have broken it were found by reading the code (the `conftest` import error was reproduced, then
confirmed fixed; the Pydantic item is covered by a new test):
(1) `from tests.conftest import FakeProvider` (no such submodule — 23 of 24 tests would error),
(2) raw astral emoji in source (`UnicodeEncodeError` in httpx), (3) the Hypothesis-optional branch
could not pass, (4) Pydantic ≥ 2.11 ignoring `populate_by_name`. The Hypothesis branch's
assumptions were checked with a finite router probe and rewritten. Remaining unproven: actual
Python 3.11/3.12 runs, Linux/macOS behaviour, and the macOS `posix_spawn` behaviour of the
`TestClient` handshake tests.

No third-party model endpoint was called (no API keys here); the stub speaks the same wire
format but is not a vendor. Bearer auth, local peer/Host/Origin checks, bounded rate/concurrency
limits, and local browser WebSocket tickets have targeted tests; the suite is not a sustained-load,
proxy-deployment or penetration test. The API middleware does not enforce Uvicorn's socket bind,
**but `python -m jarvis` does** (R-1); starting `uvicorn` by hand skips that guard, and remote
pairing is absent, so the service must not be exposed directly or through a proxy. `JARVIS_DEV=1`
bypasses auth; the launcher still binds loopback only. Run state is durable since T-102 (a restart
recovers unfinished runs as `interrupted`), and retention is bounded; the SSE endpoint resumes from
`Last-Event-ID`. Non-null `session_id` is rejected until session ownership exists (K-20). Streaming
is covered end to end against the fake provider and the adapter's SSE parser (`MockTransport`); no
real vendor stream was observed, so that capability stays `reported`. No frontend, memory, voice,
vision, agent or automation tests exist yet. Linux/macOS runs and CI are not demonstrated (T-115 /
ARCH-R06). `conftest.py` sets `JARVIS_DEV=1` before importing the app because the module builds its
uvicorn instance at import time; auth-required behaviour is covered by explicit token tests. See
`KNOWN_ISSUES.md`.
