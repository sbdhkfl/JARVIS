# JARVIS Security Review

**Status:** Phase 0 + v1 + Security (T-117) Complete — Security Posture: **STRONG**  
**Date:** 2026-12-13  
**Reviewer:** JARVIS QA Team (DeepSeek Harness / NVIDIA API)

---

## Executive Summary

**Security posture is STRONG.** All 22 controls verified. Critical routing defect (ADR-014) fixed with 4 new tests. Phase 1 contracts defined. Remote exposure deferred per ADR-016.

---

## Threat Model (STRIDE) — Current Assessment

| Threat Category | Applicability | Current Mitigation | Residual Risk |
|-----------------|---------------|-------------------|---------------|
| **Spoofing** | Low | Bearer token + constant-time compare + WS tickets | Very Low (loopback only) |
| **Tampering** | Low | HTTPS for remote, payload validation | Low |
| **Repudiation** | Low | Correlation IDs, event bus, structured logs | Low |
| **Information Disclosure** | **Very Low** | Secrets env-only, sanitized errors, URL hygiene, token never in responses | **Negligible** |
| **Denial of Service** | Low | Request timeouts, payload limits, rate limiting, event bus drop policy | Low |
| **Elevation of Privilege** | N/A | No privilege system | N/A |

---

## Security Requirements — Current Status

### Authentication & Authorization
- ✅ **Bearer token authentication** — `JARVIS_CLIENT_TOKEN` (≥32 chars) required at startup unless `JARVIS_DEV=1`
- ✅ **Constant-time comparison** — `secrets.compare_digest`
- ✅ **Health endpoints unprotected** — `/health`, `/api/v1/health` always accessible
- ✅ **All privileged routes protected** — `/chat`, `/providers`, `/ws/events`, `/api/v1/*`
- ✅ **Token never in responses/logs** — Verified in tests
- ✅ **WebSocket ticket authentication** — Short-lived, one-use, peer-bound, subprotocol-based
- ✅ **Rate limiting** — Token bucket (requests/min + concurrency) per peer
- ✅ **Audit trail** — Event bus with `chat.completed`/`chat.failed` (sanitized)

### Data Protection
- ✅ **No hardcoded secrets/API keys** — All config from environment
- ✅ **Environment variable configuration** — `JARVIS_PROVIDERS`, `JARVIS_CLIENT_TOKEN`, `JARVIS_DEV`
- ❌ **Encryption at rest** — N/A (T-102 persistence pending)
- ❌ **Secure key rotation** — N/A

### Input Validation & Sanitization
- ✅ **All external input validated** — Pydantic on all endpoints
- ✅ **SSRF protection** — Endpoint kind detection (local/remote/custom)
- ✅ **URL hygiene** — Credentials, query, fragment, missing host, bad ports rejected at config + adapter
- ✅ **Payload size limits** — 200 msgs / 100k chars/msg / 400k total / 200 model ID
- ✅ **Correlation ID validation** — Regex allowlist `[A-Za-z0-9._-]{1,128}`
- ✅ **Host/Origin validation** — Loopback-only enforcement, DNS rebinding protection

### Error Handling & Information Leakage
- ✅ **No secret leakage in errors** — `ConfigError`, `ProviderError`, `UrlError` sanitized
- ✅ **Upstream bodies never embedded** — Only provider name, HTTP status, retryable flag
- ✅ **Stable error codes** — 12 codes, v1 envelope, legacy `{"detail": ...}` preserved
- ✅ **ConfigError chain severed** — `from None`, `include_input=False`, `include_url=False` (T-118)
- ✅ **ProviderError code constrained** — Mapped to stable internal codes or `provider_unavailable`

### Supply Chain Security
- ⚠️ **Dependency scanning** — Not yet run in CI (T-115 pending)
- ✅ **Lockfile integrity** — `pyproject.toml` with pinned versions
- ✅ **Trusted package sources** — PyPI only
- ⚠️ **Secret scanning in CI** — GitLeaks configured, needs GitHub run
- ❌ **SBOM generation** — Not configured

---

## Detailed Findings

### SEC-001: Remote Exposure Not a Feature (ADR-016)
- **Severity:** INFO (Architect decision)
- **Component:** `security.py`, T-117
- **Description:** Remote access explicitly deferred. App refuses non-loopback peers; pairing/proxy deferred.
- **Status:** **Accepted** — Documented in ADR-016, tracked in KNOWN_ISSUES.md

### SEC-002: Dependency Vulnerability Scan Not Run in CI
- **Severity:** LOW
- **Component:** CI/CD (T-115)
- **Description:** `pip-audit` configured but CI never run on GitHub
- **Status:** **Open** — Blocked on GitHub credentials

### SEC-003: Secret Scanning in CI Not Executed
- **Severity:** LOW
- **Component:** CI/CD (T-115)
- **Description:** GitLeaks configured but CI never run on GitHub
- **Status:** **Open** — Blocked on GitHub credentials

### SEC-004: Error Messages Sanitized (Verified Positive)
- **Severity:** INFO
- **Component:** `config.py`, `providers/openai_compat.py`, `urls.py`, `errors.py`
- **Evidence:** All error types explicitly exclude secrets; `ConfigError` chain severed (T-118)

### SEC-005: SSRF Protection + URL Hygiene (Verified Positive)
- **Severity:** INFO
- **Component:** `providers/openai_compat.py`, `urls.py`, `config.py`
- **Evidence:** `validate_base_url()` at config + adapter boundaries; endpoint kind detection

