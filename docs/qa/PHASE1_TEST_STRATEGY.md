# Phase 1 Test Strategy — Adversarial & Comprehensive

**Status:** Designed for Lead Engineer Implementation  
**Date:** 2026-12-12  
**Author:** JARVIS QA Team (DeepSeek Harness / NVIDIA API)

> **Proposed test strategy, not execution evidence or an authoritative task sign-off.** Some cases
> below remain unimplemented; consult root `TEST_REPORT.md`, `TASKS.md`, and
> `docs/architecture/implementation-review.md` for current results and task status. Hypothesis
> examples are not collected unless the dependency is installed (it is currently absent).

---

## Purpose

This document proposes test requirements for Phase 1 tasks (T-105, T-116, T-117, T-101, T-102,
T-104). Treat them as acceptance targets only when confirmed in the current task record; do not
infer implementation or completion from a test case being listed here.

---

## Test Philosophy

1. **Contract-first** — Tests verify the spec in `docs/api/v1.md` and `docs/architecture/provider-contract.md`
2. **Adversarial by default** — Every happy path test has a corresponding failure/edge case
3. **Property-based where applicable** — Use `hypothesis` for routing, capability logic, rate limiting
4. **No external dependencies** — All tests use `FakeProvider` / `httpx.MockTransport`
5. **Deterministic** — No flaky timing dependencies; use asyncio time controls

---

## T-105: Capability-Gated Routing

### Spec Reference
- `docs/architecture/provider-contract.md` — `capabilities()` returns per-model `Capability` with `supported: true/false/null`
- Router must refuse `false`/`null` with clear `capability_unsupported` / `capability_unknown` error

### Acceptance Criteria (from TASKS.md)
> Router can require a capability (e.g. `streaming`); refuses `false`/`null` with a clear unsupported/unknown error; metadata already exists (T-009)

### Test Cases

#### Happy Path
| Test | Description |
|------|-------------|
| `test_route_requires_streaming_success` | Provider advertises `streaming: true`; request with `require_capability=streaming` routes successfully |
| `test_route_requires_vision_success` | Provider advertises `vision: true`; request routes successfully |
| `test_route_requires_tool_calling_success` | Provider advertises `tool_calling: true`; request routes successfully |
| `test_route_no_capability_required` | Request without capability requirement routes normally (backward compat) |
| `test_multiple_capabilities_all_satisfied` | Request requires `streaming` + `vision`; both `true` → success |

#### Adversarial / Edge Cases
| Test | Description | Expected Error |
|------|-------------|----------------|
| `test_route_requires_streaming_false` | Provider has `streaming: false`; request requires it | `400 capability_unsupported` |
| `test_route_requires_streaming_null` | Provider has `streaming: null`; request requires it | `400 capability_unknown` |
| `test_route_requires_unknown_capability` | Request requires `telepathy` (not in CAPABILITY_NAMES) | `400 invalid_request` |
| `test_route_ambiguous_with_capability_filter` | Two providers advertise model; only one has `streaming: true` | Routes to capable one (no ambiguity) |
| `test_route_all_providers_false` | All providers have `streaming: false`; request requires it | `400 capability_unsupported` |
| `test_route_all_providers_null` | All providers have `streaming: null`; request requires it | `400 capability_unknown` |
| `test_route_capability_case_insensitive` | Request uses `STREAMING` vs `streaming` | Normalized to lowercase |
| `test_route_empty_capability_list` | Request requires `[]` | Treated as no requirement |

#### Property-Based Tests (hypothesis)
```python
@given(
    providers=st.lists(provider_with_capabilities(), min_size=1, max_size=5),
    required=st.lists(st.sampled_from(CAPABILITY_NAMES), min_size=1, max_size=3, unique=True),
)
def test_routing_respects_capability_constraints(providers, required):
    # If any provider satisfies ALL required capabilities, it must be chosen
    # If none satisfy, must raise capability_unsupported/unknown
    # Never silently route to incapable provider
```

---

## T-116: Runs API Lifecycle

### Spec Reference
- `docs/api/v1.md` — `POST /runs`, `GET /runs/{id}`, `GET /runs/{id}/events` (SSE), `POST /runs/{id}/cancel`
- Idempotency-Key required in first slice
- In-memory state first (terminal-only audit later)

