# JARVIS Security Review

**Status:** Phase 0 + API v1 Foundation — Security Posture: GOOD (Historical Record)  
**Date:** 2026-12-12  
**Reviewer:** JARVIS QA Team (DeepSeek Harness / NVIDIA API)

---

## Executive Summary

**This document reflects the security posture as of the QA team's initial review.** The Lead Engineer has since implemented additional fixes (T-118: ConfigError secret redaction, legacy `/chat` hardening). The root `SECURITY_REVIEW.md` in the repository root contains the current measured posture. This QA report is preserved as a historical snapshot.

---

## Threat Model (STRIDE) — Historical Assessment

| Threat Category | Applicability | Mitigation at Time of Review | Residual Risk |
|-----------------|---------------|------------------------------|---------------|
| **Spoofing** | Low | Optional bearer token auth | Medium (opt-in) |
| **Tampering** | Low | HTTPS enforced for remote | Low |
| **Repudiation** | Low | Correlation IDs, event bus | Low |
| **Information Disclosure** | Low | Secrets env-only, sanitized errors, URL hygiene | Very Low |
| **Denial of Service** | Low | Timeouts, payload limits, drop policy | Medium (no rate limiting) |
| **Elevation of Privilege** | N/A | No privilege system | N/A |

---

## Security Requirements — Status at Review Time

### Authentication & Authorization
- ✅ Optional bearer token authentication (`JARVIS_CLIENT_TOKEN`, ≥32 chars)
- ✅ Constant-time comparison (`secrets.compare_digest`)
- ✅ Health endpoints unprotected (`/health`, `/api/v1/health`)
- ✅ Legacy + v1 routes protected (`/providers`, `/chat`, `/ws/events`, `/api/v1/providers`, `/api/v1/models`)
- ✅ Token never in responses (verified in tests)
- ✅ WebSocket auth (closes with code 4401)
- ❌ **Per-client rate limiting** — Pending T-117
- ✅ Audit trail (event bus logs `chat.completed`/`chat.failed`)

### Data Protection
- ✅ No hardcoded secrets/API keys
- ✅ Environment variable configuration
- ❌ Encryption at rest — N/A (T-102 pending)
- ❌ Secure key rotation — N/A

### Input Validation & Sanitization
- ✅ All external input validated (Pydantic)
- ✅ SSRF protection (endpoint kind detection)
- ✅ URL hygiene (credentials/query/fragment rejected at config + adapter)
- ✅ Payload size limits (200 msgs / 100k chars / 400k total / 200 model ID)
- ✅ Correlation ID validation (regex allowlist)

### Error Handling & Information Leakage
- ✅ No secret leakage in errors (`ConfigError`, `ProviderError`, `UrlError`)
- ✅ Upstream bodies never embedded (only status surfaced)
- ✅ Stable error codes (12 codes, v1 envelope)
- ✅ Legacy route compatibility preserved

---

## Historical Findings

### SEC-001: No Per-Client Rate Limiting (Accepted for Phase 0)
- **Severity:** MEDIUM
- **Status:** Tracked as T-117 for Phase 1
- **Resolution:** Token bucket rate limiting with 429 responses

### SEC-002: Dependency Vulnerability Scan Not Run
- **Severity:** LOW
- **Status:** To be added to CI (T-115)
- **Action:** `pip-audit` in GitHub Actions

### SEC-003: No Secret Scanning in CI
- **Severity:** LOW
- **Status:** To be added to CI (T-115)
- **Action:** GitLeaks in GitHub Actions

### SEC-004: Error Messages Sanitized (Verified Positive)
- **Component:** `config.py`, `providers/openai_compat.py`, `urls.py`, `errors.py`
- **Evidence:** All error types explicitly exclude secrets

### SEC-005: SSRF Protection + URL Hygiene (Verified Positive)
- **Component:** `providers/openai_compat.py`, `urls.py`, `config.py`
- **Evidence:** `validate_base_url()` at config + adapter boundaries

### SEC-006: No Secret Leakage in Serialization (Verified Positive)
- **Component:** `providers/base.py` → `ProviderDescriptor`
- **Evidence:** No credential fields in descriptor

### SEC-007: Upstream Error Redaction (Verified Positive, T-113)
- **Component:** `providers/openai_compat.py`, `api.py`
- **Evidence:** Only `code`, `retryable`, `upstream_status` surfaced

### SEC-008: Ambiguous Routing Rejected (Verified Positive, T-112)
- **Component:** `routing.py`
- **Evidence:** `RouterError` with provider names for ambiguous bare models

---

## Post-Review Improvements (Implemented by Lead Engineer)

| Fix | Task | Description |
|-----|------|-------------|
| **ConfigError secret redaction** | T-118 | `ValidationError` chain severed (`from None`), `include_input=False`, `include_url=False` — sentinel secrets never in message, repr, or traceback |
| **Legacy `/chat` boundary hardening** | T-113 follow-up | `provider_failure_message()` composes detail from structured fields only; adapter contract breach cannot leak upstream body |
| **ProviderError code validation** | Architect finding | Pending: constrain to stable internal codes or fallback to `provider_unavailable` |

---

## Current State Reference

**For current security posture, see:**
- Root `SECURITY_REVIEW.md` — Updated with T-118, legacy hardening, and T-117 plans
- `IMPLEMENTATION_LOG.md` — Chronological security fixes
- `KNOWN_ISSUES.md` — Open security items (rate limiting, dependency scan, secret scan)

---

## Recommendations for Phase 1

1. **Mandatory auth** (T-117): Fail fast outside `JARVIS_DEV=1`
2. **Host/Origin validation** (T-117): DNS rebinding protection
3. **Rate limiting** (T-117): Token bucket per client_token
4. **ProviderError code validation**: Map unknown codes to `provider_unavailable`
5. **CI security gates** (T-115): `pip-audit` + GitLeaks as blocking
6. **Dependency scanning**: Monthly `pip-audit` runs

---

*This QA report is a historical snapshot dated 2026-12-12. The root `SECURITY_REVIEW.md` is the authoritative current record.*