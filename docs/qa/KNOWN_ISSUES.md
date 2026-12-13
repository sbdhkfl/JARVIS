# JARVIS Known Issues

**Purpose:** Centralized tracking of all known issues, bugs, limitations, and technical debt.

**Status:** Updated 2026-12-13 — Reflects ADR-013 through ADR-016, 183 tests passing, PHASE1_ACCEPTANCE.md contracts.

---

## Issue Format

```markdown
### ISSUE-XXX: [Short Title]

- **ID:** ISSUE-XXX
- **Severity:** CRITICAL / HIGH / MEDIUM / LOW / INFO
- **Type:** BUG / LIMITATION / TECH_DEBT / SECURITY / PERFORMANCE / DOCS
- **Component:** [Module/Component name]
- **Status:** OPEN / IN_PROGRESS / BLOCKED / FIXED / WONT_FIX / DUPLICATE
- **Reported By:** [Agent]
- **Assigned To:** [Agent]
- **Created:** YYYY-MM-DD
- **Updated:** YYYY-MM-DD
- **Related Tasks:** [Task IDs]
- **Related PRs:** [PR numbers]
- **Description:** [Detailed description]
- **Reproduction Steps:** [Steps to reproduce]
- **Expected Behavior:** [What should happen]
- **Actual Behavior:** [What actually happens]
- **Evidence:** [Logs, screenshots, test results]
- **Root Cause:** [If known]
- **Workaround:** [If any]
- **Fix Plan:** [How to fix]
- **Verification:** [How to verify fix]
```

---

## Issue Index (Current)

| ID | Severity | Type | Component | Status | Title |
|----|----------|------|-----------|--------|-------|
| K-01 | HIGH | SECURITY | Auth | OPEN | No rate limiting/Host checks for non-loopback (ADR-016 deferred) |
| K-02 | HIGH | LIMITATION | Streaming | OPEN | No streaming (T-101 pending) |
| K-03 | HIGH | LIMITATION | Persistence | OPEN | No persistence (T-102 pending) |
| K-04 | HIGH | LIMITATION | Frontend | OPEN | No frontend/shell (T-106/107 pending) |
| K-05 | HIGH | TECH_DEBT | CI/CD | OPEN | Windows-only verification (T-115 CI not run on GitHub) |
| K-06 | MEDIUM | LIMITATION | Provider | OPEN | Only OpenAI wire format (T-104 pending) |
| K-07 | MEDIUM | LIMITATION | Events | OPEN | Event bus in-process, non-durable |
| K-08 | MEDIUM | LIMITATION | Capabilities | OPEN | Capabilities report `false` for streaming/vision/tools |
| K-09 | MEDIUM | LIMITATION | Tools | OPEN | No tools, function calling or images |
| K-10 | MEDIUM | TECH_DEBT | Config | OPEN | `models` in provider config is hand-written |
| K-11 | LOW | TECH_DEBT | WS | OPEN | WebSocket idle keepalive is 30s |
| K-12 | MEDIUM | LIMITATION | Frontend | OPEN | No frontend or desktop shell |
| K-13 | HIGH | BLOCKER | CI/CD | OPEN | Cross-platform claims untested (T-115 CI not run) |
| K-14 | LOW | DOCS | Legacy | OPEN | Legacy routes have no deprecation date |
| K-15 | MEDIUM | TECH_DEBT | Capabilities | OPEN | Capability evidence is `adapter_static` only |
| K-16 | HIGH | SECURITY | Config | FIXED | ConfigError leaked ValidationError (T-118) |
| K-17 | MEDIUM | SECURITY | WS | OPEN | Browser WS cannot send Authorization header |
| K-18 | MEDIUM | LIMITATION | Runs | OPEN | Run state in-memory, no retention (T-102 P-8) |
| K-19 | MEDIUM | LIMITATION | Runs | OPEN | SSE no resume from Last-Event-ID (T-102 P-8) |
| K-20 | MEDIUM | SECURITY | Auth | OPEN | Session ownership model incomplete (T-102 P-9) |
| K-21 | LOW | TECH_DEBT | Tests | OPEN | Hypothesis tests only run on CI (not local) |
| K-22 | LOW | TECH_DEBT | Routing | OPEN | `allow_guess` wiring in api.py (K-23) |
| K-23 | MEDIUM | TECH_DEBT | API | OPEN | `allow_guess` wiring in api.py (logged for Lead Engineer) |
| ROUTING-001 | HIGH | BUG | Routing | FIXED | Capability filter missing on ambiguous models (ADR-014) |

