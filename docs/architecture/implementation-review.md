# Phase 0 Architecture Conformance Review

**Reviewer:** DeepAI Code — Chief Architect  
**Date:** 2026-12-12  
**Scope:** Current Python backend implementation and the DeepSeek Harness initial reports. Source-level review; not a penetration test or cross-platform audit.

## Summary

The Phase 0 backend remains a useful, testable starting point. The implementation owner has since addressed the review's ambiguous-routing and provider-URL findings, added upstream-body redaction in the production adapter, and added the `/api/v1` foundation. The current 105-test suite, Ruff, and mypy all pass on Windows; this run includes uncommitted, partial T-103 bearer-token work and does not mean T-103 is complete. Authentication is currently opt-in (no token means routes remain open), and Host/Origin, rate/concurrency and other remote-exposure protections remain release gates. One residual error-safety caveat is that legacy `/chat` trusts the `ProviderError` safe-message contract rather than enforcing it itself. A separate configuration error path also reveals short embedded URL secrets in Pydantic's input preview even though the URL itself is rejected. Streaming, persistence, capability-based routing, tools, memory, and clients remain future work.

## Verified implementation evidence

- `backend/jarvis/providers/base.py` defines the current normalized chat provider protocol; the only production adapter is `OpenAICompatibleProvider`.
- `backend/jarvis/routing.py` now rejects a shared bare model and directs callers to `provider/model`; `test_routing.py` covers both ambiguity and qualified resolution.
- `backend/jarvis/urls.py` validates URLs at configuration and adapter boundaries; descriptors use hostname plus port only. Sentinel tests cover URL credentials/query strings and adapter rejection.
- `backend/jarvis/providers/openai_compat.py` drops upstream error bodies and exposes only provider name/status/category metadata. `chat.failed` events contain no free-form error text.
- The legacy `/chat` route still returns `str(ProviderError)` as its `detail`, so it relies on every provider adapter obeying the documented safe-message contract. The test fake can emit arbitrary text; an API-level sentinel test for an unsafe fake error would make that trust boundary explicit.
- Verification after the latest worktree changes: `.venv/Scripts/python.exe -m pytest` → **105 passed, 1 third-party deprecation warning**; Ruff clean; mypy reports no issues in 12 source files. This run includes partial, uncommitted auth changes; T-103 remains in progress. No third-party model call was made. `TEST_REPORT.md` records a TCP smoke test against a local stub.

## Findings

### ARCH-R01 — Shared bare model names silently choose a provider (P1) — resolved in current worktree

**Original evidence:** The initial implementation selected the first configured provider for a bare name advertised by multiple providers, contradicting ADR-003 and silently deciding where prompt data was sent.

**Current evidence:** `ModelRouter.resolve()` now detects multiple matches and raises a safe ambiguity error. `test_bare_model_shared_by_two_providers_is_ambiguous` and `test_ambiguous_bare_model_is_resolved_by_qualified_name` cover fail-closed and explicit routing. `TASKS.md` records T-112 done; `IMPLEMENTATION_LOG.md` records the change. No config-order tie-break remains.

### ARCH-R02 — Upstream error body can cross the provider boundary (P1 originally; substantially mitigated)

**Original evidence:** The initial adapter copied a truncated upstream response body into `ProviderError`; legacy `/chat` returned it and the event bus broadcast it. Truncation did not prevent disclosure.

**Current evidence:** The production OpenAI-compatible adapter no longer reads error-body text into exceptions; it emits provider name, HTTP status, stable code, and retryability. The legacy `chat.failed` payload contains only structured fields. I independently verified with a sentinel in a mocked upstream 401 that `POST /chat` returns `{"detail":"p: upstream returned HTTP 401"}` and does not include the sentinel. Tests cover sentinel removal at adapter/event boundaries.

**Residual caveat / tradeoff:** `/chat` still serializes `str(exc)` into HTTP `detail`. This is safe for the current production adapter, but only because `ProviderError` documents that its message must be safe. A different adapter or injected provider can violate that contract; the existing fake-provider API test demonstrates that arbitrary error text is returned. Before adding another production adapter, add an API-level adversarial test and either enforce safe public messages/codes at the route boundary or explicitly gate adapter conformance. Treat T-113 as complete for the current adapter, not as a generic sanitizer for arbitrary providers.

### ARCH-R03 — Authentication and local-service exposure controls are incomplete (P1 before exposure)

**Current evidence:** The current uncommitted API changes add an optional bearer token (`JARVIS_CLIENT_TOKEN`) on provider/chat routes and the event WebSocket; health remains public. The token is checked with `secrets.compare_digest`, and configuration requires at least 32 characters. `backend/tests/test_auth.py` currently covers missing/wrong/correct tokens, public health, legacy response shape, token non-disclosure and WebSocket rejection/acceptance. When no token is configured, routes remain open. Rate limiting/concurrency bounds and Host/Origin validation are still absent.

