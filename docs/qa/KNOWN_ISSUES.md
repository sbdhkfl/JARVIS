# JARVIS Known Issues

**Purpose:** Centralized tracking of all known issues, bugs, limitations, and technical debt.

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

## Issue Index

| ID | Severity | Type | Component | Status | Title |
|----|----------|------|-----------|--------|-------|
| ARCH-001 | INFO | LIMITATION | Specs | FIXED | Architect specification reviewed and incorporated |
| ARCH-002 | LOW | LIMITATION | Provider | OPEN | Only OpenAI-compatible adapter |
| ARCH-003 | LOW | LIMITATION | Persistence | OPEN | No persistence layer |
| ARCH-004 | LOW | SECURITY | Auth | IN_PROGRESS | Token auth done; rate limiting pending |
| ARCH-005 | LOW | LIMITATION | Streaming | OPEN | No token streaming |
| ARCH-006 | LOW | TECH_DEBT | CI/CD | OPEN | No CI pipeline |
| B-001 | HIGH | BLOCKER | Specs | FIXED | Architect specs now reconciled |
| B-002 | HIGH | BLOCKER | Tauri | OPEN | Rust toolchain not installed |
| SEC-002 | LOW | SECURITY | Deps | OPEN | Dependency vulnerability scan not run |
| SEC-003 | LOW | SECURITY | CI | OPEN | No secret scanning in CI |

---

## Open Issues

### ARCH-002: Only OpenAI-Compatible Adapter Implemented
- **ID:** ARCH-002
- **Severity:** LOW
- **Type:** LIMITATION
- **Component:** Provider
- **Status:** OPEN
- **Reported By:** QA Team
- **Assigned To:** Engineer (OpenCode)
- **Created:** 2026-12-12
- **Updated:** 2026-12-12
- **Related Tasks:** T-104
- **Description:** Only one provider adapter (OpenAI-compatible) exists. Anthropic, Gemini, and other native formats not supported.
- **Expected Behavior:** Multiple provider adapters available
- **Actual Behavior:** Single adapter covers OpenAI, Ollama, LM Studio, vLLM, OpenRouter
- **Evidence:** `backend/jarvis/providers/` contains only `base.py` and `openai_compat.py`
- **Fix Plan:** Implement Anthropic + Gemini native adapters (T-104)
- **Verification:** New adapters pass mock-transport tests

### ARCH-003: No Persistence Layer
- **ID:** ARCH-003
- **Severity:** LOW
- **Type:** LIMITATION
- **Component:** Persistence
- **Status:** OPEN
- **Reported By:** QA Team
- **Assigned To:** Engineer (OpenCode)
- **Created:** 206-12-12
- **Updated:** 2026-12-12
- **Related Tasks:** T-102
- **Description:** Conversations, messages, and facts are not persisted. Restart loses all history.
- **Expected Behavior:** Data survives restart
- **Actual Behavior:** In-memory only
- **Evidence:** No database files, no memory module
- **Fix Plan:** Implement SQLite persistence with migrations (T-102)
- **Verification:** Conversations survive server restart

### ARCH-004: No Rate Limiting (Token Auth Implemented)
- **ID:** ARCH-004
- **Severity:** LOW
- **Type:** SECURITY
- **Component:** Auth
- **Status:** IN_PROGRESS
- **Reported By:** QA Team
- **Assigned To:** Engineer (OpenCode)
- **Created:** 2026-12-12
- **Updated:** 2026-12-12
- **Related Tasks:** T-103, SEC-001
- **Description:** Bearer token authentication implemented via `JARVIS_CLIENT_TOKEN`. Per-client rate limiting not yet implemented.
- **Expected Behavior:** Authenticated API with rate limiting
- **Actual Behavior:** Token auth works; no rate limits
- **Evidence:** `api.py` has `require_client` dependency; `test_auth.py` 9 tests pass; no rate limiting middleware
- **Fix Plan:** Token bucket rate limiting per client_token (T-103)
- **Verification:** 429 on rate limit, rate limit headers, retryable flag

### ARCH-005: No Token Streaming
- **ID:** ARCH-005
- **Severity:** LOW
- **Type:** LIMITATION
- **Component:** Streaming
- **Status:** OPEN
- **Reported By:** QA Team
- **Assigned To:** Engineer (OpenCode)
- **Created:** 2026-12-12
- **Updated:** 2026-12-12
- **Related Tasks:** T-101
- **Description:** Chat responses are returned as complete messages only. No SSE or WebSocket token streaming.
- **Expected Behavior:** Real-time token streaming
- **Actual Behavior:** Blocking response
- **Evidence:** `providers/base.py` has no `stream()` method, `api.py` returns full `ChatOut`
- **Fix Plan:** Add `stream()` to Provider protocol, implement SSE/WS streaming (T-101)
- **Verification:** Tokens stream over WebSocket, events emitted per chunk

