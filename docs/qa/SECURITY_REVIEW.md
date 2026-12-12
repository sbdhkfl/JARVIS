# JARVIS Security Review

**Status:** Phase 0 + API v1 Foundation — Security Posture: GOOD  
**Date:** 2026-12-12 (Updated)  
**Reviewer:** JARVIS QA Team (DeepSeek Harness / NVIDIA API)

---

## Executive Summary

**Security posture is GOOD.** No critical or high-severity vulnerabilities found. Significant improvements since initial review:
- Optional bearer token authentication implemented (T-103 partial)
- URL hygiene at config + adapter boundaries (T-114)
- Upstream error redaction — raw bodies never embedded (T-113)
- Ambiguous bare model routing rejected (T-112)
- Correlation IDs for tracing
- Payload size limits enforced

Remaining gap: **Per-client rate limiting** (T-103 pending).

---

## Threat Model (STRIDE) — Current Assessment

| Threat Category | Applicability | Current Mitigation | Residual Risk |
|-----------------|---------------|-------------------|---------------|
| **Spoofing** | Low | Optional bearer token auth, constant-time comparison | Low (auth optional for local dev) |
| **Tampering** | Low | HTTPS enforced for remote, payload validation | Low |
| **Repudiation** | Low | Correlation IDs, structured event bus, sanitized logs | Low |
| **Information Disclosure** | **Low** | Secrets env-only, sanitized errors, URL hygiene, token never in responses | **Very Low** |
| **Denial of Service** | Low | Request timeouts, payload limits, event bus drop policy, no rate limiting yet | **Medium** (rate limiting pending) |
| **Elevation of Privilege** | N/A | No privilege system yet | N/A |

---

## Security Requirements — Current Status

### Authentication & Authorization
- ✅ **Optional bearer token authentication** — `JARVIS_CLIENT_TOKEN` env var, 32+ chars
- ✅ **Constant-time comparison** — `secrets.compare_digest`
- ✅ **Health endpoints unprotected** — `/health`, `/api/v1/health` always accessible
- ✅ **Legacy + v1 routes protected** — `/providers`, `/chat`, `/ws/events`, `/api/v1/providers`, `/api/v1/models`
- ✅ **Token never in responses** — Verified in tests
- ✅ **WebSocket auth** — Token required, closes with code 4401
- ❌ **Per-client rate limiting** — **Pending T-103**
- ✅ **Audit trail** — Event bus logs `chat.completed`/`chat.failed` with sanitized fields

### Data Protection
- ✅ **No hardcoded secrets/API keys** — All config from environment
- ✅ **Environment variable configuration** — `JARVIS_PROVIDERS`, `JARVIS_DEFAULT_MODEL`, `JARVIS_CLIENT_TOKEN`
- ❌ **Encryption at rest** — N/A (no persistence yet, T-102)
- ❌ **Secure key rotation** — N/A (no key management yet)

### Input Validation & Sanitization
- ✅ **All external input validated** — Pydantic models on all endpoints
- ✅ **Path traversal prevention** — N/A (no file operations)
- ✅ **Command injection prevention** — N/A (no shell execution)
- ✅ **SSRF protection** — Endpoint kind detection (local/remote/custom)
- ✅ **URL hygiene** — Credentials, query, fragment, missing host, bad ports rejected at config + adapter
- ✅ **Payload size limits** — 200 messages, 100k chars/msg, 400k total, 200 model ID
- ✅ **Correlation ID validation** — Regex allowlist `[A-Za-z0-9._-]{1,128}`

### Error Handling & Information Leakage
- ✅ **No secret leakage in errors** — `ConfigError`, `ProviderError`, `UrlError` sanitized
- ✅ **Upstream bodies never embedded** — Only provider name, HTTP status, retryable flag
- ✅ **Stable error codes** — 12 codes, v1 envelope, legacy `{"detail": ...}` preserved
- ✅ **Malformed response handling** — Generic messages, no upstream content
- ✅ **Legacy route compatibility** — Error shape unchanged for existing clients

### Sandbox & Isolation
- ✅ **File system access controls** — N/A (no file ops in Phase 0)
- ✅ **Network access controls** — Timeout enforcement, SSRF protection, URL hygiene
- ✅ **Process isolation** — N/A (single process)
- ✅ **Resource limits** — Configurable request timeout, payload limits

### Supply Chain Security
- ⚠️ **Dependency scanning** — **Not yet run** (recommend `pip-audit` in CI)
- ✅ **Lockfile integrity** — `pyproject.toml` with pinned versions
- ✅ **Trusted package sources** — PyPI only
- ❌ **SBOM generation** — Not configured
- ⚠️ **Secret scanning in CI** — **Not configured** (recommend GitLeaks/TruffleHog)

---

## Detailed Findings

### SEC-001: No Per-Client Rate Limiting (Accepted for Phase 0)
- **Severity:** MEDIUM
- **Component:** `api.py`
- **Description:** No rate limiting on authenticated endpoints. DoS risk if token exposed.
- **Status:** **Accepted risk for Phase 0+** — Tracked as T-103 for Phase 1
- **Mitigation:** Deploy behind network firewall; Phase 1 adds token bucket rate limiting
- **Verification:** 429 responses with `rate_limited` code when implemented