### Historical Proposed Acceptance Criteria (attribution unverified)
The original criteria below were attributed to a `TASKS.md FINAL SYNC`, but that coordination
claim was not corroborated and is not authoritative by itself. The present implementation is a
first slice; use the current task record and implementation review before treating any item as
approved acceptance.

- `POST /runs` → `202 {run_id, state, events_url, cancel_url}`
- `GET /runs/{id}` returns run state
- `GET /runs/{id}/events` SSE stream with `run.started`, `run.progress`, `run.completed`/`run.failed`
- `POST /runs/{id}/cancel` transitions to `cancelled`
- Idempotency-Key prevents duplicate runs

### Test Cases

#### Happy Path
| Test | Description |
|------|-------------|
| `test_create_run_returns_202` | Valid request → `202` with run_id, state=pending, URLs |
| `test_get_run_returns_state` | Created run → `GET /runs/{id}` returns current state |
| `test_sse_events_stream` | Connect to events_url → receive `run.started`, progress, `run.completed` |
| `test_cancel_run_transitions` | `POST /runs/{id}/cancel` → state becomes `cancelled` |
| `test_idempotency_key_prevents_duplicate` | Same Idempotency-Key → returns existing run_id |
| `test_run_with_streaming_capability` | Request requires `streaming: true` → routes to capable provider |

#### Adversarial / Edge Cases
| Test | Description | Expected |
|------|-------------|----------|
| `test_create_run_missing_idempotency_key` | No `Idempotency-Key` header | `400 invalid_request` |
| `test_create_run_duplicate_idempotency_different_body` | Same key, different messages | `409 invalid_request` (or return existing) |
| `test_get_run_not_found` | Unknown run_id | `404 not_found` |
| `test_cancel_run_not_found` | Unknown run_id | `404 not_found` |
| `test_cancel_already_terminal` | Cancel completed/failed run | `409 invalid_request` |
| `test_sse_disconnect_reconnect` | Client disconnects, reconnects → misses events | Documented limitation (in-memory) |
| `test_sse_keepalive` | Long-running run → keepalive events sent | `{"type": "keepalive"}` every 30s |
| `test_run_provider_failure_emits_failed` | Provider returns 500 → run state `failed` | `run.failed` event with sanitized error |
| `test_run_model_routing_error` | Unroutable model → run state `failed` | `run.failed` with `capability_unsupported` |
| `test_concurrent_runs_same_provider` | Multiple runs against one provider | All progress independently |
| `test_run_payload_limits_enforced` | Exceeds 200 msgs / 400k chars | `422 invalid_request` |
| `test_run_with_invalid_capability_requirement` | Requires `telepathy` | `400 invalid_request` |

#### In-Memory State Limitations (Documented)
| Test | Description | Expected |
|------|-------------|----------|
| `test_restart_loses_nonterminal_runs` | Server restart → pending/running runs lost | Documented in KNOWN_ISSUES |
| `test_terminal_runs_survive_restart` | Completed/failed runs persisted | Only if audit log implemented |

---

## T-117: Mandatory Auth + Host/Origin + Rate Limiting

### Spec Reference
- `docs/architecture/security.md` — Mandatory auth outside `JARVIS_DEV=1`

These are acceptance targets, not evidence of current behavior: `JARVIS_DEV=1` currently bypasses
route auth but does not restrict Uvicorn's bind address. The non-loopback rejection test remains a
gap until it is implemented and run.
- DNS rebinding protection via Host/Origin validation
- Per-client token bucket rate limiting

### Acceptance Criteria (from TASKS.md)
> DNS-rebinding/Host checks; per-client rate limiting; explicit pairing before any non-loopback bind

### Test Cases

#### Mandatory Auth (outside JARVIS_DEV=1)
| Test | Description | Expected |
|------|-------------|----------|
| `test_auth_required_without_dev_flag` | `JARVIS_DEV` not set, no token | `401 unauthorized` on all privileged routes |
| `test_auth_optional_with_dev_flag` | `JARVIS_DEV=1`, no token | `200` on privileged routes (loopback only) |
| `test_dev_flag_rejected_non_loopback` | `JARVIS_DEV=1` but bind to 0.0.0.0 | Startup refusal / warning |

