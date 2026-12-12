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
| ARCH-001 | CRITICAL | LIMITATION | Project | OPEN | Empty project - no architecture exists |
| ARCH-002 | HIGH | LIMITATION | Specs | OPEN | No specification document found |
| ARCH-003 | HIGH | TECH_DEBT | Git | OPEN | No git repository initialized (now fixed) |
| ARCH-004 | MEDIUM | DOCS | Documentation | OPEN | Shared documentation structure incomplete |

---

## Open Issues

### ARCH-001: Empty Project - No Architecture Exists
- **ID:** ARCH-001
- **Severity:** CRITICAL
- **Type:** LIMITATION
- **Component:** Project
- **Status:** OPEN
- **Reported By:** QA Team
- **Assigned To:** Architect (DeepAI Code)
- **Created:** 2026-12-12
- **Updated:** 2026-12-12
- **Related Tasks:** TASK-002
- **Description:** The JARVIS project directory was completely empty. No architecture, code, or specification exists.
- **Reproduction Steps:** 
  1. Navigate to `C:\Users\sbdhk\Downloads\JARVIS`
  2. Observe empty directory
- **Expected Behavior:** Project should have architecture specification and initial structure
- **Actual Behavior:** Empty folder
- **Evidence:** `git status` shows no files; directory listing shows only `.git` after init
- **Root Cause:** Project not yet started
- **Workaround:** QA team initialized git and created baseline documentation structure
- **Fix Plan:** Architect to provide architecture specification (TASK-002)
- **Verification:** ARCHITECTURE.md updated with approved specification

### ARCH-002: No Specification Document Found
- **ID:** ARCH-002
- **Severity:** HIGH
- **Type:** LIMITATION
- **Component:** Specs
- **Status:** OPEN
- **Reported By:** QA Team
- **Assigned To:** Architect (DeepAI Code)
- **Created:** 2026-12-12
- **Updated:** 2026-12-12
- **Related Tasks:** TASK-002
- **Description:** No requirements/specification document defining what JARVIS should do, its features, or acceptance criteria.
- **Reproduction Steps:** Search for SPEC.md, REQUIREMENTS.md, or similar
- **Expected Behavior:** Clear specification document exists
- **Actual Behavior:** No specification found
- **Evidence:** File system search
- **Root Cause:** Project not yet started
- **Fix Plan:** Architect to create or reference specification
- **Verification:** Specification document committed to repo

### ARCH-004: Shared Documentation Structure Incomplete
- **ID:** ARCH-004
- **Severity:** MEDIUM
- **Type:** DOCS
- **Component:** Documentation
- **Status:** OPEN
- **Reported By:** QA Team
- **Assigned To:** QA Team
- **Created:** 2026-12-12
- **Updated:** 2026-12-12
- **Related Tasks:** TASK-001
- **Description:** Not all required shared documentation files have been created yet.
- **Missing Files:**
  - TEST_REPORT.md (in docs/qa/)
  - KNOWN_ISSUES.md (in docs/qa/) - this file being created now
- **Reproduction Steps:** Check `docs/qa/` directory
- **Expected Behavior:** All protocol-required docs exist
- **Actual Behavior:** Two files missing
- **Fix Plan:** Create remaining files as part of TASK-001 completion
- **Verification:** All files listed in protocol exist

---

## In Progress Issues

*None yet*

---

## Fixed Issues

### ARCH-003: No Git Repository Initialized
- **ID:** ARCH-003
- **Severity:** HIGH
- **Type:** TECH_DEBT
- **Component:** Git
- **Status:** FIXED
- **Reported By:** QA Team
- **Assigned To:** QA Team
- **Created:** 2026-12-12
- **Updated:** 2026-12-12
- **Fixed:** 2026-12-12
- **Description:** Project directory was not a git repository
- **Fix:** Ran `git init` in project root
- **Verification:** `.git` directory exists, `git status` works

---

## Won't Fix Issues

*None yet*

---

## Issue Metrics

| Metric | Count |
|--------|-------|
| Total Open | 3 |
| Critical | 1 |
| High | 1 |
| Medium | 1 |
| Low | 0 |
| Fixed This Session | 1 |

---

*Update this file whenever issues are discovered, fixed, or change status. Reference issue IDs in commits and task updates.*