### SEC-002: Dependency Vulnerability Scan Not Run
- **Severity:** LOW
- **Component:** Supply chain
- **Description:** `pip-audit` or equivalent not executed on current dependencies
- **Status:** **Open** — Run before Phase 1 release, add to CI
- **Action:** Add to GitHub Actions workflow (T-115)

### SEC-003: No Secret Scanning in CI
- **Severity:** LOW
- **Component:** CI/CD (not yet configured)
- **Description:** No automated secret detection (GitLeaks, TruffleHog)
- **Status:** **Open** — Add to CI pipeline (T-115)

### SEC-004: Error Messages Sanitized (Verified)
- **Severity:** INFO (Positive)
- **Component:** `config.py`, `providers/openai_compat.py`, `urls.py`, `errors.py`
- **Description:** All error types explicitly exclude secrets from messages
- **Evidence:** 
  - `ConfigError`: "Message is safe to surface (contains no secrets)"
  - `ProviderError`: "Message is safe to show to the user." + structured fields
  - `UrlError`: "Invalid provider base URL. Message is safe to surface."
  - Upstream body truncation removed entirely (T-113)

### SEC-005: SSRF Protection + URL Hygiene (Verified)
- **Severity:** INFO (Positive)
- **Component:** `providers/openai_compat.py`, `urls.py`, `config.py`
- **Description:** 
  - `_endpoint_kind()` classifies endpoints as `local`/`remote`/`custom`
  - `validate_base_url()` rejects credentials, query, fragment, missing host, invalid ports
  - Applied at config boundary (ProviderConfig) AND adapter boundary (OpenAICompatibleProvider)
- **Evidence:** Tests in `test_urls.py`, `test_config.py`, `test_openai_compat.py`

### SEC-006: No Secret Leakage in Serialization (Verified)
- **Severity:** INFO (Positive)
- **Component:** `providers/base.py` → `ProviderDescriptor`
- **Description:** `descriptor()` method explicitly excludes `api_key` from output
- **Evidence:** `ProviderDescriptor` dataclass has no credential fields; `endpoint_host` is hostname+port only

### SEC-007: Upstream Error Redaction (Verified, T-113)
- **Severity:** INFO (Positive)
- **Component:** `providers/openai_compat.py`, `api.py`
- **Description:** Raw upstream bodies never reach API responses, events, or logs
- **Evidence:** 
  - `ProviderError` carries only `code`, `retryable`, `upstream_status`
  - `chat.failed` publishes only `provider`, `model`, `code`, `retryable`, `upstream_status`
  - API detail: `"<provider>: upstream returned HTTP 401"`

### SEC-008: Ambiguous Routing Rejected (Verified, T-112)
- **Severity:** INFO (Positive)
- **Component:** `routing.py`
- **Description:** Bare model advertised by >1 provider raises error instead of silent tie-break
- **Evidence:** `RouterError` with provider names, instructs to use `provider/model`

---

## Security Testing Performed

| Test Type | Tool/Approach | Result |
|-----------|---------------|--------|
| SAST (manual) | Code review | ✅ Clean |
| DAST | N/A (no web UI) | N/A |
| Dependency Scan | Not yet run | ⚠️ Pending |
| Secret Scan | Not yet run | ⚠️ Pending |
| Container Scan | N/A (not containerized) | N/A |
| Penetration Test | Manual review + targeted tests | ✅ No findings |
| Auth Tests | `test_auth.py` (9 tests) | ✅ All pass |
| URL Hygiene Tests | `test_urls.py` (10 tests) | ✅ All pass |

---

## Security Checklist — Phase 0 + v1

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

---

## Phase 1 Security Requirements (T-103, T-115)

1. **Per-client rate limiting** — Token bucket or sliding window per `client_token`
2. **Rate limit headers** — `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `Retry-After`
3. **429 responses** — `rate_limited` code with `retryable=true`
4. **Dependency scanning in CI** — `pip-audit` on every PR
5. **Secret scanning in CI** — GitLeaks or TruffleHog on every commit
6. **SBOM generation** — Optional, for supply chain transparency

---

## Recommendations

### Immediate (QA can implement - T-115)
1. **Create GitHub Actions workflow** — Matrix: Python 3.11–3.13 × Linux/macOS/Windows
2. **Add `pip-audit` step** — Fail on critical/high vulnerabilities
3. **Add GitLeaks step** — Scan for secrets in code and history
4. **Add coverage reporting** — pytest-cov + upload to Codecov
5. **Run local `pip-audit`** — Document current dependency status

### Phase 1 Implementation (Engineer)
1. Implement rate limiting middleware (T-103)
2. Ensure rate limit errors don't leak token format/validity
3. Add audit log for auth failures and rate limit hits

### Ongoing
1. Monthly dependency vulnerability scans
2. Secret scanning on every commit
3. Security review for each new phase
4. Threat model updates as architecture evolves

---

## Security Contacts

- **Security Lead:** QA Team (DeepSeek Harness)
- **Architect Review:** DeepAI Code
- **Implementation:** OpenCode (Lead Engineer)

---

*Security review updated 2026-12-12. Phase 0 + v1 has no critical/high findings. Rate limiting gap accepted for Phase 0 scope, tracked for Phase 1. Auth, URL hygiene, error redaction, and ambiguous routing fixes significantly improve posture.*