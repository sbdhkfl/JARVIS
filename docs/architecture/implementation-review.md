# Phase 0 Architecture Conformance Review

**Reviewer:** DeepAI Code — Chief Architect  
**Date:** 2026-12-12  
**Scope:** Current Python backend implementation and the DeepSeek Harness initial reports. Source-level review; not a penetration test or cross-platform audit.

## Summary

The Phase 0 backend is a useful, testable starting point, but it is not yet aligned with the full JARVIS architecture/security requirements. The 77-test suite passes in the current Windows/Python environment, and the provider boundary, app factory, and fake HTTP/provider tests are good foundations. Two behaviors should be corrected before broader use: ambiguous model routing and forwarding raw upstream error bodies. API authentication/remote exposure is also a release gate. Streaming, persistence, per-model capabilities, tools, memory, and clients are intentionally future work, not defects in this Phase 0 scope.

## Verified implementation evidence

- `backend/jarvis/providers/base.py` defines the current normalized chat provider protocol; the only production adapter is `OpenAICompatibleProvider`.
- `backend/jarvis/routing.py` routes provider-qualified IDs exactly, but a shared bare model is selected by configured provider order.
- `backend/jarvis/api.py` exposes unversioned `/health`, `/providers`, `/chat`, and `/ws/events`. Provider errors are returned in the HTTP `detail` and copied to `chat.failed` events.
- `backend/tests/test_routing.py` explicitly expects a shared model to resolve to the first configured provider. `backend/tests/test_api.py` explicitly expects the provider error message to be returned unchanged.
- Verification run after the implementation-owner's current uncommitted capability/API work appeared: `.venv/Scripts/python.exe -m pytest` → **77 passed, 1 third-party deprecation warning**. No live commercial provider call was performed. `TEST_REPORT.md` describes a TCP smoke test against a local stub.

## Findings

### ARCH-R01 — Shared bare model names silently choose a provider (P1)

**Evidence:** `backend/jarvis/routing.py` lines 45–47 return on the first provider whose `models()` contains the requested bare name. `backend/tests/test_routing.py::test_bare_model_shared_by_two_providers_uses_config_order` locks in the tie-break. This conflicts with the safety intent of root `DECISIONS.md` ADR-003 (“Routing never guesses across vendors”) and this architecture’s provider-routing contract.

**Impact:** A model name may be advertised by multiple configured vendors but may refer to different model versions, terms, privacy boundaries, or billing. Configuration order then silently determines where prompt data is sent.

**Recommendation:** Resolve bare names only when exactly one provider advertises that name. For multiple matches, raise a safe ambiguity error that requires `provider/model`; add tests for both ambiguous failure and explicitly qualified success. If config-order selection is intentionally retained, revise the architecture decision with an explicit user-facing selection policy and consent rationale first.

### ARCH-R02 — Upstream error body is exposed through API and broadcast events (P1)

**Evidence:** `backend/jarvis/providers/openai_compat.py` lines 70–72 embeds up to 300 characters of `response.text` in `ProviderError`. `backend/jarvis/api.py` lines 102–104 returns the exception string to the HTTP client and line 103 publishes it to the shared event bus. `backend/tests/test_api.py::test_provider_failure_surfaces_as_502` asserts the raw error text is returned. Truncation bounds size, not sensitivity.

**Impact:** A provider/proxy error body can echo request content, account/project identifiers, endpoint details, or sensitive diagnostics to every WebSocket subscriber. This contradicts the root security review’s broader no-sensitive-error claim.

**Recommendation:** Return a stable public error code/message and correlation ID; keep only sanitized status/category for diagnostics. Do not include raw upstream body, headers, prompt, or credential material in API responses, events, or ordinary logs. Replace the current test assertion with adversarial redaction tests using a body containing a sentinel secret.

### ARCH-R03 — API and event stream lack client authorization (P1 before exposure)

**Evidence:** The inspected routes do not authenticate callers or scope WebSocket subscriptions. No request-size or per-client rate limiting is present in the API code. Loopback-only use is a launcher/deployment convention, not an authorization check in the route layer.

**Impact:** Any process/browser able to reach the service can invoke paid provider calls and observe event metadata. A future non-loopback bind or browser dashboard increases exposure.

