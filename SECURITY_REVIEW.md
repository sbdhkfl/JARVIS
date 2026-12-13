# Security review

Scope: Phase 0 backend plus T-009/T-103/T-105/T-112/T-113/T-114/T-116/T-117/T-118, reviewed
2026-12-12 by the Lead Engineer; T-102/T-101/T-104 and T-117 R-1 added and re-reviewed by the
architect on 2026-12-13. T-117 controls were exercised in the current local test suite; OS-level bind
enforcement now exists for the supported entry point (`python -m jarvis`), while proxy deployment and
remote pairing remain unverified/open. This is a first-party review; the independent review lives in
`docs/architecture/implementation-review.md` and `docs/qa/`.

## Controls in place

| Control | Where | Detail |
| --- | --- | --- |
| Mandatory bearer auth | `api.py`, `config.py` | `JARVIS_CLIENT_TOKEN` (≥32 chars) is required through normal environment startup unless `JARVIS_DEV=1`; enforced on privileged routes and native WebSocket clients with constant-time compare; health stays open; token never echoed or logged. `JARVIS_DEV=1` bypasses bearer auth, but middleware still rejects non-loopback peers. |
| No hardcoded credentials | whole repo | Keys come only from `JARVIS_PROVIDERS` at runtime |
| No credential in URLs | `urls.py` | userinfo, query, fragment, invalid port rejected at config *and* adapter boundaries |
| Secrets out of descriptors | `providers/*`, `/api/v1/providers` | hostname+port only; no path, userinfo or key |
| No secret logging | `config.py`, `api.py`, `openai_compat.py` | `api_key` is never logged, returned or included in adapter exceptions; configuration errors are built from location + validator text only, so a rejected URL and any credential in it never appear (T-118) |
| Upstream body redaction | `providers/openai_compat.py` | error message carries provider name + HTTP status only; raw body, headers and prompt never cross the adapter (ADR-010, T-113) |
| Sanitized failure events | `api.py` | `chat.failed` = `provider`, `model`, `code`, `retryable`, `upstream_status` — no free text |
| Stable error envelope | `errors.py` | 12 contract codes; no stack traces or internal paths in v1 responses |
| Correlation ids | `api.py` | client value accepted only if `[A-Za-z0-9._-]{1,128}`, else regenerated; echoed to the client |
| Input validation | `config.py`, `api.py` | Pydantic `extra="forbid"`; ≤200 messages; ≤100k chars per message; ≤400k chars total; temperature 0–2; positive `max_tokens`; model id ≤200 chars |
| Request timeouts | `config.py`, `openai_compat.py` | default 60 s; timeout/transport failures become sanitized 502s, never hangs |
| No silent model misrouting | `routing.py` | ambiguous bare models rejected; prompts cannot be sent to the wrong vendor by config order; required capabilities fail closed |
| Run API controls | `api.py`, `runs.py` | `Idempotency-Key` is mandatory and validated (8–128 safe chars); same key + different body → `409`; runs are capability-gated before any provider call; cancel is idempotent; non-null `session_id` is rejected until ownership exists. Shared-token auth is not per-client or per-session isolation. |
| Durable run storage | `storage.py`, `runs.py` | Runs, events, conversations and messages persist in a local SQLite file (`JARVIS_DB_FILE`); every query is parameterized, hostile text is stored byte-identically; retention is bounded (30 d runs, 180 d messages, 90 d only for empty *unnamed* conversations) — a user's named conversation is never auto-deleted. A run interrupted by a restart is closed as `failed`/`interrupted`, never left `running`. Idempotency keys are claimed by `UPDATE`, so a replay cannot overwrite an existing run. |
| Streaming output | `runs.py`, `providers/openai_compat.py` | Deltas are stored and replayed like any event; a mid-stream failure keeps only the text already received and never echoes the upstream body (ADR-010/ADR-017); the adapter retries **only** HTTP 429, once, with capped backoff, and only for bodies ≤ 64 KiB, so a retry cannot replay a large prompt; missing gateway usage is stored as clearly labelled `*_estimated` fields and never overwrites a measured value (ADR-017). |
| Local request boundary | `security.py`, `api.py`, `__main__.py` | HTTP and WebSocket requests require a loopback peer and local matching Host/Origin; per-peer token-bucket rate and concurrency limits are bounded/configurable; browser WebSocket auth uses a bearer-protected 30-second one-use ticket. **`python -m jarvis` refuses any non-loopback `--host` before Uvicorn binds** (R-1, `test_server_entrypoint.py`); remote pairing does not exist. A hand-started `uvicorn` skips that guard. |
| Client cannot grant itself tools | `api.py` | `tool_policy` accepts only `"disabled"`; a request cannot enable tools ahead of the permission-gated registry (T-110) |

