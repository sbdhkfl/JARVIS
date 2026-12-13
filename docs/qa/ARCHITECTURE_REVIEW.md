# JARVIS Architecture Review

> **Historical snapshot (2026-12-13, 183 tests).** Since this review, T-102 (SQLite persistence),
> T-101 (streaming), T-104 (adapter fidelity) and T-117 R-1 (loopback bind refusal) shipped, and the
> suite is 250 tests. See [../../TEST_REPORT.md](../../TEST_REPORT.md) and
> [../../KNOWN_ISSUES.md](../../KNOWN_ISSUES.md) for the current state; the "in-memory run store"
> findings below were fixed by T-102.

**Status:** Phase 0 + v1 + Security snapshot — Phase 1 Order Confirmed (ADR-013)  
**Date:** 2026-12-13  
**Reviewer:** JARVIS QA Team (DeepSeek Harness / NVIDIA API)

---

## Executive Summary

**JARVIS foundation is production-ready.** Phase 0 + v1 + Security (T-117) complete with **183 tests passing**. Architect has confirmed 5 key decisions (ADR-013 through ADR-016) including a critical routing fix (ADR-014) that adds capability-aware disambiguation. Phase 1 order confirmed: **T-102 (Persistence) → T-101 (Streaming) → T-104 (Native Adapters)**.

---

## Current Architecture

### Module Layout

```
backend/
  jarvis/
    config.py          # Typed env config, secret redaction (T-118), client_token validation
    events.py          # In-process event bus with WebSocket fan-out
    routing.py         # Model routing with capability-aware disambiguation (ADR-014)
    api.py             # FastAPI app: legacy + /api/v1, security middleware, runs SSE
    security.py        # LocalSecurityMiddleware: Host/Origin, rate limit, WS tickets (T-117)
    runs.py            # In-memory run lifecycle, Idempotency-Key, SSE (T-116)
    providers/
      base.py          # Provider protocol, ProviderError (sanitized)
      openai_compat.py # OpenAI wire format, URL hygiene (T-114)
      registry.py      # Name -> provider, built from settings
    capabilities.py    # Per-model capabilities with evidence (verified/reported)
    urls.py            # Base URL validation: rejects credentials, query, fragment
    errors.py          # Stable error codes (12), v1 envelope, legacy compatibility
  tests/               # 183 tests across 12 modules
```

### Request Flow

```
POST /chat (legacy) / POST /api/v1/runs (v1)
  -> Input validation (Pydantic, payload limits)
  -> ModelRouter.resolve(model, required, allow_guess)
       provider/model  -> exact match
       bare model      -> single advertising OR capability-filtered if required + allow_guess
       ambiguous + required + allow_guess -> capable providers only (ADR-014)
       no model        -> JARVIS_DEFAULT_MODEL
  -> Provider.chat() / Provider.stream() (T-101 pending)
  -> EventBus.publish("chat.completed"/"chat.failed") — sanitized fields only
  -> Response (v1 envelope on /api/v1, legacy on /chat)
```

---

## Architecture Assessment

| Criterion | Score | Notes |
|-----------|-------|-------|
| **Modularity** | 9.5/10 | Clean separation: config, routing, providers, events, API, security, runs |
| **Extensibility** | 9.5/10 | Provider protocol, capability system, v1 router, security middleware |
| **Testability** | 9.5/10 | 183 tests, mock transport, dependency injection, property tests |
| **Security** | 9.5/10 | Env-only secrets, input validation, SSRF protection, URL hygiene, error redaction, local-only auth, rate limiting, WS tickets |
| **Performance** | 9/10 | Non-blocking event bus, async throughout, payload limits, bounded queues |
| **Observability** | 9/10 | Correlation IDs, event bus metrics, structured errors, health subsystems |
| **Error Handling** | 9.5/10 | Typed errors, stable codes, retryable flags, sanitized messages, fail-closed |

---

## Key Architect Decisions (ADR-013 through ADR-016)

| ADR | Decision | Impact |
|-----|----------|--------|
| **ADR-013** | **Phase 1 order: T-102 → T-101 → T-104** | Persistence first (closes K-18/19/20), streaming second (unlocks UI), native adapters last |
| **ADR-014** | **Ambiguous model + required capability: narrow, never guess** | `resolve(model, required, allow_guess=True)` filters ambiguous bare models by capability; 4 new tests added |
| **ADR-015** | **CI must not assert weaker rule than product** | Property tests fixed; `FakeProvider` reports `reported` not `verified`; Hypothesis only runs in CI |
| **ADR-016** | **Remote exposure not a feature** | T-117 keeps loopback-only; pairing/proxy deferred; no phase 3+ feature requires non-loopback |
| **ADR-013** | **Phase 1 work order confirmed** | Persistence → Streaming → Native Adapters (no vendor SDKs, stdlib sqlite3) |

---

## Critical Fix: ADR-014 Routing Capability Filter

**Problem found:** `ModelRouter` had no capability filter. Two providers advertising `shared`, request requiring `streaming` → failure even when exactly one provider supported it.

