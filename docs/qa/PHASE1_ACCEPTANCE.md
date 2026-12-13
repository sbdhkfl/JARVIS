# Phase 1 acceptance contracts — T-102, T-101, T-104, T-115

**Status:** Active. This is the QA contract each remaining Phase 1 task is accepted against.
**Author:** Chief Architect (DeepAI Code). **Verifier:** QA. **Implementer:** Lead Engineer.
**Date:** 2026-12-13. **Supersedes** nothing; it *refines* `docs/qa/PHASE1_TEST_STRATEGY.md`, which
stays the long-form inventory.

## How this is used

1. The Lead Engineer implements one task and marks it `done` **only** with the rows below executed.
2. QA verifies against the same rows: every row must have a named test in `backend/tests/`, and
   "evidence" must be a command whose output QA can reproduce.
3. A row may be dropped only by an ARCH decision written in `DECISIONS.md` with a reason. A dropped
   row becomes a `KNOWN_ISSUES.md` entry — never silence.
4. Effort tags are part of the contract: **S** ≈ ≤½ day, **M** ≈ 1–2 days, **L** ≈ 3+ days. If a
   task's rows do not fit the effort allowed below, the task is split, not stretched.

Local runs are Windows-only in this environment: no Linux/macOS, no Docker, no WSL, no other Python
interpreter. Cross-platform proof exists only through the CI matrix (T-115).

---

## T-102 — Persistence (owner: Lead Engineer; effort ≤ 2 days; **next** per ADR-013)

**Scope (decided):** runs, run events, sessions/conversations and messages. **`facts` is out of
scope** (memory milestone). **No new runtime dependency**: stdlib `sqlite3`. **No ORM.**

| # | Contract | Test | Evidence | Effort |
| --- | --- | --- | --- | --- |
| P-1 | The storage used in production and the store used in tests are the same implementation (no in-memory double) | temp-DB fixture drives the API | `pytest backend/tests/test_persistence.py` | S |
| P-2 | Ordered, versioned migrations create the schema on an empty DB and are idempotent (second run is a no-op) | `test_migrations_create_schema`, `test_migrations_idempotent` | same | S |
| P-3 | A migration that fails leaves the DB unchanged (single transaction per migration) | `test_failed_migration_rolls_back` | same | M |
| P-4 | A new process reads runs, events and messages written by an earlier one ("survives restart") | `test_data_survives_restart` (two sequential engines on one file), not a process that imports twice | same | M |
| P-5 | Concurrent writes from two clients on one conversation both succeed and stay ordered | `test_concurrent_writes_are_ordered` | same | S |
| P-6 | Hostile text (SQLi payloads, emoji/CJK/RTL, 100k chars) is stored and retrieved byte-identically; queries are parameterized | `test_hostile_text_round_trips` | same | S |
| P-7 | Deleting a conversation removes its messages (no orphans; foreign keys on) | `test_delete_cascades` | same | S |
| P-8 | Retention/eviction has a documented default **and** a test; SSE replay (`Last-Event-ID`) is bounded by it (closes K-18, K-19) | `test_retention_evicts_old_runs`, `test_replay_after_eviction_restarts_stream` | same | M |
| P-9 | A non-null `session_id` is accepted **only** with an ownership check; before that it stays rejected (K-20) | `test_session_id_requires_ownership` | same | M |
| P-10 | `TestClient` and the real server open one writer; cleanup closes connections (no `ResourceWarning`, no locked file on Windows) | `test_connections_are_closed` | same | S |
| P-11 | With SQLite in place, `TestClient` calls through to the app's real store — no test-only in-memory shim | review of fixture | grep for in-memory store in `backend/tests` | S |

**QA contract; what this task must *not* do:** no session ownership model beyond P-9, no `facts`, no
ORM, no migration framework dependency, no change to the v1 run envelope shapes.

**Status 2026-12-13: implemented.** Row → actual test (the contracts above were written before the
tests; these names are the ones that exist, evidence command for all of them:
`.\.venv\Scripts\python.exe -m pytest backend/tests/test_persistence.py -p no:cacheprovider`):

