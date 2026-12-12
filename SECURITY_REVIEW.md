# Security review

Scope: Phase 0 backend. Reviewed 2026-12-12 by the Lead Engineer. This is a first-party
review, **not** the independent QA sign-off.

## Controls in place

| Control | Where | Detail |
| --- | --- | --- |
| No hardcoded credentials | whole repo | Keys come only from `JARVIS_PROVIDERS` at runtime |
| No secret logging | `config.py`, `api.py`, `openai_compat.py` | `api_key` is never logged, returned or embedded in an exception message |
| Secrets out of serialised output | `api.py` response models | `/providers` returns name and model list only |
| Bounded error text | `openai_compat.py` | Upstream error bodies truncated to 300 characters |
| Input validation | `config.py`, `api.py` | Pydantic `extra="forbid"`, min length on messages, temperature 0–2, positive `max_tokens`, http(s)-only base URLs |
| No credential in URLs | `openai_compat.py` | Bearer header, never a query parameter |
| Request timeouts | `config.py`, `openai_compat.py` | Default 60 s, configurable; timeout and transport errors become 502 not hangs |

## Gaps that must close before any non-localhost use

1. **No authentication or authorisation.** Every route is open. Chat costs money via the
   user's own API keys, so an exposed port is a direct billing risk. This is T-103 and is a
   release blocker for anything beyond `127.0.0.1`.
2. **No transport security.** The server speaks plain HTTP; TLS termination is expected from
   a local reverse proxy for now.
3. **No rate limiting or request-size limits.** Large `messages` arrays are accepted; a
   `max_body_bytes` limit should be added with T-103.
4. **Unauthenticated WebSocket.** `/ws/events` streams event metadata (provider, model,
   token usage) to any local client.
5. **No CORS policy.** Default (no cross-origin headers) is safe today, but must be set
   deliberately once the React dashboard is served from a different origin.
6. **Event payloads flow to every client.** Once events carry message content, a
   multi-client setup needs per-session scoping.

## Browser/desktop automation (future)

Not implemented. When it lands, tool execution must sit behind an explicit per-tool
allow-list, a user-visible confirmation for destructive actions, and a dry-run mode. Audio
and screen capture need explicit consent prompts and an off switch.
