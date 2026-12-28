# System Architecture and Module Boundaries

## 1. Deployment and trust model

Initial product shape: a local JARVIS backend process, started by the desktop client or by the user, with local desktop/web clients connecting through a versioned API. The backend owns provider credentials, local data, permission enforcement, run orchestration and audit. A web client may be local or separately hosted; hosted deployment is not automatically trusted to access local resources. Remote access is disabled by default and must use an explicit authenticated/encrypted pairing design.

Do not assume localhost is a complete security boundary: a local browser page may attempt requests to a local service. The server must validate origin/host and use an explicit pairing or per-install client token for privileged routes; browser cookie/CSRF rules must be part of the API implementation.

## 2. Logical modules

| Module | Owns | Must not own |
|---|---|---|
| API/transport | Request validation, API versioning, auth, rate limits, DTO mapping, streaming transport | Provider-specific protocol, business policy, direct tool execution |
| Application/use cases | Chat/run lifecycle, model selection, permission/approval orchestration, cancellation, event coordination | Vendor payload details, UI state, storage-engine SQL |
| Domain | Conversation/run/permission/capability values and invariants | Framework imports, network/file/process side effects |
| Provider ports/adapters | Normalized request/response/stream; vendor discovery and translation; error mapping | Tool authorization, conversation persistence policy, credential revelation |
| Tool runtime | Typed tool registry, schemas, permission checks, sandbox invocation, cancellation and result limits | Arbitrary user-computer access or policy decisions delegated to model text |
| Persistence ports/adapters | Versioned records, migrations, transaction boundaries, backup/export/delete | Provider credentials in plain records; hidden implicit retention |
| Event/audit | Correlation and typed event delivery; durable audit for security-relevant actions | Treating transient websocket delivery as the audit source of truth |
| Client(s) | Accessible UI, user consent/approval, status, API consumption | API keys, authoritative permission checks, direct provider access |
| Platform integration | OS vault, sandbox/process lifecycle, device and notification APIs behind ports | Cross-platform assumptions in domain logic |

Dependency direction: transport and adapters depend inward on application/domain contracts; domain does not import frameworks, adapters or clients. Introduce a new module only where it has a clear contract and independent tests.

## 3. Core execution flow

1. Client submits a versioned request with an idempotency key where a duplicate side effect is possible.
2. API authenticates/authorizes the client, validates size and schema, creates a `run_id` and `correlation_id`, then calls an application use case.
3. The use case resolves a provider/model, checks required capability metadata, and starts work under a cancellation token and time/resource budget.
4. Any requested tool call is treated as an untrusted proposal. A central policy engine checks tool identity, exact arguments, user grant, risk and approval requirements before dispatch to a sandboxed adapter.
5. State transitions and security-relevant side effects are written to the audit/persistence port before success is reported. Progress events are transport-independent.
6. The API streams events or returns status; client disconnect is not automatically interpreted as user cancellation unless the contract says so. Explicit cancel is authoritative and propagated to provider/tool tasks.
7. Terminal state is one of `succeeded`, `failed`, `cancelled`, `timed_out`, or `rejected`, with sanitized error metadata.

## 4. Concurrency, failure and resources

Use asynchronous I/O for network and stream paths; isolate blocking native/model/process work in controlled workers. Bound input size, response size, concurrent runs, event queues and tool output. Apply per-provider timeout, retry only when safe/idempotent, and backoff/rate-limit policy. Never retry a non-idempotent tool action without an idempotency contract. Cancellation must propagate through task cancellation, HTTP stream closure and subprocess termination where supported.

The existing `EventBus` is process-local, non-durable and drops newest on queue overflow; it is suitable only for best-effort progress events. Audits, approval outcomes and durable run transitions cannot rely on it.

## 5. Interfaces and evolution

- Public API routes are under `/api/v1`; DTOs, event schemas and persisted schema versions evolve independently but compatibly.
- Provider and tool interfaces are internal versioned contracts and have adapter conformance tests.
- Additive optional fields are preferred; behavior changes require migration/deprecation notes. Unknown fields are rejected at trust boundaries unless a specific extension point permits them.
- Use stable IDs, UTC timestamps, normalized error codes, correlation IDs and explicit capability values.
- See [`../api/v1.md`](../api/v1.md), [`mark-vii.md`](mark-vii.md) (implementation deep dive for v2.0.0), [`provider-contract.md`](provider-contract.md), [`data-model.md`](data-model.md), [`security.md`](security.md), [`agent-protocol.md`](agent-protocol.md), and the evidence-based [`implementation-review.md`](implementation-review.md). The modular-monolith decision is recorded in [`../decisions/ADR-007-modular-monolith.md`](../decisions/ADR-007-modular-monolith.md).

### 5.1 Mark VII implementation map (v2.0.0)

| Module | Responsibility |
|---|---|
| `assistant.py` | Agentic chat orchestrator: context assembly (memory + RAG), streaming, tool loop, approvals, cancellation, persistence |
| `tools.py` | Tool registry + 11 tools with JSON-schema arguments, risk tiers and guards |
| `agents.py` | Built-in specialists + custom agent registry |
| `knowledge.py` | Tokenizer, paragraph-aware chunker, BM25 ranker |
| `automation.py` | Scheduled automations (`once` / `interval` / `daily`) and background scheduler |
| `export.py` | Markdown / JSON exports of conversations and workspace data |
| `storage.py` | SQLite schema v2 (memories, knowledge, custom agents, tasks, message metadata) |
| `web/index.html` | Self-contained Mark VII cockpit (Command Center, Conversations, Agents, Knowledge, Memory, Automations, Artifacts, Settings) |

Details, data flow and security controls: [`mark-vii.md`](mark-vii.md).

## 6. Cross-platform requirements

Keep core APIs independent of OS APIs. Platform-specific credential vault, sandbox, audio devices, screen capture and notifications are adapters with runtime capability checks. Document and test behavior separately on Windows, macOS and Linux; a fallback must not silently weaken security. Web and planned mobile clients are API consumers, not privileged authorities.
