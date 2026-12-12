# Development Verification Guide

## Current bootstrap state

The virtual environment at `.venv` currently does not contain `pytest` or `fastapi`. Python syntax compilation passed, but the test suite and app import were blocked. See root `TEST_REPORT.md`. No dependencies were installed as part of architecture bootstrap.

## Expected checks after approved dependency setup

Use the project’s approved environment/install process, then run from the project root:

```text
python -m compileall -q backend/jarvis
python -m pytest
```

Add focused unit/contract tests under `backend/tests/`. Provider tests must use fake HTTP transports; never require a live key or endpoint. API tests should use an in-process client and verify safe errors, auth/origin behavior and cancellation. Cross-platform integration tests must be clearly marked and run on the corresponding OS.

## Reporting standard

For every check, record the exact command, platform/runtime version, pass/fail/blocked result and useful failure summary in `TEST_REPORT.md`. Distinguish unit, integration, compatibility, security and manual checks. Never state a test passed if it was not run. Update `KNOWN_ISSUES.md` for any reproducible failure or unverified security gate.