Adversarial tests already in the suite: sentinel secret inside an upstream 401 body
(`test_http_error_becomes_provider_error`, `test_provider_failure_event_carries_only_sanitized_fields`),
credential-bearing provider URLs (`test_urls.py`, `test_config.py`), and unsafe correlation-id
replacement (`test_correlation_id_replaces_unsafe_value`).

## Configuration diagnostics (closed)

Rejected provider URLs are safely rejected, and the error is safe too: `load_settings()` builds
`ConfigError` from `loc` + validator text only (`include_input=False`, `include_url=False`) and
raises `from None`, so the submitted URL, a full credential or a fragment of one cannot appear in
the message, its repr or the traceback. Covered by two sentinel tests (long and short secret).
Do not regress this by formatting `exc` directly or chaining the `ValidationError`.

## Gaps that must close before any non-localhost use

1. **No OS-level bind enforcement outside the supported entry point (R-1 done, R-2 open).** The app
   refuses non-loopback peers, and `python -m jarvis` refuses a non-loopback `--host` before Uvicorn
   starts. A hand-written `uvicorn` command, a `--reload` worker or a WSGI wrapper bypasses that
   guard, and there is no remote pairing. Do not expose the service directly or through a proxy;
   closing T-117 still needs the reviewed pairing flow.
2. **Local controls are not a multi-user boundary.** Host/Origin checks and per-peer limits reduce
   browser abuse and local resource exhaustion; shared bearer tokens do not establish user or
   session ownership. Keep non-null `session_id` rejected.
3. **WebSocket tickets are local-only credentials.** They expire after 30 seconds and are one-use,
   but browser clients still need a token-protected ticket request. Tickets are process-local and
   do not support remote pairing or multiple authenticated principals.
4. **No CORS policy.** Default (no cross-origin headers) is safe but must be set deliberately
   when the dashboard runs from another origin.
5. **No TLS.** Plain HTTP. Proxy deployment has not been reviewed; any local proxy must itself
   remain bound to loopback and must not forward non-loopback clients.
6. **Event contents will need scoping.** Once events carry message deltas, a multi-client setup
   needs per-session scoping.
7. **Retention is bounded but the database is unencrypted local state (K-18/K-19 closed).** Prompts
   and completions persist in `data/jarvis.db` until retention evicts them (30 d runs, 180 d
   messages); anyone with file-system access to that file reads them, and nothing encrypts it. SSE
   resumes from `Last-Event-ID`, bounded by the stored 1000 events per run.
8. **No session ownership or per-client run isolation.** A non-null `session_id` now fails closed
   with 422, but all clients that possess the shared bearer token are authorized against the same
   run store. Do not treat run IDs as access control; design owner identity and per-run checks
   before adding multi-user/session support (K-20).

## Not yet applicable

Tool execution, sandboxing, approvals, screen/audio capture and automation are not implemented.
When they land, `docs/architecture/security.md` requires: typed proposals, policy checks
independent of the model, action-bound expiring approvals, sandboxed execution with limits, and
deny-by-default when a secure sandbox is unavailable.
