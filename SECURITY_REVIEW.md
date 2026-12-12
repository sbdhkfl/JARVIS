# Security review

Scope: Phase 0 backend plus T-009/T-112/T-113/T-114, reviewed 2026-12-12 by the Lead Engineer.
This is a first-party review; the independent review lives in
`docs/architecture/implementation-review.md` and `docs/qa/`.

## Controls in place

| Control | Where | Detail |
| --- | --- | --- |
| Optional bearer auth | `api.py`, `config.py` | `JARVIS_CLIENT_TOKEN` (≥32 chars) required on `/chat`, `/providers`, `/api/v1/providers`, `/api/v1/models`, `/ws/events` (close 4401); constant-time compare; health endpoints stay open |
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
| No silent model misrouting | `routing.py` | ambiguous bare models rejected; prompts cannot be sent to the wrong vendor by config order |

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

1. **Auth is opt-in.** Bearer token support exists, but with `JARVIS_CLIENT_TOKEN` unset every
   privileged route is open on loopback. A pairing flow that makes authorization mandatory is
   T-117; until then, treat any local process as able to spend the user's credits.
2. **No Host/Origin validation.** A local browser page can reach the loopback service; needs
   origin checks plus a per-install client token before a browser UI ships.
3. **No rate limiting or concurrency bound.** Payload size is limited; request rate is not.
4. **WebSocket auth is token-or-open.** `/ws/events` requires the token when configured and is
   otherwise open to local clients.
5. **No CORS policy.** Default (no cross-origin headers) is safe but must be set deliberately
   when the dashboard runs from another origin.
6. **No TLS.** Plain HTTP; TLS termination is expected from a local proxy until pairing exists.
7. **Event contents will need scoping.** Once events carry message deltas, a multi-client setup
   needs per-session scoping.

## Not yet applicable

Tool execution, sandboxing, approvals, screen/audio capture and automation are not implemented.
When they land, `docs/architecture/security.md` requires: typed proposals, policy checks
independent of the model, action-bound expiring approvals, sandboxed execution with limits, and
deny-by-default when a secure sandbox is unavailable.