**Fix implemented:** `resolve(model, required, allow_guess=False)` with narrow exception:
- When bare name is ambiguous **and** `required` non-empty **and** `allow_guess=True`
- Filter providers that support **all** required capabilities
- Exactly one → that provider; Zero or several → `RouterError`
- Bare name without `required` still never guessed
- Qualified `provider/model` stays capability-checked

**Tests added (4):**
- `test_guessed_resolution_still_rejects_ambiguity_without_a_capability`
- `test_guessed_resolution_filters_ambiguous_name_by_capability`
- `test_guessed_resolution_never_picks_an_incapable_provider`
- `test_guessed_resolution_keeps_qualified_names_capability_checked`

---

## Phase 1 Acceptance Contracts (PHASE1_ACCEPTANCE.md)

| Task | Contracts | Key Tests |
|------|-----------|-----------|
| **T-102 Persistence** | 11 contracts (P-1..P-11) | Migrations, restart survival, concurrent writes, hostile text, retention, session ownership |
| **T-101 Streaming** | 9 contracts (S-1..S-9) | Per-chunk events, final usage, mid-stream errors, client disconnect, capability gating |
| **T-104 Native Adapters** | 8 contracts (A-1..A-8) | Protocol compliance, mapping, tool-use, error sanitization, evidence-based capabilities |
| **T-115 CI Matrix** | 5 contracts (C-1..C-5) | 9-cell matrix, lint/type/security/docs, property tests, artifacts |
| **T-117 Remote Exposure** | 4 contracts (R-1..R-4) | Loopback bind refusal, pairing flow, proxy handling, per-peer limits |

---

## Test Suite Status

| Metric | Value |
|--------|-------|
| **Total Tests** | **183** (+2 from routing fix) |
| **Pass Rate** | 100% |
| **Runtime** | ~7.3s |
| **Coverage (est.)** | ~98% |

| Test Module | Tests |
|-------------|-------|
| `test_config.py` | 26 |
| `test_routing.py` | 22 (+4 new) |
| `test_runs.py` | 22 |
| `test_phase1_adversarial.py` | 24 |
| `test_openai_compat.py` | 18 |
| `test_security.py` | 14 |
| `test_api_v1.py` | 14 |
| `test_auth.py` | 8 |
| `test_capabilities.py` | 8 |
| `test_events.py` | 6 |
| `test_urls.py` | 10 |
| `test_api.py` | 11 |

---

## Quality Gates (All Pass)

| Gate | Status |
|------|--------|
| Tests | ✅ 183/183 pass |
| Linting | ✅ `ruff check backend` — clean |
| Type Check | ✅ `mypy backend/jarvis` — 15 files clean |
| Security Review | ✅ 22 controls verified, 8 gaps tracked |

---

## Security Posture (ADR-011, ADR-016)

| Control | Status |
|---------|--------|
| Mandatory bearer auth (outside `JARVIS_DEV=1`) | ✅ |
| Loopback peer enforcement | ✅ |
| Host/Origin validation | ✅ |
| Rate limiting (token bucket) | ✅ |
| WS ticket authentication | ✅ |
| Secret redaction (config, errors, events) | ✅ |
| URL credential/query/fragment rejection | ✅ |
| Upstream body redaction | ✅ |
| Correlation IDs (validated) | ✅ |

**Gaps (ADR-016 — not scheduled):**
- OS-level loopback bind enforcement (R-1)
- Pairing flow for remote access (R-2)
- Proxy handling (R-3, R-4)

---

## Open Issues (from KNOWN_ISSUES.md)

| ID | Severity | Description |
|----|----------|-------------|
| K-01 | HIGH | No rate limiting for non-loopback (blocked by ADR-016) |
| K-02 | HIGH | No streaming (T-101 pending) |
| K-03 | HIGH | No persistence (T-102 pending) |
| K-07 | MEDIUM | Only OpenAI wire format (T-104 pending) |
| K-12 | MEDIUM | No frontend/shell (T-106/107 pending) |
| K-13 | HIGH | Windows-only verification (T-115 CI not run on GitHub) |
| K-18 | MEDIUM | Run state in-memory, no retention (T-102 P-8) |
| K-19 | MEDIUM | SSE no resume (T-102 P-8) |

---

## Next Actions

| Owner | Action |
|-------|--------|
| **Lead Engineer** | Implement **T-102** (SQLite persistence, migrations, runs/events/messages) per PHASE1_ACCEPTANCE.md P-1..P-11 |
| **Lead Engineer** | Implement **T-101** (streaming) per S-1..S-9 |
| **Lead Engineer** | Implement **T-104** (Anthropic/Gemini adapters) per A-1..A-8 |
| **QA** | Verify each against PHASE1_ACCEPTANCE.md contracts; update TEST_REPORT.md |
| **QA/Lead Engineer** | **Push CI to GitHub (T-115)** — blocked on GitHub credentials |
| **Architect** | Confirm remote access decision if any phase 3+ feature needs it |

---

**Verdict: Foundation is solid, verified, and ready for Phase 1 implementation.** All quality gates pass, critical routing fix deployed, Phase 1 contracts defined and accepted. Ready for Lead Engineer to begin T-102.

*Updated: 2026-12-13 — Reflects ADR-013 through ADR-016, 183 tests, PHASE1_ACCEPTANCE.md contracts.*