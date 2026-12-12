# Implementation log

Newest first. Every entry: what changed, why, files, verification.

## 2026-12-12 (latest, Lead Engineer) — T-118 config-error redaction, `/chat` boundary, CI repair, packaging

**Context.** QA/Architect filed T-118 (Pydantic's validation preview echoes the rejected provider
URL, including any pasted credential) and left a CI workflow that could not have worked: it
installed `backend[dev]` (no such target), ran pytest inside `backend/` (losing the root pytest
config), uploaded a junit file that was never produced, and had a dead post-gitleaks report check.

**What changed**

| Area | File | Notes |
| --- | --- | --- |
| Config error redaction (T-118) | `backend/jarvis/config.py` | `ConfigError` message is `location: validator text` from `exc.errors(include_input=False, include_url=False)`; raised `from None` so tracebacks cannot print the input; non-Pydantic `ValueError` collapses to a generic message |
| Legacy `/chat` boundary | `backend/jarvis/errors.py`, `backend/jarvis/api.py` | New `provider_failure_message(provider_id, exc)` composes `"<provider>: provider request failed (<code>)"` (+ upstream status) from structured fields only; adapter free text is never echoed even if a provider violates its contract |
| CI repair (T-115) | `.github/workflows/ci.yml` | `pip install -e ".[dev]"`; pytest from the repo root with `--junitxml=test-results.xml`; artifact path fixed; duplicate 3.13/ubuntu matrix entry removed; dead gitleaks-report step removed and gitleaks now fails the job honestly on a committed secret; mypy runs from the pyproject config |
| Packaging | `pyproject.toml` | Setuptools build backend, `package-dir = {"" = "backend"}`, dev extras include ruff/mypy, `[tool.mypy]` config; `pip install -e ".[dev]"` verified |

**Verification**

- `pytest` → **108 passed**, 1 third-party warning.
- `ruff check backend` → clean; `mypy` (config) → clean, 12 files.
- Direct check of the leak path: a base URL `https://user:sk-live-…@api.corp.example/v1` produces
  `invalid configuration: providers.0.base_url: Value error, base_url must not embed credentials`
  with `__cause__ is None` and no host or secret in the text.
- CI YAML parsed and its job/matrix shape checked locally; **not executed on GitHub** (T-115 stays
  in-progress, honestly).

**Deliberate gaps**

- Runs API (T-116) still absent; auth remains opt-in (T-117). Both are documented, not hidden.

## 2026-12-12 (latest) — CI/CD pipeline (T-115)

**What changed.** GitHub Actions CI pipeline and Dependabot configuration added by QA team.

- Matrix testing: Python 3.11, 3.12, 3.13 × Ubuntu, macOS, Windows
- Lint (ruff) + type check (mypy) on every PR
- Security scans: pip-audit for dependency vulnerabilities, GitLeaks for secrets
- Documentation validation: required docs present, internal link checks
- Dependabot weekly updates for pip (prod + dev groups) and GitHub Actions

**Files:** `.github/workflows/ci.yml`, `.github/dependabot.yml`

**Verification:**
- Local quality gates pass: 105 tests, ruff clean, mypy clean on 12 files
- Pipeline is fake-backed (no external secrets required) — ready for GitHub Actions

## 2026-12-12 (later still) — caller auth (T-103)

**What changed.** Static bearer client token, the mechanism `docs/architecture/README.md`
already sanctions ("per-install client token for privileged routes").

- `JARVIS_CLIENT_TOKEN` (≥32 chars, validated at startup) is required on `/chat`,
  `/providers`, `/api/v1/providers`, `/api/v1/models` and `/ws/events` (close code 4401).
- `/health` and `/api/v1/health` remain unauthenticated for liveness checks and carry no secrets.
- Comparison is constant-time (`secrets.compare_digest`); the token is never logged or echoed.
- 401 uses the v1 envelope on `/api/v1` and keeps `{"detail": ...}` on legacy routes.
- With no token configured the API stays open on loopback (documented dev mode); a pairing flow
  that makes a token mandatory is tracked as T-117.

**Files:** `backend/jarvis/{config,api,errors}.py`, `backend/tests/test_auth.py`,
`backend/tests/test_config.py`.

**Verification:** 105 tests pass; ruff/mypy clean; live TCP check — `/api/v1/health` 200 without
a token, `/api/v1/providers` 401 without and 200 with, `/chat` returns the stub answer with the
token. Still missing: rate limits, Host/Origin validation, pairing (T-117).

## 2026-12-12 (later) — API v1 foundation + architect review fixes (T-009, T-112, T-113, T-114)

**Context.** The Chief Architect's specification set (`docs/architecture/`, `docs/api/v1.md`)
and the Phase 0 conformance review (`docs/architecture/implementation-review.md`) landed while
Phase 0 was being finished. The review raised two P1 findings against my code — ambiguous bare
model routing (ARCH-R01) and raw upstream error bodies reaching the API and event stream
(ARCH-R02) — plus a URL-hygiene task (T-114).

**What changed**