| Row | Implemented as | Note |
| --- | --- | --- |
| P-1 | `test_app_uses_the_same_store_in_tests_and_production`, `test_in_memory_store_is_still_queryable` | `create_app(database_file=...)` drives the same `SqliteStore` |
| P-2 | `test_migrations_create_schema`, `test_migrations_idempotent` | |
| P-3 | `test_failed_migration_rolls_back` | a broken migration 2 leaves migration 1 only, and is recorded so the next start reports it |
| P-4 | `test_runs_survive_restart`, `test_interrupted_run_is_recovered_as_failed` | two sequential engines on one file; plus a two-process Uvicorn proof in `TEST_REPORT.md` |
| P-5 | `test_concurrent_writes_are_ordered` | `MAX(seq)+1` inside the write transaction |
| P-6 | `test_hostile_text_round_trips` | SQLi, emoji, CJK, RTL, 100k chars, byte-identical |
| P-7 | `test_delete_cascades` | `PRAGMA foreign_keys = ON` + `ON DELETE CASCADE` |
| P-8 | `test_retention_evicts_old_rows`, `test_retention_never_deletes_named_conversations`, `test_event_replay_after_restart`, `test_events_are_bounded_per_run` | replay bounded by `MAX_STORED_EVENTS = 1000`; named/non-empty conversations are never auto-deleted (stricter than "replay restarts the stream") |
| P-9 | `test_session_id_still_requires_ownership` | still `422` until ownership exists (K-20) |
| P-10 | `test_store_connections_are_closed` | the file can be deleted right after the store closes |
| P-11 | review: `grep -r "in-memory store" backend/tests` finds no shim; the fixture passes a real file | |

**Risk if it slips:** every later feature (memory, agents, audit) would build on state that dies
with the process.

---

## T-101 — Streaming (owner: Lead Engineer; effort ≤ 1 day; **second**)

**Scope:** `stream_chat(request, cancellation)` on the provider port, deltas emitted as run events on
the existing SSE/WS paths, streaming capability flipped to `true` **with adapter evidence**.

| # | Contract | Test | Effort |
| --- | --- | --- | --- |
| S-1 | Each provider chunk becomes exactly one delta event, in order, with no duplicated text when reassembled | `test_stream_yields_one_event_per_chunk` | S |
| S-2 | Final event carries aggregated usage; nothing is lost when the stream ends | `test_stream_final_event_has_usage` | S |
| S-3 | Provider 500 mid-stream → `run.failed` with sanitized `ProviderError` fields only (ADR-010) | `test_stream_provider_error_mid_stream` | S |
| S-4 | Provider timeout mid-stream → `run.failed`, `code=timed_out`, retryable flag per contract | `test_stream_timeout_mid_stream` | S |
| S-5 | Client disconnects (SSE and WS) mid-stream → cancellation reaches the adapter, run is `cancelled`, no leaked task | `test_stream_client_disconnect_cancels` | M |
| S-6 | Empty and null deltas are handled without crashing and without emitting empty events | `test_stream_empty_and_null_deltas` | S |
| S-7 | `streaming` is `false` or `null` for the model → `capability_unsupported` / `capability_unknown`, never a silent fallback to non-streaming | `test_stream_requires_capability` | S |
| S-8 | Capability flips to `true` only with `probe`-or-verified evidence (ADR-008), not by user override | `test_streaming_capability_requires_evidence` | S |
| S-9 | Cancellation is idempotent and cancel-during-stream does not produce a second terminal event | `test_cancel_during_stream_is_idempotent` | S |

**Status 2026-12-13: implemented.** Evidence command for all rows:
`.\.venv\Scripts\python.exe -m pytest backend/tests/test_streaming.py -p no:cacheprovider`.

