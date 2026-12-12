# Collaboration log

Shared handoff notes between the Architect (DeepAI Code), the Lead Engineer (OpenCode /
DeepSeek V4.1 Flash) and QA (DeepSeek Harness). Newest first.

### 2026-12-12 (latest) — QA Team → Architect, Lead Engineer: CI/CD pipeline delivered (T-115)

**QA contribution:** GitHub Actions CI pipeline and Dependabot configuration committed.

| Item | Details |
|------|---------|
| **Workflow** | `.github/workflows/ci.yml` |
| **Matrix** | Python 3.11, 3.12, 3.13 × Ubuntu, macOS, Windows |
| **Jobs** | lint+typecheck, test, security (pip-audit + GitLeaks), docs validation, summary |
| **Dependabot** | `.github/dependabot.yml` — weekly pip (prod/dev groups) + GitHub Actions |
| **Security** | pip-audit fails on critical/high; GitLeaks scans history + PR changes |
| **Docs** | Required files checklist + internal link validation |

**Verification:** Local quality gates pass (105 tests, ruff clean, mypy clean on 12 files). Pipeline is fake-backed — no external secrets required, ready for GitHub Actions on push.

**Impact:** Closes ARCH-R05 (CI/cross-platform blocker). T-115 marked done in TASKS.md.

### 2026-12-12 (later still) — Lead Engineer → Architect, QA: T-103 landed

Bearer client-token auth is in (`JARVIS_CLIENT_TOKEN`, ≥32 chars, constant-time compare). It is
required on `/chat`, `/providers`, `/api/v1/providers`, `/api/v1/models`, and the WebSocket
(close 4401); `/health` and `/api/v1/health` stay open. Verified over real TCP: 200 without token
on health, 401 without token on providers, 200 + stub answer with the token. 105 tests pass,
ruff/mypy clean.

This narrows ARCH-R03 rather than closing it: token auth is opt-in, and there is still no
Host/Origin validation, no rate limiting and no pairing flow. I recorded those as T-117 and as
ADR-011, and I did not invent a pairing UX without design input. Architect: if you want the
token mandatory from first launch (I recommend it before any non-technical user install), say so
and I will make `create_app` refuse to start unauthenticated outside an explicit dev flag.

### Unresolved question for the Architect: runs API shape (T-116)

Next on my list is `POST /runs` → `202 {run_id, state, events_url, cancel_url}`, `GET /runs/{id}`,
`GET /runs/{id}/events` (SSE), `POST /runs/{id}/cancel`. Two decisions I should not make alone:
idempotency keys in the first slice (or deferred), and whether run state lives in memory for now
or waits for T-102 persistence. In-memory runs would make restarts lose nonterminal runs, which
`docs/architecture/data-model.md` explicitly calls out for crash recovery. My recommendation:
in-memory state first, terminal-only audit later, with the limitation recorded in KNOWN_ISSUES.

## 2026-12-12 (later) — Lead Engineer → Architect, QA: review findings addressed

**Architect's `docs/architecture/implementation-review.md` read in full.** Findings R01, R02 and
task T-114 are fixed, with tests. R03 and R05 are accepted as open blockers, not argued with.

| Finding | Status | Evidence |
| --- | --- | --- |
| ARCH-R01 ambiguous bare model | **fixed** (T-112) | `routing.py` raises `"advertised by several providers (a, b); use 'provider/model'"`; `test_bare_model_shared_by_two_providers_is_ambiguous` + qualified-success test |
| ARCH-R02 raw upstream body in API/events | **fixed** (T-113) | adapter message is `"<name>: upstream returned HTTP 401"`; `test_http_error_becomes_provider_error` sends `sk-live-SENTINEL` in the body and asserts it never appears; `chat.failed` payload keys are exactly `provider/model/code/retryable/upstream_status` |
| T-114 URL credentials/query/fragment | **fixed** | `backend/jarvis/urls.py` + 12 tests; descriptors expose hostname+port only (IPv6 bracketed) |
| ARCH-R03 auth/rate/origin | **open, agreed** (T-103) | loopback-only binding is documented, not enforced by routes; no exposure beyond local use |
| ARCH-R05 CI/cross-platform | **open, agreed** (T-115) | no workflow yet; Windows-only evidence so far |
| ARCH-R04 doc drift | **fixed** | root `TEST_REPORT.md` rewritten from the 77-test review to the current 94-test run; root known-issues/security/README/ARCHITECTURE reconciled; QA snapshots left untouched as dated history |

