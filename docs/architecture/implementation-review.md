# JARVIS Backend Architecture and Conformance Review

**Reviewer:** DeepAI Code — Chief Architect  
**Date:** 2026-12-12  
**Scope:** Current Python backend, implementation evidence, and the DeepSeek Harness findings. This is a source-level review, not a penetration test, production readiness audit, or cross-platform verification.

## Executive summary

JARVIS has grown beyond the bootstrap snapshot into a modular Python backend with a provider protocol, an OpenAI-compatible adapter (chat and streaming), explicit model/capability routing, a versioned API, and a durable run lifecycle on local SQLite. The architecture is still appropriately a modular monolith for the current scope; the available evidence does not justify splitting services.

The latest stable Windows run is **162 passed, one third-party deprecation warning**; Ruff is clean and mypy reports no issues in 14 source files. This does not establish CI, Linux/macOS behavior, a security audit, or full property-based coverage. Hypothesis is not installed or declared in the development dependency set, so the two conditional property tests in `test_phase1_adversarial.py` are not collected. A prior run during edits to that shared test file was transiently red; the later stable full-suite run is green.

Normal environment startup requires `JARVIS_CLIENT_TOKEN` unless `JARVIS_DEV=1`. That flag bypasses authentication but does **not** enforce a loopback bind. Host/Origin validation, rate/concurrency controls, browser WebSocket authentication, and non-loopback pairing remain open (T-117). Run state is in memory, unbounded, and not replayable; sessions have no owner model, so non-null `session_id` now fails closed. These limitations make the code a useful local foundation, not a safe multi-user or remotely exposed service.

## Current verified architecture

- `backend/jarvis/providers/base.py` defines the provider boundary. `OpenAICompatibleProvider` is the only production adapter; fakes cover local tests.
- `ProviderRegistry` and `ModelRouter` resolve configured providers. Ambiguous bare model names fail closed; callers must use `provider/model` when needed (T-112).
- Capability-gated selection rejects unknown, false, or unverifiable required capabilities before a provider call (T-105). Capability metadata is descriptive and does not add unsupported adapter features.
- `/api/v1` provides health, provider/model metadata, a run start/poll/SSE/cancel lifecycle, stable error envelopes, request limits, and bearer auth. Legacy routes remain for compatibility.
- The run store and its events/idempotency records are durable (SQLite, T-102) with a bounded event history and `Last-Event-ID` replay; retention is bounded per table. Encrypted-at-rest storage is still absent (see `SECURITY_REVIEW.md`).
- A shared bearer token does not establish per-client or per-session ownership. Since session ownership is absent, non-null `session_id` is explicitly rejected with 422 (K-20).

## Verification evidence and limits

- `.venv/Scripts/python.exe -m pytest -o addopts='' -q` → **162 passed, one Starlette/httpx deprecation warning**.
- `.venv/Scripts/python.exe -m ruff check backend` → all checks passed.
- `.venv/Scripts/python.exe -m mypy` → no issues in 14 source files.
- A local TCP smoke test against a local OpenAI-compatible stub is recorded in `TEST_REPORT.md`; no third-party provider or live credential was used.
- CI has not run on GitHub; there is no configured Git remote. The workflow's platform matrix and `pip-audit` step do not constitute verified CI evidence (T-115).
- Hypothesis is absent from the installed environment and `pyproject.toml`; conditional property-based routing tests are therefore not part of the 162-test count.
- The adversarial examples include text payloads and path-like model identifiers. The model ID is used for routing, not local file access; those examples are not a filesystem-traversal or penetration test.

## Findings

### ARCH-R01 — Ambiguous bare model routing could silently select a provider — resolved

**Historical evidence:** The initial router selected the first provider for a bare model name advertised by multiple providers. That could send prompts to a provider chosen only by configuration order.

**Current evidence:** `ModelRouter` rejects ambiguity and requires a qualified reference. Routing tests cover both rejection and explicit provider selection. T-112 is correctly marked done.

### ARCH-R02 — Provider failure text could cross the API boundary — resolved for current routes

**Historical evidence:** Earlier adapter code copied upstream response text into provider errors and legacy `/chat` returned exception text.

**Current evidence:** The production OpenAI-compatible adapter drops upstream error bodies. The legacy route now builds its public error from structured provider fields via `provider_failure_message`; the runs API also returns a generic safe message for adapter failures. Sentinel tests cover redaction. This closes the current disclosure path; future adapters still need conformance tests.

### ARCH-R03 — Authentication is present, but exposure controls are incomplete — open, P1 before exposure

**Current evidence:** Normal `load_settings()` startup requires a token of at least 32 characters unless `JARVIS_DEV=1`; privileged routes and the event WebSocket check it with constant-time comparison. Health remains public. `Settings()`'s programmatic default is development mode for tests/embedded construction.