#### Host/Origin Validation (DNS Rebinding Protection)
| Test | Description | Expected |
|------|-------------|----------|
| `test_host_header_validation_loopback` | `Host: localhost:8000` | Allowed |
| `test_host_header_validation_localhost` | `Host: 127.0.0.1:8000` | Allowed |
| `test_host_header_rejected_external` | `Host: evil.com` | `400 invalid_request` |
| `test_host_header_rejected_ip` | `Host: 192.168.1.100:8000` | `400 invalid_request` (unless paired) |
| `test_origin_header_validation` | `Origin: https://evil.com` | `403 permission_denied` |
| `test_missing_host_header` | No Host header | `400 invalid_request` |
| `test_host_header_case_insensitive` | `Host: LOCALHOST:8000` | Allowed |

#### Rate Limiting (Token Bucket)
| Test | Description | Expected |
|------|-------------|----------|
| `test_rate_limit_allows_burst` | Burst up to bucket size | `200` for first N requests |
| `test_rate_limit_blocks_excess` | Exceed bucket + refill rate | `429 rate_limited` with `Retry-After` |
| `test_rate_limit_per_client_token` | Different tokens have independent buckets | Token A limited, Token B unaffected |
| `test_rate_limit_headers_present` | Response includes `X-RateLimit-*` | `Limit`, `Remaining`, `Reset` |
| `test_rate_limit_retry_after_seconds` | `Retry-After` header in seconds | Integer seconds |
| `test_rate_limit_window_recovery` | Wait for refill → requests allowed again | `200` after refill period |
| `test_rate_limit_websocket` | WS connections count toward limit | `429` / close 4429 on excess |

#### Pairing Flow (for non-loopback)
| Test | Description | Expected |
|------|-------------|----------|
| `test_pairing_required_non_loopback` | Bind to 0.0.0.0 without pairing | Startup refusal |
| `test_pairing_endpoint_works` | `POST /pair` with token → success | `200` + pairing confirmed |
| `test_pairing_rejected_invalid_token` | Wrong token in pairing | `401 unauthorized` |

---

## T-101: Chat Token Streaming (SSE + WS)

### Spec Reference
- `docs/architecture/provider-contract.md` — `stream()` method on Provider protocol
- `docs/api/v1.md` — SSE streaming for runs

### Test Cases

#### Happy Path
| Test | Description |
|------|-------------|
| `test_sse_streaming_tokens` | `POST /runs` with streaming model → SSE yields deltas |
| `test_ws_streaming_tokens` | WS `/ws/events` receives `run.progress` with token deltas |
| `test_streaming_emits_per_chunk` | Each provider chunk → separate SSE event |
| `test_streaming_usage_on_final` | Final event includes aggregated usage |

#### Adversarial / Edge Cases
| Test | Description | Expected |
|------|-------------|----------|
| `test_streaming_provider_timeout` | Provider times out mid-stream | `run.failed` with `timed_out` |
| `test_streaming_provider_error` | Provider returns 500 after 3 chunks | `run.failed` with sanitized error |
| `test_streaming_client_disconnect` | Client closes SSE mid-stream | Server cleans up, no resource leak |
| `test_streaming_empty_chunks` | Provider sends empty delta | Skipped or emitted as empty |
| `test_streaming_content_null` | Provider sends `content: null` | Handled gracefully (not crash) |
| `test_streaming_ambiguous_model` | Bare model with multiple streaming providers | `400 capability_unsupported` (T-105) |
| `test_streaming_without_capability` | Model has `streaming: false` | `400 capability_unsupported` |

---

## T-102: SQLite Persistence

### Spec Reference
- `docs/architecture/data-model.md` — Conversations, messages, facts schema
- Migrations run at startup

### Test Cases

#### Happy Path
| Test | Description |
|------|-------------|
| `test_migrations_run_at_startup` | Fresh DB → schema created |
| `test_create_conversation` | `POST /conversations` → 201 with ID |
| `test_add_message` | `POST /conversations/{id}/messages` → 201 |
| `test_list_conversations` | `GET /conversations` → paginated list |
| `test_get_conversation` | `GET /conversations/{id}` → messages included |
| `test_facts_crud` | Create/read/update/delete facts |
| `test_restart_survives` | Restart server → data intact |