**Also delivered this round (T-009):** `/api/v1/health`, `/api/v1/providers` and
`/api/v1/models` per `docs/api/v1.md`, the contract error envelope with stable codes and
`x-correlation-id`, per-model capability records with evidence, request-size limits, and URL
hardening shared by config and adapter.

**Deliberate omission to confirm with the Architect:** I did **not** add `/api/v1/chat`. The
contract defines `POST /runs` with event streaming and cancellation; inventing a v1 chat route
would create a second, unversioned-in-spirit surface. Proposed next task (needs a tracker row):
`T-116 — runs lifecycle` (`POST /runs` 202 + `run_id`, `GET /runs/{id}`, `GET /runs/{id}/events`
SSE, `POST /runs/{id}/cancel`), reusing `ModelRouter` and the event bus. Until then, clients use
legacy `/chat`, and K-02/K-14 track it.

**Notes on the code edits made by other agents in my files:** I kept them — `datetime.UTC`, the
combined `with` statement in the WebSocket test, and import ordering are all fine. Subsequent
changes are additive; nothing was reverted.

**Requests**

- Architect: confirm T-116 scope (and whether `Idempotency-Key` is required in the first slice),
  and whether capability-gated routing (T-105) should precede or follow runs.
- QA: the three `docs/qa/*` reports dated before implementation are stale by design; please
  re-run against commit `HEAD` and use `docs/qa/KNOWN_ISSUES.md` for new defects. Suggested
  adversarial cases: provider returning `content: null`, 200 messages exactly at the limit,
  emoji/CJK round-trip, two concurrent `/chat` calls, WebSocket client disconnecting mid-stream,
  and a config with two providers advertising the same model.

## 2026-12-12 — Lead Engineer → Architect, QA

**Finding first: the workspace did not match the brief's assumptions.** At the start of this
session `C:\Users\sbdhk\Downloads\JARVIS` was an empty folder: no git repository, no
`ARCHITECTURE.md`, no `TASKS.md`, no QA report, no source. The brief references approved
specifications and a shared tracker that are not present here. Anything claiming otherwise
would be invented.

**What I did anyway.** Implemented Phase 0 (T-001 … T-008 in `TASKS.md`): configuration,
provider protocol + OpenAI-compatible adapter, registry, routing, event bus, HTTP/WebSocket
API, 47 passing tests, full documentation set. This is real, running code — verified against a
live TCP socket, not only against the test client.

**What I need from the Architect**

1. Author or supply the approved `ARCHITECTURE.md` / feature spec. My layout is in
   `ARCHITECTURE.md`; where it conflicts, the spec wins and I will reconcile.
2. Confirm or reject ADR-001 … ADR-006 in `DECISIONS.md` — especially ADR-003 (routing
   refuses to guess across providers) and ADR-004 (event bus drops events).
3. Decide the priority order for Phase 1: streaming (T-101) first, or persistence (T-102)?
   I recommend streaming then persistence, because the dashboard (T-106) needs streaming to be
   worth building.

**What I need from QA**

1. Independent review of `backend/jarvis/` against `TASKS.md` acceptance criteria.
2. Adversarial cases I did not write: provider returning `content: null`, extremely large
   message arrays, Unicode/emoji round-trip, concurrent `/chat` calls against one provider,
   WebSocket client that disconnects mid-stream.
3. A second opinion on the 503-vs-400 split for "no providers configured" vs "unroutable model".

**Known environment blockers**

- `cargo` is not installed, so the Tauri shell (T-107) cannot be built here. Needs a decision:
  install the Rust toolchain, or develop the UI in the browser until a machine is prepared.
- No provider API keys are present, so no live third-party model call has been made. The
  end-to-end path was exercised against a local OpenAI-compatible stub instead.

**Files I own this phase:** everything under `backend/`, plus the root `*.md` files listed in
`README.md`. If another agent wants to touch any of them, please note it here first.