---

## Open Issues (Current)

### K-01: No Rate Limiting/Host Checks for Non-Loopback (ADR-016 Deferred)
- **Severity:** HIGH
- **Type:** SECURITY
- **Component:** Auth
- **Status:** OPEN (ADR-016 deferred)
- **Related Tasks:** T-117 (R-1), ADR-016
- **Description:** Auth is now mandatory unless `JARVIS_DEV=1`, but remote pairing and OS-level bind enforcement are deferred. A local browser page can still reach the loopback API.
- **Fix Plan:** Implement R-1 (refuse non-loopback bind) and R-2/R-3/R-4 when remote access becomes a product requirement
- **Blocked On:** Product decision (is remote access a feature?)

### K-02: No Streaming (T-101 Pending)
- **Severity:** HIGH
- **Type:** LIMITATION
- **Component:** Streaming
- **Status:** OPEN
- **Related Tasks:** T-101 (second per ADR-013)
- **Description:** Chat responses arrive only when the provider finishes; poor UX for long answers and blocks early voice output.
- **Fix Plan:** Implement `stream_chat()` on provider port, deltas as run events, capability `streaming` flipped with evidence
- **Dependencies:** T-102 (persistence first per ADR-013)

### K-03: No Persistence (T-102 Pending)
- **Severity:** HIGH
- **Type:** LIMITATION
- **Component:** Persistence
- **Status:** OPEN (next per ADR-013)
- **Related Tasks:** T-102 (first per ADR-013)
- **Description:** Conversations are stateless; nothing survives a restart. Run state is in-memory (K-18).
- **Fix Plan:** SQLite via stdlib `sqlite3`, ordered migrations, runs/events/messages (no `facts` in first slice)

### K-04: No Frontend/Shell (T-106/107 Pending)
- **Severity:** HIGH
- **Type:** LIMITATION
- **Component:** Frontend
- **Status:** OPEN
- **Related Tasks:** T-106, T-107 (blocked on Rust)
- **Description:** No user-facing application yet, only an API.
- **Fix Plan:** React/TS dashboard (T-106) after T-101; PWA first, Tauri deferred (ADR-016)

### K-05: Windows-Only Verification (T-115 CI Not Run)
- **Severity:** HIGH
- **Type:** TECH_DEBT
- **Component:** CI/CD
- **Status:** OPEN
- **Related Tasks:** T-115 (CI matrix)
- **Description:** Cross-platform claims are untested; CI workflow exists but never run on GitHub Actions.
- **Fix Plan:** Push CI to GitHub, enable runners, verify 9-cell matrix (3.11/3.12/3.13 × ubuntu/macos/windows)

### K-06: Only OpenAI Wire Format (T-104 Pending)
- **Severity:** MEDIUM
- **Type:** LIMITATION
- **Component:** Provider
- **Status:** OPEN
- **Related Tasks:** T-104 (third per ADR-013)
- **Description:** Anthropic and Gemini native APIs need adapters (their OpenAI-compatible gateways work today).
- **Fix Plan:** Native adapters using `httpx`, no vendor SDKs, evidence-based capabilities

### K-07: Event Bus In-Process, Non-Durable
- **Severity:** MEDIUM
- **Type:** LIMITATION
- **Component:** Events
- **Status:** OPEN
- **Description:** No replay for late subscribers; workers do not share events; unsuitable as audit log.
- **Fix Plan:** Durable log when scaling (T-102 / message broker)

### K-08: Capabilities Report `false` for Streaming/Vision/Tools
- **Severity:** MEDIUM
- **Type:** LIMITATION
- **Component:** Capabilities
- **Status:** OPEN
- **Related Tasks:** T-101, T-104, T-105
- **Description:** Adapter truly lacks these, so capability-aware routing cannot select a capable model yet.
- **Fix Plan:** Flip to `true` with probe/verified evidence when adapters implement them (T-101, T-104)