### ARCH-006: No CI/CD Pipeline
- **ID:** ARCH-006
- **Severity:** LOW
- **Type:** TECH_DEBT
- **Component:** CI/CD
- **Status:** OPEN
- **Reported By:** QA Team
- **Assigned To:** QA Team / Engineer
- **Created:** 2026-12-12
- **Updated:** 2026-12-12
- **Related Tasks:** T-115
- **Description:** No continuous integration pipeline configured. Tests run locally only.
- **Expected Behavior:** Automated test/lint/type-check/security on every PR
- **Actual Behavior:** Manual `pytest`, `ruff`, `mypy` runs
- **Evidence:** No `.github/workflows/` directory
- **Fix Plan:** GitHub Actions matrix: Python 3.11–3.13 × Linux/macOS/Windows (T-115)
- **Verification:** Workflow runs on PR, publishes results

### B-002: Rust Toolchain Not Installed
- **ID:** B-002
- **Severity:** HIGH
- **Type:** BLOCKER
- **Component:** Tauri
- **Status:** OPEN
- **Reported By:** Engineer (OpenCode)
- **Assigned To:** Architect (DeepAI Code)
- **Created:** 2026-12-12
- **Updated:** 2026-12-12
- **Description:** Rust toolchain (`cargo`) is not installed, so the Tauri shell cannot be built or verified on this machine.
- **Evidence:** TASKS.md blocker section
- **Fix Plan:** Install Rust toolchain or defer Phase 4
- **Verification:** `cargo --version` works, Tauri build succeeds

### SEC-002: Dependency Vulnerability Scan Not Run
- **ID:** SEC-002
- **Severity:** LOW
- **Type:** SECURITY
- **Component:** Dependencies
- **Status:** OPEN
- **Reported By:** QA Team
- **Assigned To:** QA Team
- **Created:** 2026-12-12
- **Updated:** 2026-12-12
- **Description:** `pip-audit` or equivalent not executed on current dependencies.
- **Fix Plan:** Run `pip-audit` and add to CI pipeline (T-115)
- **Verification:** Clean scan report in CI

### SEC-003: No Secret Scanning in CI
- **ID:** SEC-003
- **Severity:** LOW
- **Type:** SECURITY
- **Component:** CI/CD
- **Status:** OPEN
- **Reported By:** QA Team
- **Assigned To:** Engineer (OpenCode)
- **Created:** 2026-12-12
- **Updated:** 2026-12-12
- **Description:** No automated secret detection (GitLeaks, TruffleHog) in CI pipeline.
- **Fix Plan:** Add secret scanning to GitHub Actions workflow (T-115)
- **Verification:** Secret scan runs on every PR

---

## In Progress Issues

### ARCH-004: No Rate Limiting (Token Auth Implemented)
- **Status:** IN_PROGRESS — Token auth done, rate limiting pending (T-103)

---

## Fixed Issues

### ARCH-001: Architect Specification Reviewed and Incorporated
- **ID:** ARCH-001
- **Severity:** WAS INFO
- **Type:** LIMITATION
- **Component:** Specs
- **Status:** FIXED
- **Reported By:** QA Team
- **Assigned To:** Architect (DeepAI Code) / Engineer (OpenCode)
- **Created:** 2026-12-12
- **Fixed:** 2026-12-12
- **Description:** Phase 0 was implemented from the project brief. No formal architect-authored specification existed initially.
- **Fix:** Architect provided specification set (`docs/architecture/`, `docs/api/v1.md`) and Phase 0 conformance review (`docs/architecture/implementation-review.md`). Engineer incorporated findings: T-112 (ambiguity fix), T-113 (error redaction), T-114 (URL hygiene), T-009 (API v1 foundation).
- **Verification:** 94 tests pass; `ruff check backend` clean; `mypy backend/jarvis` clean on 12 files

### B-001: Architect Specifications Now Reconciled
- **ID:** B-001
- **Severity:** WAS HIGH
- **Type:** BLOCKER
- **Component:** Specs
- **Status:** FIXED
- **Reported By:** Engineer (OpenCode)
- **Assigned To:** Architect (DeepAI Code)
- **Created:** 2026-12-12
- **Fixed:** 2026-12-12
- **Description:** Initial workspace lacked architecture specifications, tracker and QA reports.
- **Fix:** Architect specifications landed; historical QA snapshot remains valid; current root docs linked/reconciled.
- **Verification:** TASKS.md blocker updated to "resolved"

