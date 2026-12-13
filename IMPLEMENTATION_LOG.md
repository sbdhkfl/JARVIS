# Implementation log

Newest first. Every entry: what changed, why, files, verification.

## 2026-12-13 (ARCH) — CI portability fixes, Phase 1 order decision, Tauri deferred

**Changes.**

- **CI failures fixed before the first push (T-115).** Reading `test_phase1_adversarial.py` showed
  it could not pass on the declared matrix: `from tests.conftest import FakeProvider` raises
  `ModuleNotFoundError` because `conftest.py` is never a submodule (23 of 24 tests); `test_emoji…`
  put astral emoji directly in source (raw surrogates → `UnicodeEncodeError` at the HTTP boundary);
  and the Hypothesis-optional fallback could not pass, because without Hypothesis two property
  tests keep their signatures and the "unwrapped" stubs run them with zero arguments. A python
  probe over the router's case space also showed the Hypothesis branch would fail on CI's Ubuntu
  legs where Hypothesis *is* installed (ADR-003 rejects ambiguous bare models before capability
  filtering, and 3-provider unadvertised models raise `RouterError`). The property tests now assert
  the safety property (never route to a provider lacking a required capability; ambiguous names are
  rejected; qualified names are still capability-checked). `whitelist_categories` (removed in
  current Hypothesis) is selected by feature detection.
- `pyproject.toml`: dev extra gains `hypothesis>=6`; `pythonpath` gains `backend/tests` so the
  optional branch can import `conftest`; workflow runs `pytest -p no:cacheprovider`.
- `config.py`: version shim for Pydantic `validate_by_name` (see ADR-013 "Open for review").
- **ADR-013** records the Phase 1 order **T-102 → T-101 → T-104**, the T-104 constraints
  (`httpx` only, no vendor SDKs, evidence-based capabilities) and open items.

**Files.** `backend/tests/test_phase1_adversarial.py`, `backend/tests/test_config.py`,
`backend/jarvis/config.py`, `pyproject.toml`, `.github/workflows/ci.yml`, `DECISIONS.md`, `TASKS.md`,
`DEVELOPMENT_PLAN.md`, `docs/decisions/ADR-013-phase1-work-order.md`, `COLLABORATION_LOG.md`.

**Follow-up, same day — a real defect found by reading the CI property test.** `ModelRouter` had no
capability filter: with two providers advertising `shared`, a request requiring `streaming` failed
even when exactly one provider supported it, although the QA contracts and the property test
assumed the filter. Cause: ADR-003 rejects ambiguity *before* capabilities are consulted, and no
adapter has a `true` capability (ADR-008) so the path was never exercised. Fix (ADR-014):
`resolve(..., allow_guess=True)` narrows an ambiguous bare name to the providers that satisfy all
required capabilities; zero or several still raise ambiguity, and `provider/model` stays checked.
Also (ADR-015): `FakeProvider` now reports declared support as `reported` via
`capabilities.test_only_capabilities()`, because no model can be trusted yet; the property tests
were reading a state the product forbids. Files: `routing.py`, `capabilities.py`, `conftest.py`,
`test_routing.py` (+4 tests).

**Verification (Windows, `.venv` Python 3.13.14).** `pytest backend/tests` → **183 passed**, one
third-party Starlette warning. `ruff check backend` clean; `mypy backend/jarvis` clean. Hypothesis is
**not installed** in this `.venv`: installing it is refused by the sandbox (`pip` cannot write its
temp unpack files), so the property tests were exercised only through the no-Hypothesis branch and
the router probe; the Hypothesis branch itself has **not been executed**. No test was run on Linux
or macOS — T-115 stays unproven until the workflow runs on GitHub (no remote is configured and
`gh` is not installed).

## 2026-12-12 — T-117 local request hardening (remote exposure remains open)

**Changes.** Added ASGI middleware that rejects non-loopback peers, non-local/mismatched Host and
Origin values, and duplicate Host/Origin headers. Added bounded per-peer rate and in-flight limits,
with configurable defaults (`JARVIS_RATE_LIMIT_PER_MINUTE=120`,
`JARVIS_MAX_CONCURRENT_REQUESTS=20`). Browser WebSockets now exchange a short-lived, one-use,
peer-bound ticket from bearer-protected `POST /api/v1/ws-ticket`, carried in a subprotocol rather
than a URL. Updated the API/security contract and ADR-011/T-117 decision notes. T-117 stays
in-progress: the middleware cannot enforce Uvicorn's socket bind, remote pairing is not implemented,
and proxy deployment has not been reviewed; do not expose this service beyond loopback.

**Files.** `backend/jarvis/security.py`, `backend/jarvis/api.py`, `backend/jarvis/config.py`,
`backend/tests/test_security.py`, `backend/tests/test_config.py`, `TASKS.md`, `DECISIONS.md`,
`README.md`, `SECURITY_REVIEW.md`, `TEST_REPORT.md`, `docs/api/v1.md`,
`docs/architecture/security.md`, `docs/qa/TEST_REPORT.md`.

