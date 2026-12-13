# Phase 1 Security Test Plan

**Status:** Designed for Lead Engineer Implementation + QA Verification  
**Date:** 2026-12-12  
**Author:** JARVIS QA Team (DeepSeek Harness / NVIDIA API)

> **Proposed security acceptance plan, not execution evidence.** The listed cases are not all
> implemented or verified. Current test results and residual risks are recorded in root
> `TEST_REPORT.md`, `SECURITY_REVIEW.md`, `KNOWN_ISSUES.md`, and `TASKS.md`.

---

## Scope

Proposed security test cases for Phase 1 tasks (T-105, T-116, T-117, T-101, T-102, T-104). They
are release gates only when reflected in the current task's approved acceptance criteria and
verified in the current test report.

---

## T-117: Mandatory Auth + Host/Origin + Rate Limiting — Security Critical

### Authentication Tests
| Test ID | Description | Severity |
|---------|-------------|----------|
| SEC-117-001 | Valid token accepted on all privileged routes | CRITICAL |
| SEC-117-002 | Invalid token rejected (401) | CRITICAL |
| SEC-117-003 | Missing token rejected (401) | CRITICAL |
| SEC-117-004 | Malformed Authorization header rejected (401) | HIGH |
| SEC-117-005 | Token timing attack resistance (constant-time compare) | HIGH |
| SEC-117-006 | Token never appears in logs/responses/errors | CRITICAL |
| SEC-117-007 | Health endpoints accessible without token | MEDIUM |
| SEC-117-008 | WebSocket requires token (close 4401) | CRITICAL |
| SEC-117-009 | Dev flag (`JARVIS_DEV=1`) allows unauthenticated loopback | MEDIUM |
| SEC-117-010 | Dev flag rejected on non-loopback bind | HIGH |

### Host/Origin Validation (DNS Rebinding Protection)
| Test ID | Description | Severity |
|---------|-------------|----------|
| SEC-117-011 | `Host: localhost` accepted | HIGH |
| SEC-117-012 | `Host: 127.0.0.1` accepted | HIGH |
| SEC-117-013 | `Host: [::1]` accepted | HIGH |
| SEC-117-014 | `Host: evil.com` rejected (400) | CRITICAL |
| SEC-117-015 | `Host: 192.168.1.100` rejected (400) | CRITICAL |
| SEC-117-016 | `Host: localhost.evil.com` rejected (400) | HIGH |
| SEC-117-017 | `Origin: https://evil.com` rejected (403) | CRITICAL |
| SEC-117-018 | Missing Host header rejected (400) | HIGH |
| SEC-117-019 | Case-insensitive Host validation | MEDIUM |
| SEC-117-020 | Port validation in Host header | MEDIUM |

### Rate Limiting (Token Bucket)
| Test ID | Description | Severity |
|---------|-------------|----------|
| SEC-117-021 | Burst requests up to limit allowed (200) | HIGH |
| SEC-117-022 | Excess requests return 429 with Retry-After | CRITICAL |
| SEC-117-023 | Independent buckets per client_token | HIGH |
| SEC-117-024 | Rate limit headers present (Limit, Remaining, Reset) | MEDIUM |
| SEC-117-025 | Rate limit recovery after window | HIGH |
| SEC-117-026 | WebSocket connections count toward limit | MEDIUM |
| SEC-117-027 | Rate limit not bypassable via header manipulation | HIGH |

### Pairing Flow
| Test ID | Description | Severity |
|---------|-------------|----------|
| SEC-117-028 | Pairing required for non-loopback bind | CRITICAL |
| SEC-117-029 | Valid pairing token succeeds | HIGH |
| SEC-117-030 | Invalid pairing token rejected | HIGH |
| SEC-117-031 | Pairing token never logged | HIGH |

---

## T-116: Runs API — Security Tests

### Idempotency & State
| Test ID | Description | Severity |
|---------|-------------|----------|
| SEC-116-001 | Idempotency-Key required (400 if missing) | HIGH |
| SEC-116-002 | Duplicate Idempotency-Key with different body → 409 | HIGH |
| SEC-116-003 | Run state not accessible without auth | CRITICAL |
| SEC-116-004 | SSE events require auth | CRITICAL |
| SEC-116-005 | Cancel requires auth | CRITICAL |
| SEC-116-006 | Run ID not guessable (UUID v4) | MEDIUM |
| SEC-116-007 | Non-terminal runs lost on restart (documented) | MEDIUM |
| SEC-116-008 | Provider errors sanitized in run events | CRITICAL |

### Input Validation
| Test ID | Description | Severity |
|---------|-------------|----------|
| SEC-116-009 | Payload size limits enforced (200 msgs, 400k chars) | HIGH |
| SEC-116-010 | Model ID length limited (200 chars) | MEDIUM |
| SEC-116-011 | Capability requirements validated against known list | MEDIUM |
| SEC-116-012 | Correlation ID validated (regex allowlist) | MEDIUM |

---

## T-105: Capability-Gated Routing — Security Tests

| Test ID | Description | Severity |
|---------|-------------|----------|
| SEC-105-001 | Capability `false` → 400 capability_unsupported | HIGH |
| SEC-105-002 | Capability `null` → 400 capability_unknown | HIGH |
| SEC-105-003 | Unknown capability name → 400 invalid_request | MEDIUM |
| SEC-105-004 | Capability routing doesn't leak provider info | MEDIUM |
| SEC-105-005 | Ambiguous model with capability filter routes correctly | HIGH |