### K-09: No Tools, Function Calling or Images
- **Severity:** MEDIUM
- **Type:** LIMITATION
- **Component:** Tools
- **Status:** OPEN
- **Related Tasks:** T-105, T-110
- **Description:** Text chat only. Tool-use mapping documented but not implemented.

### K-10: `models` in Provider Config is Hand-Written
- **Severity:** MEDIUM
- **Type:** TECH_DEBT
- **Component:** Config
- **Status:** OPEN
- **Description:** Nothing discovers models from the provider automatically.
- **Fix Plan:** Model discovery from provider (future enhancement)

### K-11: WebSocket Idle Keepalive is 30s
- **Severity:** LOW
- **Type:** TECH_DEBT
- **Component:** WS
- **Status:** OPEN
- **Description:** Client that disconnects while idle holds subscription until next send fails.
- **Fix Plan:** Revisit with T-101 streaming

### K-12: No Frontend or Desktop Shell
- **Severity:** MEDIUM
- **Type:** LIMITATION
- **Component:** Frontend
- **Status:** OPEN
- **Related Tasks:** T-106, T-107 (blocked: Rust toolchain absent)
- **Description:** No user-facing application yet, only an API.

### K-13: Cross-Platform Claims Untested (T-115 CI Not Run)
- **Severity:** HIGH
- **Type:** BLOCKER
- **Component:** CI/CD
- **Status:** OPEN
- **Related Tasks:** T-115
- **Description:** CI workflow exists but never run on GitHub Actions; no Linux/macOS/Python 3.11-3.12 evidence.
- **Fix Plan:** Push to GitHub, enable runners

### K-14: Legacy Routes Have No Deprecation Date
- **Severity:** LOW
- **Type:** DOCS
- **Component:** Legacy
- **Status:** OPEN
- **Description:** Two surfaces (`/chat` and `/api/v1/runs`) coexist; clients need a schedule.
- **Fix Plan:** Set when dashboard lands (T-106)

### K-15: Capability Evidence is `adapter_static` Only
- **Severity:** MEDIUM
- **Type:** TECH_DEBT
- **Component:** Capabilities
- **Status:** OPEN
- **Related Tasks:** T-104 (real adapters)
- **Description:** No probe-based verification; user override is reported, never verified (ADR-008).

### K-17: Browser WebSocket Cannot Send Authorization Header
- **Severity:** MEDIUM
- **Type:** SECURITY
- **Component:** WS
- **Status:** OPEN
- **Related Tasks:** T-117
- **Description:** Browser WS cannot attach bearer token; needs subprotocol/cookie/pairing.
- **Fix Plan:** Short-lived ticket via subprotocol (implemented in security.py), pairing flow deferred

### K-18: Run State In-Memory, No Retention
- **Severity:** MEDIUM
- **Type:** LIMITATION
- **Component:** Runs
- **Status:** OPEN
- **Related Tasks:** T-102 (P-8)
- **Description:** Restart loses queued/running/finished runs; retention grows unbounded.
- **Fix Plan:** SQLite persistence with retention policy (T-102 P-8)

### K-19: SSE No Resume from Last-Event-ID
- **Severity:** MEDIUM
- **Type:** LIMITATION
- **Component:** Runs
- **Status:** OPEN
- **Related Tasks:** T-102 (P-8)
- **Description:** Client reconnecting with `Last-Event-ID` replays nothing; must re-read run.
- **Fix Plan:** Add replay IDs when T-102 lands (P-8)

### K-20: Session Ownership Model Incomplete
- **Severity:** MEDIUM
- **Type:** SECURITY
- **Component:** Auth
- **Status:** OPEN
- **Related Tasks:** T-102 (P-9)
- **Description:** `session_id` accepted only with ownership check; before that it stays rejected.
- **Fix Plan:** Ownership model in T-102 P-9