| Row | Implemented as | Deviation, stated openly |
| --- | --- | --- |
| S-1 | `test_streaming_run_emits_deltas_then_completes`, `test_delta_events_are_unique_and_ordered`, `test_sse_and_result_agree_on_the_text` | |
| S-2 | `test_adapter_reports_usage_from_the_final_chunk`, `test_streaming_run_emits_deltas_then_completes` (`result.usage`) | |
| S-3 | `test_stream_failure_keeps_what_was_already_streamed`, `test_adapter_stream_http_error_is_safe_and_typed`, `test_streaming_adapter_exception_is_isolated_and_redacted` | status-only message; the partial text is returned as `error.partial_content` (ADR-017) |
| S-4 | `test_stream_timeout_is_reported_as_timed_out`, `test_slow_but_steady_stream_is_not_cut_off` | the deadline is rescheduled per chunk (ADR-017) |
| S-5 | `test_cancel_stops_a_stream_mid_flight` | **deviation:** an SSE client disconnect does not cancel the run — the run continues and stays readable, because a streamed answer is stored state (ADR-017). Explicit `POST /runs/{id}/cancel` cancels. A per-connection cancellation would discard a run the user may re-read. |
| S-6 | `test_adapter_parses_openai_sse_chunks` (role-only and blank chunks are skipped) | |
| S-7 | `test_streaming_requires_the_streaming_capability`, `test_stream_flag_narrows_an_ambiguous_model` | unknown capability names are rejected by the existing `capability_unknown` path (`test_runs.py`) |
| S-8 | `test_capabilities_default_to_adapter_limits`, `test_v1_models_lists_capabilities_with_evidence`, `test_streaming_is_advertised_as_implemented_not_verified` | implemented code path → `supported: true` with `adapter_static`/`reported`, **never** `verified` (ADR-017); a user override cannot make it `verified` |
| S-9 | `test_cancel_stops_a_stream_mid_flight` + existing idempotent-cancel coverage in `test_runs.py` | one terminal event by construction (`_finish` returns early in a terminal state) |

**QA contract; what this task must *not* do:** no new transport (WS stays as it is), no provider
SDK, no change to the legacy `/chat` response.

**Risk if it slips:** T-106 (first visible UI) and T-108 (voice) cannot start; streaming stays
`false` and capability-gated requests keep failing honestly.

---

## T-104 — Provider adapter fidelity (owner: Lead Engineer; effort ≤ 2 days; **third**)

**Starting condition (decided, ADR-013):** a native-only feature is *proven* missing through the
compatible endpoints, or T-110 begins. Until then this task does not start.

**Resolution 2026-12-13 (ARCH as Lead Engineer):** the starting condition was **not** met (no
native-only feature is proven missing; both vendors are reachable through the compatible adapter),
so no Anthropic/Gemini adapters were written. The fidelity work that *was* provably missing in the
existing adapter was done instead — streaming, transient errors, usage reporting — and the rows
below are restated against it. Documented in `DECISIONS.md` (ADR-017) and `TASKS.md` T-104.

| Row | Contract restated for the shipped adapter | Implemented as |
| --- | --- | --- |
| A-1 | The adapter satisfies the `Provider` protocol (incl. `stream_chat`); `httpx` only, `MockTransport` tests, no vendor SDK, no new dependency | `test_adapter_parses_openai_sse_chunks` suite (`test_streaming.py`), `test_openai_compat.py` — `pyproject.toml` dependencies unchanged |
| A-2 | Request/response mapping for text, system prompt and usage is normalized to `ChatResponse` | `test_successful_chat_maps_request_and_response`, `test_adapter_reports_usage_from_the_final_chunk` |
| A-3 | Tool-use mapping documented and executed against T-110's shape; otherwise `reported`, not `verified` (K-15) | **not implemented** — tool calling is still `false` and T-110 has not started (K-09); no claim is made |
| A-4 | 429 → retryable with `upstream_status`; bodies never echoed (ADR-010) | `test_adapter_stream_http_error_is_safe_and_typed`, `test_retry_gives_up_after_the_configured_attempts`, `test_transient_429_is_retried_once`, `test_server_error_is_not_retried`, `test_client_error_is_not_retried_and_not_retryable` |
| A-5 | Malformed/non-JSON body → sanitized `ProviderError`, never a stack trace or raw body | `test_adapter_rejects_a_malformed_chunk`, existing `test_malformed_response_*` |
| A-6 | Capability records stay evidence-based | `test_capabilities_default_to_adapter_limits`, `test_capability_override_is_marked_user_override` |
| A-7 | Streaming normalized by the adapter or the capability stays `false` | `test_adapter_parses_openai_sse_chunks`, `test_adapter_stream_requests_stream_mode_and_usage`, `test_adapter_stream_transport_error_is_retryable` |
| A-8 | Descriptors contain no credentials or userinfo; base URLs validated as in T-114 | `test_adapter_rejects_credentials_in_base_url`, `test_adapter_rejects_query_in_base_url` |

