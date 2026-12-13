# ADR-013: Phase 1 work order, and what T-104 must not depend on

- **Status:** Accepted
- **Date:** 2026-12-13
- **Decision owner:** Chief Architect
- **Applies to:** T-101 (streaming), T-102 (persistence), T-104 (Anthropic + Gemini adapters),
  and the tasks that consume them (T-106 dashboard, T-110 agents).

## Context

Three open tasks were left: T-101 chat streaming, T-102 SQLite persistence, T-104 native
Anthropic/Gemini adapters. They differ in what they unblock and in whether the groundwork exists:

| Fact (verified in the current tree) | Consequence |
| --- | --- |
| Every adapter capability (streaming, vision, tools, embeddings) is `false` with `adapter_static` evidence (ADR-008, K-08). | A client cannot request `required_capabilities: ["streaming"]` and succeed today; T-101 is the gate for the capability record to become `true`. |
| `/api/v1/runs` exists but its state, idempotency map and event history are process-local and unbounded (ADR-012, K-18, K-19, K-20). | Every later feature that needs to remember something (memory, audit, tools, dashboard history) would otherwise build on transient state. |
| The same three commercial vendors are already reachable through the OpenAI-compatible adapter (ADR-001): OpenAI, NVIDIA, DeepSeek, and Anthropic/Gemini through their compatibility endpoints. | T-104 adds *native fidelity* (streaming event shape, tool-use blocks, vendor errors), not reachability. |
| T-104's stated acceptance criterion is "tool-use mapping documented". Tool *execution* is T-110, which needs T-102 and T-104. | If T-104 lands first, tool-call mapping is specified but never executed against a real run loop; the first integration would then decide the contract by accident. |
| T-106 (dashboard) depends on T-101; `docs/qa/TEST_REPORT.md` lists T-101 as the prerequisite for a usable event stream in the UI. | The first user-visible milestone is blocked on T-101. |

## Decision

**Order: T-102 → T-101 → T-104.** T-102 and T-101 may run in parallel only if T-101 does not touch
persistence; T-104 starts after T-102 so its tool-use mapping is grounded in the persisted
run/session model rather than a later redesign.

1. **T-102 — Persistence first.** The run store is the seam every later feature sits on, and it is
   the only task whose result is a *constraint* on the others (schema, ownership, replay ids).
   It must also close the open gaps it was slated to close: K-18 (retention/eviction), K-19
   (`Last-Event-ID` replay), K-20 (session ownership before accepting `session_id`).
   Scope correction: conversation/session storage lands now; the *facts* table (long-term memory)
   is deferred to the memory milestone (T-109+ region of the plan) — there is no retrieval or
   consent model for it yet, and data-model.md derives `MemoryItem`/`EmbeddingRecord` from it.
   **Proposed engine: SQLite via the stdlib `sqlite3` module, through a persistence port with
   ordered migrations** (see "Open for review" below for why not an ORM).
   Done means: an ordered migration runner; temp-DB tests including a restart test; explicit
   retention defaults; a backup/export/delete path; and a re-run of the full suite on Windows and
   through CI (T-115).
2. **T-101 — Streaming second.** It is the smallest task by surface area (one provider port method,
   one API transport) and it flips the streaming capability from `false` to `true` once verified,
   which T-105 routing then uses. Contract to follow: `provider-contract.md` `stream_chat(request,
   cancellation) -> Async[ChatEvent]`; events flow through the existing run store/SSE path, so
   T-101 becomes *cheaper* after T-102 (replay, retention) rather than needing a second rewrite.
3. **T-104 — Native adapters last.** Do it when either (a) a required native feature is missing
   through the compatible endpoints (verified by a conformance test, not assumed), or (b) T-110
   starts and tool calling must be exercised end-to-end. Until then it is reachability already
   covered by ADR-001.

## Constraints on T-104 (architect ruling)

- **No bespoke HTTP client.** Native adapters use the already-pinned `httpx` with `MockTransport`
  tests. They must not add an `anthropic`/`google-genai` SDK, which would add two vendor SDKs, two
  more upgrade cadences and a second retry/error model beside `ProviderError`.
- **No new runtime dependencies** for T-102 or T-101 either: `sqlite3` is in the standard library.
- Capability records stay evidence-based (ADR-008): "native adapter" alone is not evidence that a
  model supports a feature; only a tested adapter path is.
- Tool-use mapping is documented **and** tested against T-110's normalized tool-call shape; if T-110
  is not started, record the mapping as `reported`, not `verified` (K-15).

## Open for review (do not treat as settled)

- **Pydantic is now a single source of truth in this environment.** `pydantic 2.14.4` is installed;
  the pinned floor is `pydantic>=2.8`. Pydantic ≥ 2.11 renamed the `populate_by_name` config key
  (older name ignored → embedded `Settings(client_token=...)` stops validating, silently). While
  preparing the CI matrix I added a version shim in `config.py` and a test that exercises it
  (`test_programmatic_settings_still_validate_field_names`). The durable fix is to pin the floor to
  the newest minor used by the team, or to align locks; that decision is the Lead Engineer's.
- **Dependency direction drift.** `config.py` imports `capabilities.py`; the architecture places
  configuration and capability policy in different modules. Not a defect today (no cycle), but the
  next slice that touches config should move the capability overrides out of it.
- **Two adapters, one capability check.** `ModelRouter.resolve` checks capabilities *after* routing;
  with ADR-003 it can only filter a `provider/model` reference, not disambiguate a bare name. This
  is intentional (routing never guesses) and is now what the property tests assert.

## Consequences

- **Benefits:** the first user-visible UI (T-106) is unblocked earliest; persistence bugs are found
  before features depend on them; no new dependencies; T-104 cannot silently fork the error or
  HTTP models.
- **Costs/risks:** T-101's value is deferred by the size of T-102; videos of "streaming chat"
  will wait. T-104 stays "reachability done, fidelity pending" (K-07) longer. The SQLite port must
  be careful about thread affinity (`check_same_thread=False` plus a single writer) and about
  failing migrations without discarding user data (data-model.md).
- **Revisit when:** a vendor feature needed by the product is missing through compatible endpoints;
  T-110 starts; or T-102's storage exceeds what one process can serve.

## Alternatives considered

- **T-101 first (streaming):** fastest visible demo, but it would sit on the transient run store and
  be reworked when T-102 lands; rejected.
- **T-104 first (breadth):** adds vendors that are already reachable and defers the two tasks that
  unblock the product; rejected.
- **All three in parallel:** the two strongest are both backend-lifetime tasks; parallel editing of
  `api.py`/`runs.py` violates the one-owner rule and landed defects already (see COLLABORATION_LOG).
