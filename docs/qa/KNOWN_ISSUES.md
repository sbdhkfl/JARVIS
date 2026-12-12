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
| ARCH-001 | INFO | LIMITATION | Specs | OPEN | No architect specification checked in |
| ARCH-002 | LOW | LIMITATION | Provider | OPEN | Only OpenAI-compatible adapter |
| ARCH-003 | LOW | LIMITATION | Persistence | OPEN | No persistence layer |
| ARCH-004 | LOW | SECURITY | Auth | OPEN | No API authentication |
| ARCH-005 | LOW | LIMITATION | Streaming | OPEN | No token streaming |
| B-001 | HIGH | BLOCKER | Specs | OPEN | No architect specs in workspace |
| B-002 | HIGH | BLOCKER | Tauri | OPEN | Rust toolchain not installed |
| SEC-002 | LOW | SECURITY | Deps | OPEN | Dependency vulnerability scan not run |
| SEC-003 | LOW | SECURITY | CI | OPEN | No secret scanning in CI |

---

## Open Issues

### ARCH-001: No Architect Specification Checked In
- **ID:** ARCH-001
- **Severity:** INFO
- **Type:** LIMITATION
- **Component:** Specs
- **Status:** OPEN
- **Reported By:** QA Team
- **Assigned To:** Architect (DeepAI Code)
- **Created:** 2026-12-12
- **Updated:** 2026-12-12
- **Related Tasks:** B-001
- **Description:** Phase 0 was implemented from the project brief stack and priorities. No formal architect-authored specification exists in the repository.
- **Reproduction Steps:** Check for ARCHITECTURE.md authored by Architect
- **Expected Behavior:** Architect specification document exists
- **Actual Behavior:** ARCHITECTURE.md describes "what exists today" with note that architect spec wins if different
- **Evidence:** ARCHITECTURE.md line 5-12
- **Root Cause:** Project started from empty folder, Engineer implemented from brief
- **Workaround:** Current ARCHITECTURE.md documents implemented architecture
- **Fix Plan:** Architect to review and approve or provide specification
- **Verification:** Architect signs off or provides new specification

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
- **Created:** 2026-12-12
- **Updated:** 2026-12-12
- **Related Tasks:** T-102
- **Description:** Conversations, messages, and facts are not persisted. Restart loses all history.
- **Expected Behavior:** Data survives restart
- **Actual Behavior:** In-memory only
- **Evidence:** No database files, no memory module
- **Fix Plan:** Implement SQLite persistence with migrations (T-102)
- **Verification:** Conversations survive server restart

### ARCH-004: No API Authentication
- **ID:** ARCH-004
- **Severity:** LOW
- **Type:** SECURITY
- **Component:** Auth
- **Status:** OPEN
- **Reported By:** QA Team
- **Assigned To:** Engineer (OpenCode)
- **Created:** 2026-12-12
- **Updated:** 2026-12-12
- **Related Tasks:** T-103, SEC-001
- **Description:** All endpoints except `/health` are publicly accessible. No authentication or rate limiting.
- **Expected Behavior:** Authenticated API with rate limiting
- **Actual Behavior:** Open access
- **Evidence:** `api.py` has no auth middleware
- **Fix Plan:** Bearer token auth from env + rate limiting (T-103)
- **Verification:** 401 on unauthenticated requests, 429 on rate limit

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

### B-001: No Architect Specifications in Workspace
- **ID:** B-001
- **Severity:** HIGH
- **Type:** BLOCKER
- **Component:** Specs
- **Status:** OPEN
- **Reported By:** Engineer (OpenCode)
- **Assigned To:** Architect (DeepAI Code)
- **Created:** 2026-12-12
- **Updated:** 2026-12-12
- **Description:** Phase 1 was implemented from the stack and priorities stated in the project brief. No `TASKS.md`, QA reports, or architect specs existed in the workspace (empty folder, no git history).
- **Evidence:** TASKS.md blocker section
- **Fix Plan:** Architect to provide specifications or approve current direction
- **Verification:** Architect specifications committed to repo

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
- **Fix Plan:** Run `pip-audit` and add to CI pipeline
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
- **Fix Plan:** Add secret scanning to GitHub Actions workflow
- **Verification:** Secret scan runs on every PR

---

## In Progress Issues

*None currently in progress*

---

## Fixed Issues

### FIXED: Empty Project - No Architecture Existed
- **ID:** ARCH-001 (original)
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
- **Verification:** 47 tests pass, working API, documented architecture

### FIXED: No Specification Document Found
- **ID:** ARCH-002 (original)
- **Severity:** WAS HIGH
- **Type:** LIMITATION
- **Component:** Specs
- **Status:** FIXED (Partial)
- **Reported By:** QA Team
- **Assigned To:** Engineer (OpenCode)
- **Created:** 2026-12-12
- **Fixed:** 2026-12-12
- **Description:** No requirements/specification document defining JARVIS features.
- **Fix:** Project brief used as specification; ARCHITECTURE.md documents implemented design
- **Verification:** ARCHITECTURE.md, DEVELOPMENT_PLAN.md, TASKS.md exist

### FIXED: No Git Repository Initialized
- **ID:** ARCH-003 (original)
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
- **ID:** ARCH-004 (original)
- **Severity:** WAS MEDIUM
- **Type:** DOCS
- **Component:** Documentation
- **Status:** FIXED
- **Reported By:** QA Team
- **Assigned To:** QA Team
- **Created:** 2026-12-12
- **Fixed:** 2026-12-12
- **Description:** Not all required shared documentation files existed
- **Fix:** Created all protocol-required docs (ARCHITECTURE, DEVELOPMENT_PLAN, TASKS, IMPLEMENTATION_LOG, COLLABORATION_LOG, DECISIONS, TEST_REPORT, SECURITY_REVIEW, KNOWN_ISSUES)
- **Verification:** All files listed in protocol exist

---

## Won't Fix Issues

*None yet*

---

## Issue Metrics

| Metric | Count |
|--------|-------|
| Total Open | 9 |
| Critical | 0 |
| High | 2 (blockers) |
| Medium | 0 |
| Low | 7 |
| Info | 0 |
| Fixed This Session | 4 |

---

*Update this file whenever issues are discovered, fixed, or change status. Reference issue IDs in commits and task updates.*