### FIXED: Empty Project - No Architecture Existed
- **ID:** (Original ARCH-001)
- **Severity:** WAS CRITICAL
- **Type:** LIMITATION
- **Component:** Project
- **Status:** FIXED
- **Reported By:** QA Team
- **Assigned To:** Engineer (OpenCode)
- **Created:** 2026-12-12
- **Fixed:** 2026-12-12
- **Description:** The JARVIS project directory was completely empty. No architecture, code, or specification existed.
- **Fix:** Engineer implemented Phase 0 core backend from project brief
- **Verification:** 94 tests pass, working API, documented architecture

### FIXED: No Specification Document Found
- **ID:** (Original ARCH-002)
- **Severity:** WAS HIGH
- **Type:** LIMITATION
- **Component:** Specs
- **Status:** FIXED
- **Reported By:** QA Team
- **Assigned To:** Architect/Engineer
- **Created:** 2026-12-12
- **Fixed:** 2026-12-12
- **Description:** No requirements/specification document defining JARVIS features.
- **Fix:** Architect provided specification set; ARCHITECTURE.md documents implemented design
- **Verification:** `docs/architecture/`, `docs/api/v1.md`, `ARCHITECTURE.md`, `DEVELOPMENT_PLAN.md`, `TASKS.md` exist

### FIXED: No Git Repository Initialized
- **ID:** (Original ARCH-003)
- **Severity:** WAS HIGH
- **Type:** TECH_DEBT
- **Component:** Git
- **Status:** FIXED
- **Reported By:** QA Team
- **Assigned To:** QA Team
- **Created:** 2026-12-12
- **Fixed:** 2026-12-12
- **Description:** Project directory was not a git repository
- **Fix:** Ran `git init` in project root
- **Verification:** `.git` directory exists, commits working

### FIXED: Shared Documentation Structure Incomplete
- **ID:** (Original ARCH-004)
- **Severity:** WAS MEDIUM
- **Type:** DOCS
- **Component:** Documentation
- **Status:** FIXED
- **Reported By:** QA Team
- **Assigned To:** QA Team
- **Created:** 2026-12-12
- **Fixed:** 2026-12-12
- **Description:** Not all required shared documentation files existed
- **Fix:** Created all protocol-required docs
- **Verification:** All files listed in protocol exist

### FIXED: Upstream Error Bodies Reached API/Events (T-113)
- **ID:** (Related to SEC-001 original)
- **Severity:** WAS MEDIUM
- **Type:** SECURITY
- **Component:** Providers
- **Status:** FIXED
- **Reported By:** Architect (DeepAI Code) via conformance review
- **Assigned To:** Engineer (OpenCode)
- **Created:** 2026-12-12
- **Fixed:** 2026-12-12
- **Description:** Raw upstream error bodies could leak into API responses and event stream.
- **Fix:** `ProviderError` now carries only `code`, `retryable`, `upstream_status`; upstream bodies never embedded
- **Verification:** `test_openai_compat.py` and `test_api_v1.py` tests confirm sanitization

### FIXED: Ambiguous Bare Model Routing (T-112)
- **ID:** (ARCH-R01 from review)
- **Severity:** WAS MEDIUM
- **Type:** BUG
- **Component:** Routing
- **Status:** FIXED
- **Reported By:** Architect (DeepAI Code) via conformance review
- **Assigned To:** Engineer (OpenCode)
- **Created:** 2026-12-12
- **Fixed:** 2026-12-12
- **Description:** Bare model advertised by multiple providers silently picked first (config-order tie-break).
- **Fix:** Now raises `RouterError` with provider names, instructs to use `provider/model`
- **Verification:** `test_routing.py` covers ambiguity case

### FIXED: URL Credential Smuggling (T-114)
- **ID:** (URL hygiene)
- **Severity:** WAS MEDIUM
- **Type:** SECURITY
- **Component:** Config/Providers
- **Status:** FIXED
- **Reported By:** Architect (DeepAI Code) via conformance review
- **Assigned To:** Engineer (OpenCode)
- **Created:** 2026-12-12
- **Fixed:** 2026-12-12
- **Description:** `https://user:token@host/v1` could embed credentials in config, errors, or descriptors.
- **Fix:** `validate_base_url()` rejects credentials, query, fragment, missing host, bad ports at config + adapter boundaries; `safe_endpoint_host()` returns hostname+port only
- **Verification:** `test_urls.py`, `test_config.py`, `test_openai_compat.py` tests pass

---

## Won't Fix Issues

*None yet*

---

## Issue Metrics

| Metric | Count |
|--------|-------|
| Total Open | 8 |
| Critical | 0 |
| High | 1 (B-002: Rust toolchain) |
| Medium | 0 |
| Low | 7 |
| Info | 0 |
| In Progress | 1 (ARCH-004: rate limiting) |
| Fixed This Session | 10+ |

---

*Update this file whenever issues are discovered, fixed, or change status. Reference issue IDs in commits and task updates.*