# JARVIS Known Issues

**Purpose:** Centralized tracking of all known issues, bugs, limitations, and technical debt.

**Note:** This is the QA team's historical snapshot dated 2026-12-12. The root `KNOWN_ISSUES.md` in the repository is the authoritative current tracker.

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

## Issue Index (Historical Snapshot)

| ID | Severity | Type | Component | Status (at snapshot) | Title |
|----|----------|------|-----------|---------------------|-------|
| ARCH-001 | INFO | LIMITATION | Specs | FIXED | Architect specification reviewed and incorporated |
| ARCH-002 | LOW | LIMITATION | Provider | OPEN | Only OpenAI-compatible adapter |
| ARCH-003 | LOW | LIMITATION | Persistence | OPEN | No persistence layer |
| ARCH-004 | LOW | SECURITY | Auth | IN_PROGRESS | Token auth done; rate limiting pending (T-117) |
| ARCH-005 | LOW | LIMITATION | Streaming | OPEN | No token streaming (T-101) |
| ARCH-006 | LOW | TECH_DEBT | CI/CD | IN_PROGRESS | CI pipeline written; needs GitHub Actions run (T-115) |
| B-001 | HIGH | BLOCKER | Specs | FIXED | Architect specs now reconciled |
| B-002 | HIGH | BLOCKER | Tauri | OPEN | Rust toolchain not installed |
| SEC-002 | LOW | SECURITY | Deps | OPEN | Dependency vulnerability scan not run (CI) |
| SEC-003 | LOW | SECURITY | CI | OPEN | No secret scanning in CI (GitLeaks) |

---

## Open Issues (at snapshot time)

### ARCH-002: Only OpenAI-Compatible Adapter Implemented
- **Status:** OPEN → Tracked as T-104
- **Fix Plan:** Implement Anthropic + Gemini native adapters

### ARCH-003: No Persistence Layer
- **Status:** OPEN → Tracked as T-102
- **Fix Plan:** SQLite persistence with migrations

### ARCH-004: Rate Limiting Pending
- **Status:** IN_PROGRESS → Token auth done (T-103); rate limiting in T-117
- **Fix Plan:** Token bucket per client_token

### ARCH-005: No Token Streaming
- **Status:** OPEN → Tracked as T-101
- **Fix Plan:** Add `stream()` to Provider protocol, implement SSE/WS

### ARCH-006: CI/CD Pipeline Not Run on GitHub
- **Status:** IN_PROGRESS → Workflow written; needs push to GitHub Actions
- **Fix Plan:** Push repaired workflow, monitor 9-matrix run

### B-002: Rust Toolchain Not Installed
- **Status:** OPEN → Blocks T-107 (Tauri)
- **Resolution:** Install `rustup` or defer Tauri explicitly

### SEC-002: Dependency Vulnerability Scan
- **Status:** OPEN → Add `pip-audit` to CI (T-115)

### SEC-003: Secret Scanning in CI
- **Status:** OPEN → Add GitLeaks to CI (T-115)

---

## Fixed Issues (at snapshot time)

### ARCH-001: Architect Specification Reviewed
- **Fixed:** 2026-12-12 — Architect provided specs; Engineer incorporated findings

### B-001: Architect Specifications Reconciled
- **Fixed:** 2026-12-12 — TASKS.md blocker updated to resolved

### Original Critical Issues (from empty project):
- Empty project → Fixed by Engineer Phase 0 implementation
- No spec document → Fixed by Architect specification set
- No git repository → Fixed by QA `git init`
- Incomplete documentation → Fixed by QA + Engineer

### Security Fixes Incorporated:
- **T-112:** Ambiguous bare model routing rejected
- **T-113:** Upstream error bodies redacted
- **T-114:** URL credential smuggling prevented
- **T-118:** ConfigError secret redaction (ValidationError chain severed)

---

## Post-Snapshot Fixes (Implemented After This Report)

| Issue | Task | Fix Summary |
|-------|------|-------------|
| ConfigError leaked ValidationError with sentinel | T-118 | Safe raise outside `except`, `from None`, `include_input=False` |
| Legacy `/chat` could leak upstream body | T-113 follow-up | `provider_failure_message()` uses structured fields only |
| CI workflow defects (4 critical) | T-115 | Install from root, pytest from root, junitxml, gitleaks blocking |

---

## Current Authoritative Tracker

**For the current, living issue tracker, see the root `KNOWN_ISSUES.md` in the repository.**

This QA snapshot is preserved for historical reference and audit trail.

---

*QA Historical Snapshot — 2026-12-12*