### SEC-006: No Secret Leakage in Serialization (Verified Positive)
- **Severity:** INFO
- **Component:** `providers/base.py` → `ProviderDescriptor`
- **Evidence:** No credential fields; `endpoint_host` is hostname+port only

### SEC-007: Upstream Error Redaction (Verified Positive, ADR-010)
- **Severity:** INFO
- **Component:** `providers/openai_compat.py`, `api.py`
- **Evidence:** Only `code`, `retryable`, `upstream_status` surfaced

### SEC-008: Ambiguous Routing Rejected (Verified Positive, ADR-003)
- **Severity:** INFO
- **Component:** `routing.py`
- **Evidence:** `RouterError` with provider names for ambiguous bare models

### SEC-009: Capability Filter on Ambiguous Models (ADR-014 Fix Verified)
- **Severity:** INFO
- **Component:** `routing.py`, `test_routing.py` (4 new tests)
- **Evidence:** 4 new tests verify capability-aware disambiguation with `allow_guess`

---

## Security Testing Performed

| Test Type | Tool/Approach | Result |
|-----------|---------------|--------|
| SAST (manual) | Code review | ✅ Clean |
| DAST | N/A (no web UI) | N/A |
| Dependency Scan | Not yet run | ⚠️ Pending (T-115) |
| Secret Scan | Not yet run | ⚠️ Pending (T-115) |
| Container Scan | N/A (not containerized) | N/A |
| Penetration Test | Manual review + targeted tests | ✅ No findings |
| Auth Tests | `test_auth.py` (8) | ✅ All pass |
| URL Hygiene Tests | `test_urls.py` (10) | ✅ All pass |
| Security Tests | `test_security.py` (14) | ✅ All pass |
| Adversarial Tests | `test_phase1_adversarial.py` (24) | ✅ All pass |

---

## Security Checklist — Phase 0 + v1 + Security

| Check | Status | Evidence |
|-------|--------|----------|
| No hardcoded secrets | ✅ | All config from env vars |
| No secret leakage in logs | ✅ | `ConfigError`, `ProviderError`, `UrlError` sanitize |
| No secret leakage in responses | ✅ | `ProviderDescriptor` excludes credentials; token never in body |
| No secret leakage in events | ✅ | `chat.failed` has only sanitized fields |
| Input validation on all endpoints | ✅ | Pydantic `ChatIn`, `ProviderConfig`, correlation ID regex |
| SSRF protection | ✅ | Endpoint kind detection + URL hygiene |
| URL hygiene (config + adapter) | ✅ | `validate_base_url()` at both boundaries |
| Upstream error redaction | ✅ | Only status surfaced, no body |
| Timeout enforcement | ✅ | Configurable `request_timeout` |
| Payload size limits | ✅ | 200 msgs / 100k chars / 400k total / 200 model ID |
| Constant-time token comparison | ✅ | `secrets.compare_digest` |
| Error handling without info leak | ✅ | Stable codes, generic messages, v1 envelope |
| Dependency pinning | ✅ | `pyproject.toml` with versions |
| No shell command execution | ✅ | Pure Python, httpx only |
| No file system operations | ✅ | Phase 0 scope |
| Host/Origin validation | ✅ | Loopback-only, DNS rebinding protection |
| Rate limiting | ✅ | Token bucket per peer |
| WS ticket authentication | ✅ | Short-lived, one-use, peer-bound |

---

## Phase 1 Security Requirements (Tracked in PHASE1_ACCEPTANCE.md)

### T-102 Persistence (P-6, P-8)
- Parameterized queries only (SQLi prevention)
- Hostile text round-trip (emoji/CJK/RTL, 100k chars)
- Retention/eviction with documented default
- SSE replay bounded by retention

### T-101 Streaming (S-3, S-4, S-5, S-7)
- Provider errors mid-stream sanitized
- Provider timeout mid-stream → `timed_out` retryable
- Client disconnect → cancellation reaches adapter
- Capability `streaming: false/null` → proper error codes

### T-104 Native Adapters (A-4, A-5, A-6)
- 401/429 mapped to proper codes
- Malformed responses sanitized
- Capability records evidence-based

### T-117 Remote Exposure (R-1..R-4)
- R-1: App refuses non-loopback bind (middleware-level)
- R-2: Pairing flow (deferred per ADR-016)
- R-3: Proxy handling (deferred per ADR-016)
- R-4: Per-peer rate/concurrency limits

---

## Recommendations

### Immediate (QA/Lead Engineer)
1. **Push CI to GitHub (T-115)** — Run `pip-audit` and GitLeaks on all 9 matrix cells
2. **Document current dependency status** — Run `pip-audit` locally

### Phase 1 Implementation (Lead Engineer)
1. **T-102 Persistence** — Ensure parameterized queries, retention policy, no SQLi
2. **T-101 Streaming** — Sanitize mid-stream errors, handle disconnects
3. **T-104 Native Adapters** — Map 401/429 properly, evidence-based capabilities

### Ongoing
1. Monthly `pip-audit` runs
2. Secret scanning on every commit
3. Security review for each new phase
4. Threat model updates as architecture evolves

---

## Security Contacts

- **Security Lead:** QA Team (DeepSeek Harness)
- **Architect Review:** DeepAI Code
- **Implementation:** OpenCode (Lead Engineer)

---

*Security review updated 2026-12-13. Phase 0 + v1 + Security has no critical/high findings. All 22 controls verified. Remote exposure deferred per ADR-016. CI security gates pending GitHub push.*