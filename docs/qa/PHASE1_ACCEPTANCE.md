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

**QA contract; what this task must *not* do:** no new transport (WS stays as it is), no provider
SDK, no change to the legacy `/chat` response.

**Risk if it slips:** T-106 (first visible UI) and T-108 (voice) cannot start; streaming stays
`false` and capability-gated requests keep failing honestly.

---

## T-104 — Native Anthropic + Gemini adapters (owner: Lead Engineer; effort ≤ 2 days; **third**)

**Starting condition (decided, ADR-013):** a native-only feature is *proven* missing through the
compatible endpoints, or T-110 begins. Until then this task does not start.

| # | Contract | Test | Effort |
| --- | --- | --- | --- |
| A-1 | Both adapters satisfy the `Provider` protocol; `httpx` only, `MockTransport` tests, no vendor SDK, no new dependency | `test_anthropic_provider_contract`, `test_gemini_provider_contract` | M |
| A-2 | Request/response mapping for text, system prompt and usage is normalized to `ChatResponse` | `test_anthropic_chat_mapping`, `test_gemini_chat_mapping` | M |
| A-3 | Tool-use mapping is documented **and** executed against T-110's normalized tool-call shape; if T-110 has not started, mark it `reported`, not `verified` (K-15) | `test_*_tool_use_mapping` | M |
| A-4 | 401 → non-retryable `unauthorized`; 429 → retryable, with `upstream_status`; bodies never echoed (ADR-010) | `test_*_auth_and_rate_limit_errors` | S |
| A-5 | Malformed/non-JSON body → sanitized `ProviderError`, never a stack trace or raw body | `test_*_malformed_response` | S |
| A-6 | Capability records stay evidence-based: "native adapter exists" is not evidence of vision/tools (ADR-008) | `test_*_capabilities_are_evidence_based` | S |
| A-7 | Streaming (once T-101 exists) is normalized by both adapters or the capability stays `false` | `test_*_streaming_normalized` | M |
| A-8 | Descriptors contain no credentials or userinfo; base URLs validated as in T-114 | `test_*_descriptor_sanitized` | S |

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
| R-1 | The app refuses to start when the bind address is not loopback (currently only middleware-level rejection) | — | S |
| R-2 | A reviewed pairing flow exists before *any* non-loopback use: explicit user action, short-lived code, no auto-trust, revocation | product: is remote access a feature? | L |
| R-3 | Behind a reverse proxy, `X-Forwarded-For`/Host handling is either supported-and-tested or explicitly refused | deployment: is a proxy supported? | M |
| R-4 | Rate-limit and concurrency limits are per-peer and per-token; WS tickets count (mostly implemented, needs the proxy case of R-3) | R-3 | S |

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