### K-21: Hypothesis Tests Only Run on CI
- **Severity:** LOW
- **Type:** TECH_DEBT
- **Component:** Tests
- **Status:** OPEN
- **Related Tasks:** T-115 (CI must run them)
- **Description:** Property tests use Hypothesis which is only installed in CI; Windows-only local runs skip them.
- **Fix Plan:** CI runs them; document in PHASE1_ACCEPTANCE.md C-4

### K-22/K-23: `allow_guess` Wiring in api.py
- **Severity:** LOW/MEDIUM
- **Type:** TECH_DEBT
- **Component:** API/Routing
- **Status:** OPEN
- **Related Tasks:** T-116, K-23
- **Description:** `ModelRouter.resolve()` has `allow_guess` parameter but `api.py` doesn't pass it from request.
- **Fix Plan:** Lead Engineer to wire `allow_guess=True` in `api.py` for v1 runs endpoint (logged as K-23)

---

## Fixed Issues

### ROUTING-001: Capability Filter Missing on Ambiguous Models (ADR-014)
- **Severity:** WAS HIGH
- **Type:** BUG
- **Component:** Routing
- **Status:** FIXED (2026-12-13)
- **Description:** `ModelRouter` had no capability filter. Two providers advertising `shared`, request requiring `streaming` → failure even when exactly one provider supported it.
- **Fix:** `resolve(model, required, allow_guess=True)` filters ambiguous bare models by capability; 4 tests added
- **Verification:** 4 new tests in `test_routing.py` pass; 183 total tests pass

### K-16: ConfigError Leaked ValidationError (T-118)
- **Severity:** WAS HIGH
- **Type:** SECURITY
- **Component:** Config
- **Status:** FIXED (2026-12-12)
- **Description:** `ConfigError` chained `ValidationError` which could expose submitted URL with credentials.
- **Fix:** `include_input=False`, `include_url=False`, raised `from None`

### ARCH-R01: Ambiguous Bare Model Routing (T-112)
- **Severity:** WAS HIGH
- **Type:** BUG
- **Component:** Routing
- **Status:** FIXED (2026-12-12)
- **Description:** Bare model advertised by multiple providers silently picked first (config-order tie-break).
- **Fix:** Now raises `RouterError` with provider names

### ARCH-R02: Raw Upstream Error Bodies Reached API/Events (T-113)
- **Severity:** WAS HIGH
- **Type:** SECURITY
- **Component:** Providers
- **Status:** FIXED (2026-12-12)
- **Description:** Raw upstream error bodies could leak into API responses and event stream.
- **Fix:** `ProviderError` carries only `code`, `retryable`, `upstream_status`

### ARCH-R05: CI/Cross-Platform Blocker (T-115)
- **Severity:** WAS HIGH
- **Type:** BLOCKER
- **Component:** CI/CD
- **Status:** PARTIAL (workflow written, needs GitHub run)
- **Description:** No CI workflow; Windows-only evidence.
- **Fix:** Workflow written (`.github/workflows/ci.yml`); needs GitHub push

---

## Issue Metrics (Current)

| Metric | Count |
|--------|-------|
| Total Open | 23 |
| Critical | 0 |
| High | 6 (K-01, K-02, K-03, K-04, K-05, K-13) |
| Medium | 11 |
| Low | 6 |
| Fixed This Session | 2 (ROUTING-001, plus T-118 earlier) |

---

## Task Tracking (Current Phase 1)

| Task | Status | Owner | Blocked On |
|------|--------|-------|------------|
| T-102 Persistence | OPEN | Lead Engineer | Nothing (contracts written) |
| T-101 Streaming | OPEN | Lead Engineer | T-102 |
| T-104 Native Adapters | OPEN | Lead Engineer | T-101, native feature proven missing |
| T-115 CI Matrix | OPEN | QA | **GitHub credentials (SEC_E_NO_CREDENTIALS)** |
| T-117 Remote Exposure | BLOCKED | Lead Engineer | Product decision (is remote access a feature?) |

---

*Updated 2026-12-13 — Reflects ADR-013 through ADR-016, 183 tests passing, PHASE1_ACCEPTANCE.md contracts, ROUTING-001 fixed.*