**QA contract; what this task must *not* do:** no vendor SDK dependency, no second error model, no
provider-specific fields on public API models.

---

## T-115 — CI matrix (owner: QA; **blocked on a push**)

| # | Contract | Effort |
| --- | --- | --- |
| C-1 | All 9 matrix cells (`3.11/3.12/3.13` × `ubuntu/macos/windows`) run the suite green, and the run URL is recorded in `TEST_REPORT.md` | — |
| C-2 | Lint, type-check, security (pip-audit, gitleaks) and docs jobs are green | — |
| C-3 | A deliberately-failing test fails the run (the workflow is not vacuous) | — |
| C-4 | Hypothesis is installed on the CI legs (it is in the dev extra now) and the property tests **execute** there — this is the only place they run, see K-21 | — |
| C-5 | Failure artifacts (`test-results.xml`, `pip-audit-report.json`) are downloadable for a red cell | — |

Not started: no GitHub credentials in this environment (see `TASKS.md`, "Push to GitHub").

---

## T-117 — remote exposure (owner: Lead Engineer; **decision required, do not implement blind**)

These rows are *the* hardening items `SECURITY_REVIEW.md` still lists. They are frozen until the
product decision below is made, because each one assumes an answer.

| # | Contract | Depends on | Effort |
| --- | --- | --- | --- |
| R-1 | The app refuses to start when the bind address is not loopback (currently only middleware-level rejection) | — | S || R-2 | A reviewed pairing flow exists before *any* non-loopback use: explicit user action, short-lived code, no auto-trust, revocation | product: is remote access a feature? | L |
| R-3 | Behind a reverse proxy, `X-Forwarded-For`/Host handling is either supported-and-tested or explicitly refused | deployment: is a proxy supported? | M |
| R-4 | Rate-limit and concurrency limits are per-peer and per-token; WS tickets count (mostly implemented, needs the proxy case of R-3) | R-3 | S |

**Status 2026-12-13: R-1 implemented and verified live; R-2…R-4 stay frozen (ADR-016).**

R-1 shipped as `backend/jarvis/__main__.py` (`python -m jarvis`): it validates `--host` with the same
loopback predicate the middleware uses and exits **before** Uvicorn binds, default `127.0.0.1`.
Evidence: `.\.venv\Scripts\python.exe -m pytest backend/tests/test_server_entrypoint.py`, plus the
live proofs in `TEST_REPORT.md` (`--host 0.0.0.0` refused; loopback health 200; LAN address
unreachable). R-2 (pairing), R-3 (proxy) and R-4 (token-scoped limits) are product decisions, not
implementation gaps: they stay listed in `KNOWN_ISSUES.md` (K-24, K-01 closed) and are not
scheduled.

---

## Phase 2–6 minimum slices (owner: Lead Engineer; scope decisions)

Each of these is a *product* slice: the smallest version that a real user can use, not a framework.
Cross-referenced from `DEVELOPMENT_PLAN.md`.

| Phase | Minimum slice (do this) | Not in the slice (name it, don't build it) | Prereqs |
| --- | --- | --- | --- |
| 2 | T-104 only if a native feature is proven missing; otherwise mark Phase 2 capability work as covered by T-105 | Native-fidelity streaming for vendors already reachable via the compatible API | T-102, T-110 |
| 3 | T-106: chat + provider status + event log, one Playwright round-trip against the local backend | Theming, i18n, settings UI, offline mode | T-101 |
| 4 | A PWA (installable, offline shell) unless a desktop-only capability is accepted | Tauri, auto-update, tray, autostart | T-106 |
| 5 | T-108 push-to-talk STT + TTS with an explicit permission prompt; T-109 screen capture as one-shot, consent-gated | Wake word, continuous listening, video, OCR pipeline | T-101, T-106 |
| 6 | T-110 one write-capable tool behind an approval gate + T-111 dry-run of one automation | Multi-agent planning, tool marketplace, unattended automation | T-102, T-104 |

**Standing rule for all of them:** local-first, loopback-only, explicit consent for anything that
leaves the machine (models are remote APIs — the consent text must say so), and no feature that
deletes or overwrites user data without a dry run.