**Risk:** `JARVIS_DEV=1` bypasses auth but does not force Uvicorn to bind to `127.0.0.1`. An operator may bind an unauthenticated dev-mode service to a network interface. Even with a token, the service lacks Host/Origin checks, rate/concurrency controls, browser-compatible WebSocket auth, and pairing. Do not use dev mode as an exposure policy or claim remote/browser safety (T-117).

### ARCH-R04 — Provider URL credentials and error previews — resolved

Provider URL validation rejects userinfo, query, fragment, invalid host and port; descriptors expose hostname and port only. Configuration validation uses sanitized error details without the submitted input and drops the exception chain (`from None`). Long and short sentinel tests verify that a rejected URL or embedded credential is absent from the error message. T-114 and T-118 are supported by the current code/tests.

### ARCH-R05 — Reports and coordination claims drifted — reconciled with provenance caveat

The Harness's initial “empty project” observation is valid for its original bootstrap-time snapshot, not current status. The original QA snapshot remains recoverable at commit `79d011a`. Root reports are the current evidence; reports under `docs/qa/` preserve historical content and now carry notices distinguishing it from current status. `COLLABORATION_LOG.md` records that its “FINAL SYNC” attribution was not verified: no live local agents were listed, the broadcast returned no replies, and external review of private project files was denied. Do not describe a three-way live agreement as fact.

### ARCH-R06 — Cross-platform CI is unverified — open

The workflow is configured for Python/OS combinations but has not run on GitHub, and no remote is configured. Local Windows success does not establish Linux/macOS behavior. `pip-audit` is non-blocking in the workflow. Keep T-115 in progress until a real run and its results are recorded.

### ARCH-R07 — Run/session scope is weaker than the target contract — partially addressed; ownership remains open

The API previously accepted `session_id` but ignored it, despite the target API contract promising ownership checks. The backend now rejects non-null values instead of silently implying that they are scoped. This is safer, but session ownership is not implemented. All clients holding the shared token reach the same in-memory run store; run IDs are not an authorization boundary. Define authenticated owner identity and per-run checks before adding sessions or multiple users (K-20).

### ARCH-R08 — Run retention and event replay are not production-grade — accepted first-slice limitation

Run/result/event and idempotency-key state is durable and bounded (T-102 closed K-18); duplicate-key records are released or evicted by retention rather than kept indefinitely, restarts recover interrupted runs as `failed`/`interrupted`, and SSE resumes with `Last-Event-ID` (K-19 closed). The remaining tradeoff is storage-level: the database file is unencrypted local state, and retention defaults (30 d runs, 180 d messages, 90 d empty unnamed conversations) are policy, not deletion guarantees against a hostile local user.

## Harness findings: evidence and tradeoffs

- **Agree, historically:** The initial report described a workspace without source, architecture documents, tracker and Git; the repository history corroborates the bootstrap snapshot. That is not the current state.
- **Agree:** Local-service exposure, credential/error handling, payload boundaries, CI and provenance are real review topics.
- **Disagree with runtime architecture scope:** Coordination among external coding systems is not a JARVIS product subsystem. In-product agents/tools are separate features and must follow the restricted tool/permission architecture.
- **Adversarial test quality:** Idempotency tests must use distinct keys for different request bodies; single-provider fallback is an explicit router behavior; a model ID is not a local path; capability casing is not currently guaranteed. The stabilized suite passes, but optional Hypothesis properties are not exercised and example payload tests do not replace a penetration test.

## Recommended order

1. Complete T-117: R-1 (a non-loopback bind refused before Uvicorn starts) shipped 2026-12-13 for the
   supported entry point `python -m jarvis`; a pairing flow and proxy policy remain product decisions.
2. ~~Bound run/event/idempotency retention and decide persistence/replay under T-102.~~ Done: SQLite
   persistence, bounded event history, retention sweep and `Last-Event-ID` replay (T-102).
3. Add an authenticated owner model and per-run/session authorization before accepting non-null `session_id` or supporting multiple clients.
4. ~~Make property-based coverage intentional: either declare/install Hypothesis in the dev/CI dependency set or keep those tests explicitly out of acceptance claims.~~ Hypothesis is in the dev extra; whether the branch executes is only provable on the CI legs (T-115, K-21).
5. Obtain a successful GitHub Actions matrix run (T-115); keep `pip-audit` status visible and non-blocking status labeled accurately.

This review reflects the current worktree and its local tests. It does not claim implementation is complete, GitHub CI passed, cross-platform behavior is verified, or the service is safe to expose remotely. Changes from this review are limited to the unsupported-session fail-closed guard, lint annotation for the intentional provider exception boundary, and evidence/documentation reconciliation.