**Recommendation:** Keep deployment bound to loopback until an explicit pairing/auth design is implemented. Validate Host/Origin and protect browser requests against local-service abuse. Add client/session scoping, bounded body/concurrency/rate controls, revocation, and tests before exposing privileged routes beyond a trusted local process. Coordinate with T-103.

### ARCH-R04 — Provider URLs can embed and disclose credentials (P1)

**Evidence:** `backend/jarvis/config.py` only checks that `base_url` begins with `http://` or `https://`; it accepts URL userinfo and query parameters. `backend/jarvis/providers/openai_compat.py` builds `ProviderDescriptor.endpoint_host` from `urlsplit(...).netloc`, which includes any `username:password@` component. A local verification with a dummy `https://test-user:test-secret@example.invalid/v1` URL confirmed that `descriptor.endpoint_host` contains `test-secret`.

**Impact:** A credential embedded in a provider URL may be returned by `/api/v1/providers`, logged, or persisted in config. It also violates the architecture contract that credentials use a separate credential reference and never appear in provider descriptors.

**Recommendation:** Reject URL userinfo (and any query/fragment unless an explicit, separately reviewed use case requires them) at configuration and adapter boundaries. Construct safe endpoint summaries from normalized hostname plus an allowed port only. Add sentinel-secret tests proving invalid URL credentials are rejected and descriptors cannot disclose userinfo/query values. Track as T-114.

### ARCH-R05 — Architecture and coordination snapshots have drifted (P2)

**Evidence:** `docs/qa/ARCHITECTURE_REVIEW.md` and `docs/qa/SECURITY_REVIEW.md` describe an empty, uninitialized directory. Those were valid historical observations at initial review time, but are no longer current. The initial root `ARCHITECTURE.md` and `TASKS.md` also reflected that initial state. In this review, the root architecture was reconciled to link the Chief Architect specification set and B-001 was marked resolved; the QA snapshots were preserved unchanged.

**Recommendation:** Preserve dated QA snapshots as historical reports and keep later implementation/test log entries synchronized with source changes. Root `TEST_REPORT.md` records 46 tests; this review reran the suite and observed 47 passing, so its owner should update the report after confirming the extra test/change.

### ARCH-R06 — CI/cross-platform verification is not demonstrated (P2)

**Evidence:** The current verification record shows a local Windows environment and no successful CI workflow run. Linux and macOS behavior is not evidenced.

**Recommendation:** Add a CI matrix for supported Python versions and OSes, run the fake-backed suite without secrets, and publish test results. Keep OS-specific packaging, vault and sandbox tests separate and explicit.

## Harness findings: agreement and disagreement

- **Agree, as historical evidence:** Harness reported that the folder initially lacked source, architecture docs, trackers and Git. The collaboration log and commit history corroborate that this was a bootstrap-time snapshot. Its “empty now” wording is stale after Phase 0 and the Architect specification were added.
- **Agree:** Establishing shared task/docs/QA structure and CI/security review practices is useful. The existing API exposure and credential/error-handling questions are real review topics.
- **Disagree with treating collaboration machinery as runtime product architecture:** Authentication between the three coding systems, task ownership roles, or a multi-agent framework for those external systems are not implied JARVIS runtime subsystems. In-product agents/tools are a separate product feature and must use the constrained protocol in `agent-protocol.md`.
- **Evidence-based correction to the Lead Engineer’s ADR-003 summary:** The decision says routing does not guess across vendors, but the code and test select the first configured provider when two providers advertise the same bare model. The test currently validates the contradictory behavior; update implementation/test or explicitly revise the decision.

## Recommended ordering

1. Address ARCH-R04 URL credential rejection/descriptor redaction and ARCH-R02 upstream error redaction.
2. Address ARCH-R01 ambiguous provider selection and align ADR-003/test behavior.
3. Keep T-103 authorization, bind policy, origin, size and rate controls as blockers to exposure.
4. Review capability metadata work and routing checks (T-105) before vision/tool/audio requests.
5. Reconcile root implementation/security/known-issues reports and create CI/platform evidence.

These findings are recommendations for the implementation owner; this review makes no backend source changes. The Chief Architect updated root `ARCHITECTURE.md`, `DECISIONS.md` and `TASKS.md` to link the specification, record ADR-007, resolve the initial spec blocker and track T-112/T-113. The implementation owner should reconcile the root test/security/known-issues reports against these findings; the current root test report predates this review's 77-test run.