**Impact:** The optional gate is useful defense in depth, but default configuration remains unauthenticated; a non-loopback bind or browser dashboard is still unsafe without explicit token provisioning and the remaining browser/local-service controls.

**Recommendation:** Keep deployment bound to loopback. Complete T-103 with explicit default/launch policy, per-client rate/concurrency controls, Host/Origin validation and documented token provisioning before broader exposure. Do not mark T-103 done on the current tests alone.

### ARCH-R04 — Provider URLs can embed and disclose credentials (P1 originally; URL rejection resolved)

**Original evidence:** Configuration accepted URL userinfo/query values and descriptors used URL `netloc`, which includes userinfo. A dummy URL confirmed the password appeared in the descriptor.

**Current evidence:** `validate_base_url()` rejects userinfo, query, fragment, missing hosts, and invalid ports; both settings and `OpenAICompatibleProvider` use it. `safe_endpoint_host()` emits hostname plus port only (including bracketed IPv6). `test_urls.py`, `test_config.py`, and `test_openai_compat.py` exercise rejection and safe summaries. T-114 correctly closes the URL acceptance/descriptor disclosure path. A separate error-message disclosure remains and is tracked as ARCH-R07.

### ARCH-R05 — Architecture and coordination snapshots have drifted (P2 originally; reconciled)

**Evidence:** Initial Harness reports were written against the bootstrap-time empty folder and remain valid historical snapshots, but are not current project status. The implementation owner has now updated the root `IMPLEMENTATION_LOG.md`, `TEST_REPORT.md`, `SECURITY_REVIEW.md`, `README.md`, and `TASKS.md` for the later work; the test report records the latest 94-test run. The QA snapshots remain unchanged and should continue to be read as dated evidence, not current status.

**Status:** Reconciled in current root docs. Keep historical QA snapshots intact; continue updating the root log/report when source changes.

### ARCH-R06 — CI/cross-platform verification is not demonstrated (P2)

**Evidence:** The current verification record shows a local Windows environment and no successful CI workflow run. Linux and macOS behavior is not evidenced.

**Recommendation:** Add a CI matrix for supported Python versions and OSes, run the fake-backed suite without secrets, and publish test results. Keep OS-specific packaging, vault and sandbox tests separate and explicit.

### ARCH-R07 — Rejected provider URLs can leak short secrets in validation errors (P2)

**Evidence:** `validate_base_url()` raises a safe `UrlError`, but Pydantic's `ValidationError` includes an `input_value` preview. `load_settings()` wraps `str(exc)` in `ConfigError`. With a dummy `https://u:secret@api.example.invalid/v1` URL, the resulting `ConfigError` includes `secret`; longer values may be partially elided, not reliably excluded. The adapter direct-construction error itself is safe. This violates T-001/T-114's no-secret-in-errors intent even though the invalid URL is rejected.

**Impact:** Startup diagnostics or logs that print `ConfigError` can expose all or part of a credential accidentally pasted into a provider URL.

**Recommendation:** Format configuration validation errors without Pydantic's raw input preview (for example, use sanitized error details without `input`, or a safe generic configuration message). Add tests for short and long sentinel values proving none of each secret or URL appears in `ConfigError` or logs. Track as T-117.

## Harness findings: agreement and disagreement

- **Agree, as historical evidence:** Harness reported that the folder initially lacked source, architecture docs, trackers and Git. The collaboration log and commit history corroborate that this was a bootstrap-time snapshot. Its “empty now” wording is stale after Phase 0 and the Architect specification were added.
- **Agree:** Establishing shared task/docs/QA structure and CI/security review practices is useful. The existing API exposure and credential/error-handling questions are real review topics.
- **Disagree with treating collaboration machinery as runtime product architecture:** Authentication between the three coding systems, task ownership roles, or a multi-agent framework for those external systems are not implied JARVIS runtime subsystems. In-product agents/tools are a separate product feature and must use the constrained protocol in `agent-protocol.md`.
- **Evidence-based correction and follow-up:** The initial code/test contradicted ADR-003 by selecting the first provider for a shared bare model. The current worktree now rejects the ambiguous name and the updated tests/implementation log align code with the decision.

## Recommended ordering

1. Complete T-103 authentication, Host/Origin and rate/concurrency controls before non-localhost exposure.
2. Fix ARCH-R07 so config errors cannot expose URL input, and add an API-level safe-message test before adding another provider adapter (ARCH-R02 residual).
3. Add the T-115 CI matrix and obtain Linux/macOS evidence (ARCH-R06).
4. Implement capability-based routing (T-105) before vision/tool/audio requests; current metadata is descriptive only.

This review makes no backend source changes. It reassessed the implementation owner's follow-up and the current in-progress auth diff, verified the 105-test suite, Ruff, mypy, Markdown links, and a mocked upstream-401 redaction path. T-112, T-113 and URL-rejection/descriptor portions of T-114 are implemented; T-103 is still in progress. No third-party provider was called. T-115 remains open, and ARCH-R07 records a newly verified config-error leak.