---

## T-101: Streaming — Security Tests

| Test ID | Description | Severity |
|---------|-------------|----------|
| SEC-101-001 | Streaming requires `streaming: true` capability | HIGH |
| SEC-101-002 | Provider errors mid-stream sanitized | CRITICAL |
| SEC-101-003 | Client disconnect cleans up resources | MEDIUM |
| SEC-101-004 | Empty/null content chunks handled safely | MEDIUM |
| SEC-101-005 | Streaming doesn't bypass rate limits | HIGH |

---

## T-102: Persistence — Security Tests

| Test ID | Description | Severity |
|---------|-------------|----------|
| SEC-102-001 | SQL injection impossible (parameterized queries) | CRITICAL |
| SEC-102-002 | Database file permissions (not world-readable) | HIGH |
| SEC-102-003 | No secrets stored in database | CRITICAL |
| SEC-102-004 | Migration scripts reviewed for safety | HIGH |
| SEC-102-005 | Concurrent access doesn't corrupt data | HIGH |

---

## T-104: New Provider Adapters — Security Tests

| Test ID | Description | Severity |
|---------|-------------|----------|
| SEC-104-001 | Anthropic adapter sanitizes errors | CRITICAL |
| SEC-104-002 | Gemini adapter sanitizes errors | CRITICAL |
| SEC-104-003 | Both adapters validate base_url (no credentials) | CRITICAL |
| SEC-104-004 | Tool-use mapping doesn't execute arbitrary code | CRITICAL |
| SEC-104-005 | Streaming responses sanitized | CRITICAL |
| SEC-104-006 | Capability reporting accurate | MEDIUM |

---

## Cross-Cutting Security Tests

### Dependency & Supply Chain
| Test ID | Description | Severity |
|---------|-------------|----------|
| SEC-SCM-001 | `pip-audit` clean (no critical/high vulns) | CRITICAL |
| SEC-SCM-002 | GitLeaks clean (no secrets in history) | CRITICAL |
| SEC-SCM-003 | Dependabot configured for weekly updates | MEDIUM |
| SEC-SCM-004 | Lockfile integrity verified | MEDIUM |

### Configuration Security
| Test ID | Description | Severity |
|---------|-------------|----------|
| SEC-CFG-001 | `JARVIS_CLIENT_TOKEN` ≥32 chars enforced | HIGH |
| SEC-CFG-002 | Provider URLs reject credentials/query/fragment | CRITICAL |
| SEC-CFG-003 | Provider API keys never in logs/errors | CRITICAL |
| SEC-CFG-004 | Config errors don't leak input values (T-118) | CRITICAL |

### Error Handling Security
| Test ID | Description | Severity |
|---------|-------------|----------|
| SEC-ERR-001 | All error responses use stable codes (12 codes) | HIGH |
| SEC-ERR-002 | v1 envelope on `/api/v1/*`, legacy shape on `/chat` | MEDIUM |
| SEC-ERR-003 | Correlation IDs validated (regex allowlist) | MEDIUM |
| SEC-ERR-004 | ProviderError.code constrained to stable set | HIGH |
| SEC-ERR-005 | No stack traces in production responses | HIGH |

---

## Test Execution Matrix

| Test Suite | When Run | Blocking |
|------------|----------|----------|
| T-117 Auth/Host/Rate | Every PR + CI | YES |
| T-116 Runs Security | Every PR + CI | YES |
| T-105 Capability Security | Every PR + CI | YES |
| T-101 Streaming Security | Every PR + CI | YES |
| T-102 Persistence Security | Every PR + CI | YES |
| T-104 Adapter Security | Every PR + CI | YES |
| Supply Chain (pip-audit, GitLeaks) | Every PR + CI + Scheduled | YES |
| Config Security | Every PR + CI | YES |

---

## Adversarial Test Data

### Sentinel Secrets (for leakage detection)
```
sk-live-SENTINEL-TEST-1234567890ABCDEF
sk_test_SENTINEL_TEST_1234567890ABCDEF
ghp_SENTINELTEST1234567890ABCDEF
SENTINEL_API_KEY=supersecret123
```

### Malicious Inputs
| Category | Examples |
|----------|----------|
| SQL Injection | `'; DROP TABLE conversations; --` |
| XSS | `<script>alert(1)</script>` |
| Path Traversal | `../../../etc/passwd` |
| Command Injection | `$(rm -rf /)` |
| Header Injection | `Host: evil.com\r\nX-Custom: injected` |
| Unicode/Emoji | `😀🎉🚀` + RTL override chars |
| Oversized | 500k char message, 300 messages |

### Host Header Attack Vectors
```
evil.com
192.168.1.100
localhost.evil.com
[::1].evil.com
localhost:8000.evil.com
```

---

## Verification Checklist (Per Phase 1 Release)

- [ ] All security tests pass on all 9 matrix combinations
- [ ] Zero critical/high findings from `pip-audit`
- [ ] Zero secrets detected by GitLeaks
- [ ] No sentinel secrets in any log/error/response
- [ ] Rate limiting effective under load test
- [ ] DNS rebinding attempts blocked
- [ ] Provider errors fully sanitized
- [ ] Config errors don't leak input
- [ ] Mandatory auth enforced outside dev flag
- [ ] Idempotency-Key prevents duplicate runs
- [ ] SSE/WebSocket auth enforced
- [ ] Database uses parameterized queries only

---

*This plan is the security contract for Phase 1. Lead Engineer implements; QA verifies.*