# JARVIS Architecture Review

**Status:** Phase 0 Complete + API v1 Foundation + Security Hardening  
**Date:** 2026-12-12 (Updated)  
**Reviewer:** JARVIS QA Team (DeepSeek Harness / NVIDIA API)

---

## Executive Summary

**JARVIS Phase 0 is production-ready for its scope.** The core backend is implemented, tested (94 tests passing), and documented. Significant improvements since initial review:
- API v1 foundation with stable error envelopes, correlation IDs, capability records
- Security hardening: URL validation, error redaction, ambiguous routing fix
- Client token authentication (optional, env-based)
- Per-model capability system with provenance tracking

---

## Current Architecture (Phase 0 + v1 Foundation)

### Module Layout

```
backend/
  jarvis/
    config.py          # Typed env config: providers, client_token, capabilities, URL validation
    events.py          # In-process event bus with WebSocket fan-out, drop-newest policy
    routing.py         # Model string -> (provider, model) with ambiguity rejection
    api.py             # FastAPI app factory: legacy + /api/v1 routes, correlation IDs, auth
    providers/
      base.py          # Provider protocol, ProviderError with code/retryable/upstream_status
      openai_compat.py # OpenAI wire format adapter, URL validation, sanitized errors
      registry.py      # Name -> provider, built from settings
    capabilities.py    # Per-model capabilities with evidence (verified/reported/unknown)
    urls.py            # Base URL validation: rejects credentials, query, fragment, bad ports
    errors.py          # Stable error codes (12), v1 envelope, legacy compatibility
  tests/               # 94 tests: config, providers, routing, events, API v1, capabilities, URLs, auth
```

### Request Flow (Legacy `/chat`)

```
POST /chat
  -> ChatIn validation (Pydantic, payload limits)
  -> ModelRouter.resolve(model)
       provider/model  -> registry.get(provider)
       bare model      -> single advertising provider OR error if ambiguous
       no model        -> JARVIS_DEFAULT_MODEL
  -> Provider.chat(ChatRequest)
  -> EventBus.publish("chat.completed"/"chat.failed")  # sanitized fields only
  -> ChatOut
```

### API v1 Surface (Target Contract)

| Endpoint | Auth | Description |
|----------|------|-------------|
| `GET /api/v1/health` | ❌ | Readiness + subsystem status |
| `GET /api/v1/providers` | ✅ | Provider descriptors (no secrets) |
| `GET /api/v1/models` | ✅ | Per-model capabilities with evidence |
| `POST /api/v1/runs` | ✅ | **Planned T-116** - run-based chat |

---

## Design Decisions Validated

| Decision | Status | Evidence |
|----------|--------|----------|
| One adapter shape, many vendors | ✅ | OpenAI-compatible covers 6+ vendors |
| No silent misrouting | ✅ | Bare model ambiguity now raises error (T-112) |
| Event bus never blocks | ✅ | Drop-newest with `dropped` counter |
| Secrets env-only, never serialized | ✅ | `ProviderDescriptor` excludes credentials; `ProviderError` sanitized |
| Stable error codes + envelope | ✅ | 12 codes, v1 only, legacy unchanged |
| Correlation IDs for tracing | ✅ | `x-correlation-id` middleware, validated |
| Per-model capabilities with provenance | ✅ | `adapter_static` (verified) vs `user_override` (reported) |
| URL hygiene at config + adapter boundaries | ✅ | Rejects credentials, query, fragment, bad ports (T-114) |

---

## Architecture Assessment

| Criterion | Score | Notes |
|-----------|-------|-------|
| **Modularity** | 9.5/10 | Clean separation: config, routing, providers, events, API, capabilities, URLs, errors |
| **Extensibility** | 9.5/10 | Provider protocol, capability system, v1 router ready for runs |
| **Testability** | 9.5/10 | 94 tests, mock transport, dependency injection, no external deps |
| **Security** | 9/10 | Env-only secrets, input validation, SSRF protection, URL hygiene, error redaction, optional auth |
| **Performance** | 9/10 | Non-blocking event bus, async throughout, payload limits |
| **Observability** | 9/10 | Correlation IDs, event bus metrics, structured errors, health subsystems |
| **Error Handling** | 9/10 | Typed errors, stable codes, retryable flags, sanitized messages |

---

## Findings (Updated)

| Issue ID | Severity | Component | Description | Status |
|----------|----------|-----------|-------------|--------|
| ARCH-001 | **INFO** | Specs | Architect specification reviewed and incorporated | Resolved |
| ARCH-002 | **LOW** | Provider | Only OpenAI-compatible adapter implemented | T-104 planned |
| ARCH-003 | **LOW** | Persistence | No persistence layer | T-102 planned |
| ARCH-004 | **LOW** | Auth | No rate limiting (token auth implemented) | T-103 partial |
| ARCH-005 | **LOW** | Streaming | No token streaming | T-101 planned |
| ARCH-006 | **LOW** | CI/CD | No CI pipeline | T-115 planned |

---

## Planned Architecture (Phases 1-6)

| Phase | Goal | Key Tasks | Status |
|-------|------|-----------|--------|
| 0 ✅ | Core backend | Providers, routing, events, API, docs | **Done (94 tests)** |
| 0+ ✅ | API v1 + security | v1 routes, capabilities, URL hygiene, auth | **Done** |
| 1 🔄 | Streaming + persistence + auth | T-101, T-102, T-103 (rate limiting) | **Ready to start** |
| 2 | Provider breadth | T-104 (Anthropic/Gemini), T-105 (capability routing) | Pending |
| 3 | Frontend | T-106 (React dashboard + Playwright) | Pending |
| 4 | Desktop shell | T-107 (Tauri) | **Blocked: no Rust** |
| 5 | Voice/perception | T-108, T-109 | Pending |
| 6 | Agents/automation | T-110, T-111 | Pending |

---

## Recommendations

### Immediate (QA can help)
1. **Set up CI/CD pipeline** (T-115) — GitHub Actions matrix: Python 3.11–3.13 × Linux/macOS/Windows
2. **Run dependency vulnerability scan** — `pip-audit` on current deps
3. **Add secret scanning** — GitLeaks/TruffleHog in CI
4. **Update QA documentation** — Reflect current 94-test state

### Phase 1 Preparation (Engineer)
1. **T-101 Streaming**: Add `stream()` to Provider protocol, implement SSE/WS
2. **T-102 Persistence**: SQLite schema for conversations/messages/facts + migrations
3. **T-103 Rate limiting**: Token bucket per client_token, 429 responses
4. **T-116 Runs**: `/api/v1/runs` with SSE events and cancel

### Short-term
1. **Install Rust toolchain** to unblock Phase 4 (Tauri)
2. **Plan Anthropic/Gemini adapters** (T-104) with tool-use mapping
3. **Add contract testing** for Provider protocol

---

## Next Steps for QA Team

- [ ] Create GitHub Actions workflow (T-115)
- [ ] Run `pip-audit` and document results
- [ ] Update TEST_REPORT.md with 94-test results
- [ ] Update SECURITY_REVIEW.md with current posture
- [ ] Update KNOWN_ISSUES.md with resolved items
- [ ] Design Phase 1 test strategy (streaming, persistence, rate limiting)

---

*This review reflects the actual state of the repository as of 2026-12-12. Phase 0 + v1 foundation is complete with 94 passing tests, clean linting, and strict type checking.*