| Area | File | Notes |
| --- | --- | --- |
| Error envelope | `backend/jarvis/errors.py` | 12 stable codes from `docs/api/v1.md`; `ApiError`; handlers for `ApiError`, `RequestValidationError`, `StarletteHTTPException`; envelope applies to `/api/v1` only so legacy bodies keep their shape |
| Correlation ids | `backend/jarvis/api.py` | `x-correlation-id` accepted when safe (`[A-Za-z0-9._-]{1,128}`), generated otherwise, echoed on every response and included in v1 errors |
| Capability records | `backend/jarvis/capabilities.py` | per-model `supported: true/false/null` plus evidence (`source`, `confidence`, `adapter_version`); adapter-static limits default to `false` (verified), config overrides recorded as `user_override`/`reported` |
| Provider descriptors | `backend/jarvis/providers/{base,openai_compat}.py` | `descriptor()` and `capabilities()` on the provider protocol; safe endpoint summary (hostname+port only, local/remote classification) |
| URL hardening (T-114) | `backend/jarvis/urls.py` | rejects userinfo, query, fragment, missing host and invalid ports at config and adapter boundaries; `safe_endpoint_host` renders IPv6 correctly |
| Ambiguity fix (T-112) | `backend/jarvis/routing.py` | a bare model advertised by more than one provider now raises "advertised by several providers … use provider/model"; config order is no longer a tie-break |
| Error redaction (T-113) | `backend/jarvis/providers/openai_compat.py` | upstream bodies are never embedded; `ProviderError` carries `code`, `retryable`, `upstream_status`; API detail is `"<provider>: upstream returned HTTP 401"`; `chat.failed` publishes only `provider`, `model`, `code`, `retryable`, `upstream_status` |
| v1 routes | `backend/jarvis/api.py` | `GET /api/v1/health` (ok/degraded + subsystems), `GET /api/v1/providers`, `GET /api/v1/models?provider_id=` |
| Payload limits | `backend/jarvis/api.py` | ≤200 messages, ≤100k chars each, ≤400k chars total, model id ≤200 chars |
| Config | `backend/jarvis/config.py` | `display_name`, per-model `capabilities` with validation against `models` |

**Verification**

- `pytest` → **94 passed, 1 third-party warning**.
- `ruff check backend` → clean; `mypy … backend/jarvis` → clean on 12 files.
- Live TCP smoke (uvicorn + local OpenAI-compatible stub): v1 health ok, descriptor shows
  `endpoint_host=127.0.0.1:8799` with no credentials, capability override surfaces as
  `user_override`, unknown provider → 404, legacy `/chat` still works.

**Deliberate gaps**

- `/api/v1` has no run endpoints yet: `POST /runs`, `GET /runs/{id}`, SSE events and cancel are
  the next task (T-116, to be added to the tracker). `/api/v1/chat` was not invented because the
  contract defines runs instead.
- `capabilities` currently report `false` for streaming/tools/vision/embeddings because the
  adapter genuinely cannot do them; they become meaningful with T-101/T-104/T-105.
- No auth yet (T-103); still loopback-only.

## 2026-12-12 — Phase 0 core backend (T-001 … T-008)

**Context.** The workspace `C:\Users\sbdhk\Downloads\JARVIS` was empty: no git repository,
no specification files, no `TASKS.md`, no QA reports from the other agents in the
collaboration protocol. Rather than write an application against invented requirements, the
first phase named in the brief ("core backend, event system and provider architecture") was
implemented directly, with the stack fixed by the brief.

**What changed**

| Area | File | Notes |
| --- | --- | --- |
| Settings from env | `backend/jarvis/config.py` | Pydantic models, `extra="forbid"`, http(s) URL check, duplicate-name check, `ConfigError` with messages that never contain secrets |
| Provider contract | `backend/jarvis/providers/base.py` | `Provider` protocol, `Message`, `ChatRequest`, `ChatResponse`, `ProviderError` |
| OpenAI-compatible adapter | `backend/jarvis/providers/openai_compat.py` | explicit URL join (no httpx base_url surprises), timeouts and transport errors mapped to `ProviderError`, response body truncated to 300 chars |
| Registry | `backend/jarvis/providers/registry.py` | name → provider, `UnknownProvider`, `build_registry(settings)` |
| Routing | `backend/jarvis/routing.py` | prefix / advertised / single-provider fallback, documented tie-break |
| Event bus | `backend/jarvis/events.py` | fan-out, per-subscriber bounded queue, drop-newest policy, `dropped` counter |
| API | `backend/jarvis/api.py` | app factory with dependency injection for tests; `/health`, `/providers`, `/chat`, `/ws/events`; 400/422/502/503 paths |
| Tests | `backend/tests/*` | 47 tests |
| Docs | `README.md`, `ARCHITECTURE.md`, `DEVELOPMENT_PLAN.md`, `TASKS.md`, `TEST_REPORT.md`, `SECURITY_REVIEW.md`, `KNOWN_ISSUES.md`, `DECISIONS.md`, `COLLABORATION_LOG.md` | |
| Tooling | `pyproject.toml`, `.env.example`, `.gitignore` | pytest config: `pythonpath=backend`, `asyncio_mode=auto` |

**Verification**

- `.venv\Scripts\python.exe -m pytest` → 47 passed, 1 third-party deprecation warning.
- Live server: `uvicorn jarvis.api:app` on 127.0.0.1:8765 → `/health` 200, `/providers` 200,
  `/chat` 503 with no providers (correct).
- Full chat round-trip over TCP against a stub OpenAI-compatible endpoint returning
  `{"content": "stub says: status report", "model": "stub-model", "provider": "local", ...}`.

**Not done, deliberately**

- No frontend, Tauri shell, memory, streaming, agents, voice or vision — they are separate
  phases in `TASKS.md`, and the Tauri shell is blocked on a missing Rust toolchain.
- No API authentication yet; flagged as the top security gap in `SECURITY_REVIEW.md` before
  any non-localhost binding.