#### Adversarial / Edge Cases
| Test | Description | Expected |
|------|-------------|----------|
| `test_migration_idempotent` | Run migrations twice → no error | Clean |
| `test_migration_rollback` | Failed migration → clean state | Documented |
| `test_conversation_not_found` | Unknown ID | `404 not_found` |
| `test_message_payload_limits` | Exceeds limits | `422 invalid_request` |
| `test_concurrent_writes_same_conversation` | Two clients add messages | Both succeed, ordered |
| `test_sql_injection_attempt` | Malicious input in messages | Parameterized queries, safe |
| `test_unicode_emoji_messages` | Emoji/CJK in messages | Stored and retrieved correctly |
| `test_large_message_100k_chars` | Max size message | Stored correctly |
| `test_delete_conversation_cascades` | Delete → messages removed | No orphan messages |

---

## T-104: Anthropic + Gemini Native Adapters

### Spec Reference
- `docs/architecture/provider-contract.md` — Provider protocol
- Tool-use mapping documented

### Test Cases

#### Happy Path
| Test | Description |
|------|-------------|
| `test_anthropic_adapter_chat` | Anthropic format → normalized response |
| `test_gemini_adapter_chat` | Gemini format → normalized response |
| `test_anthropic_tool_use` | Tool calling mapped correctly |
| `test_gemini_tool_use` | Function calling mapped correctly |
| `test_both_behind_provider_protocol` | Both satisfy `Provider` protocol |

#### Adversarial / Edge Cases
| Test | Description | Expected |
|------|-------------|----------|
| `test_anthropic_malformed_response` | Invalid JSON from Anthropic | `ProviderError` sanitized |
| `test_gemini_malformed_response` | Invalid JSON from Gemini | `ProviderError` sanitized |
| `test_anthropic_auth_failure` | 401 from Anthropic | `ProviderError` with `unauthorized` |
| `test_gemini_rate_limit` | 429 from Gemini | `ProviderError` retryable |
| `test_anthropic_streaming` | SSE stream from Anthropic | Normalized deltas |
| `test_gemini_streaming` | Stream from Gemini | Normalized deltas |
| `test_capability_reporting` | Each reports true/false/null correctly | Verified in `/api/v1/models` |

---

## Cross-Cutting Test Infrastructure

### Required Test Utilities
```python
# conftest.py additions for Phase 1
@pytest.fixture
def capability_provider():
    """FakeProvider with configurable capabilities."""
    ...

@pytest.fixture
def rate_limited_app():
    """App with rate limiting enabled, test token."""
    ...

@pytest.fixture
def paired_app():
    """App with pairing completed for non-loopback."""
    ...

@pytest.fixture
def temp_db():
    """Temporary SQLite database for persistence tests."""
    ...
```

### Hypothesis Strategies
```python
# test_strategies.py
from hypothesis import strategies as st

capability_dict = st.fixed_dictionaries({
    name: st.one_of(st.booleans(), st.none()) for name in CAPABILITY_NAMES
})

provider_with_capabilities = st.builds(
    FakeProvider,
    name=st.text(min_size=1),
    models=st.lists(st.text(min_size=1), min_size=1),
    capabilities=capability_dict,
)

idempotency_key = st.text(min_size=1, max_size=128).filter(
    lambda s: all(c.isalnum() or c in '_-' for c in s)
)
```

---

## CI Integration Requirements

Each Phase 1 task PR must:
1. Add tests to `backend/tests/`
2. Pass full matrix (3 Python × 3 OS) on GitHub Actions
3. Include adversarial cases from this document
4. Update root `TEST_REPORT.md` with new counts
5. Update `KNOWN_ISSUES.md` with any new limitations

---

## Definition of Done for Phase 1

| Task | Test Coverage Required |
|------|------------------------|
| T-105 | All capability-gated routing cases + property tests |
| T-116 | Full runs lifecycle + Idempotency-Key + SSE + cancel |
| T-117 | Mandatory auth + Host/Origin + rate limiting + pairing |
| T-101 | SSE + WS streaming + error mid-stream + disconnect |
| T-102 | Migrations + CRUD + restart survival + concurrency |
| T-104 | Both adapters + tool use + streaming + error mapping |

---

*This strategy is the QA contract for Phase 1. Lead Engineer implements; QA verifies against these cases.*