**Verification.** `.venv/Scripts/python.exe -m pytest backend/tests` → **178 passed**, one
third-party Starlette/httpx deprecation warning. New security tests cover ASGI duplicate headers,
loopback/Host/Origin rejection, configured rate limiting, ticket peer binding, expiry, one-use
consumption, and the browser handshake. `ruff check backend` clean; `mypy backend/jarvis` clean on
15 source files; `git diff --check` exits 0 (Git reports existing LF/CRLF conversion warnings).
No real network/proxy deployment, OS bind enforcement, remote pairing, or cross-platform CI is
claimed.

## 2026-12-12 (Architect review follow-up) — fail closed on unsupported session IDs

**Findings and changes.** The run request accepted `session_id` but the run store had no session owner
or authorization model. Non-null values now return a validation error until ownership checks exist;
`docs/api/v1.md`, `TASKS.md`, `KNOWN_ISSUES.md` and the security review distinguish the target
contract from this first-slice behavior. Corrected the dev-mode wording: `JARVIS_DEV=1` bypasses
authentication but does not enforce loopback binding. The defensive provider-exception boundary is
intentionally broad so arbitrary adapters cannot leave runs stuck; Ruff is suppressed only at that
boundary with the rationale in code.

**Verification.** `.venv/Scripts/python.exe -m pytest` → **162 passed**, one third-party warning;
`ruff check backend` clean; `mypy` clean on 14 source files. Hypothesis is absent from the dev
environment and dependency list, so its two conditional property tests are not collected. No GitHub
Actions run or cross-platform result is claimed (T-115 remains open).

## 2026-12-12 (latest, Lead Engineer) — T-105 capability routing, T-116 runs API, mandatory auth

**Context.** ARCH's final sync set the order T-105 → T-116 → T-117: capability-gated routing first
because a run needs a model choice, then the runs API with a mandatory `Idempotency-Key` and
in-memory state, then the token policy. All three landed in one slice.

**What changed**

| Area | File | Notes |
| --- | --- | --- |
| Capability routing (T-105) | `backend/jarvis/routing.py` | `ModelRouter.resolve(model, required=…)` raises `CapabilityError(code)` — `capability_unknown` for a name the adapter does not know, `capability_unsupported` for `False`/`None` (fail closed); no separate check duplicated in the API |
| Runs API (T-116) | `backend/jarvis/runs.py`, `backend/jarvis/api.py`, `backend/jarvis/limits.py` | `Run`/`RunStore` with immutable terminal states; `POST /api/v1/runs` (202, `Location`, `idempotent-replay`), `GET /runs/{id}`, SSE `GET /runs/{id}/events` with versioned envelopes + keepalives, idempotent `POST /runs/{id}/cancel`; shared payload limits moved to `limits.py` |
| Run safety | `backend/jarvis/api.py` | `Idempotency-Key` required (8–128 `[A-Za-z0-9._~-]`); same key + different body → `409`; `tool_policy` accepts only `disabled`; capability check happens before the provider call |
| Mandatory auth (T-117 part 1) | `backend/jarvis/config.py` | `Settings.dev_mode`; `load_settings()` requires `JARVIS_CLIENT_TOKEN` unless `JARVIS_DEV=1`; token remains ≥32 chars, constant-time compared, never echoed; ADR-011 updated |
| Tests | `backend/tests/{conftest,test_runs,test_routing,test_config}.py` | FakeProvider gains `delay`, `error_code` and `capability_overrides`; runs, capability and token-policy coverage; `conftest.py` sets `JARVIS_DEV=1` before app import |

**Verification**

- `pytest` → **136 passed**, 1 third-party warning (no skips/xfails).
- `ruff check backend` → clean; `mypy` → clean, 14 source files.
- Live TCP smoke against a local OpenAI-compatible stub: `POST /runs` → 202 queued, poll →
  succeeded with content, SSE shows `run.started` + `run.completed`, same-key replay returns the
  same id with `idempotent-replay: true`, unauth `GET /runs/{id}` → 401.
- Direct config check: `load_settings({})` raises a safe `ConfigError`; `JARVIS_DEV=1` starts
  tokenless.

**Deliberate gaps**

- Runs are in-memory and unbounded (K-18); SSE has no `Last-Event-ID` replay (K-19). T-102 owns
  persistence.
- Host/Origin validation, rate limits and pairing are still T-117; bots and browsers should stay
  on loopback until then.

## 2026-12-12 — T-118 config-error redaction, `/chat` boundary, CI repair, packaging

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

- At the time of this entry: Runs API (T-116) was absent and auth was opt-in. Both changed in the
  next entry; the limitations were documented while they existed, not hidden.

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
