# Logical Data Model and Persistence Requirements

**Status:** Target logical schema. This document specifies *requirements*, not the shipped schema. The backend now implements a first durable slice of these entities (runs, run events, conversations, messages) in local SQLite — see `DECISIONS.md` ADR-017 and `backend/jarvis/storage.py` for the actual schema, ordered migrations and retention. `facts`, attachments and credentials-as-records are still unimplemented, nothing is encrypted at rest yet, and non-null `session_id` is rejected until owner identity and authorization exist.

## Storage principles

- Data is local-first, scoped to an installation/user, and encrypted at rest where the selected platform/storage layer supports it.
- Provider credentials are never stored as ordinary application records; store only opaque credential references.
- Every durable record has a stable ID, schema version, created/updated UTC timestamps, and explicit retention/deletion behavior.
- Store attachments as managed blobs or external references with size, media type, hash and access policy; do not inline large binary data in event logs.
- Backups, export, deletion and schema migration are first-class behaviors. Sensitive data is excluded from routine diagnostics.

## Entities

| Entity | Key fields | Notes |
|---|---|---|
| `ProviderConnection` | `provider_id`, adapter type/version, endpoint kind/URL, credential reference, status | Endpoint may be sensitive; safe API response omits credentials and masks private config. |
| `ModelDescriptor` | `provider_id`, `model_id`, display name, metadata, `capability_set_id` | IDs are provider-scoped; refresh time and source recorded. |
| `CapabilityEvidence` | model key, capability name/value (`true/false/unknown`), constraints, source, observed time, confidence | Preserve provenance; no global vendor assertion. |
| `Session` | `session_id`, owner, title/metadata, created/updated, retention state | Ownership is checked for every request. |
| `Message` | `message_id`, session, sequence, role, typed content refs, provider/model metadata, timestamps | Preserve user/assistant/tool distinction; untrusted content source is tagged. |
| `Run` | `run_id`, session, operation, state, correlation ID, selected provider/model, budget, start/end, safe error code | Terminal states immutable; supports cancellation and recovery. |
| `RunEvent` | event ID, run ID, schema version, sequence/time, type, sanitized data | Progress retention may be bounded; security audit is separate and durable. |
| `ToolDefinition` | tool ID/version, input schema, risk class, sandbox profile, capability requirements | Definition is code-controlled; model may propose but not mutate tool policy. |
| `PermissionGrant` | grant ID, owner, tool/action scope, resource/argument constraints, expiry, revocation | Deny by default; explicit user action; no blanket implicit admin grant. |
| `Approval` | approval ID, run, exact action digest/summary, requester, expiry, decision/time, approver | Approval cannot be reused for changed arguments, another target or another run. |
| `AuditRecord` | event ID, actor, action, resource reference, outcome, time, correlation ID, integrity metadata | Append-only logical behavior; secrets and unnecessary prompt text excluded. |
| `MemoryItem` | memory ID, source/provenance, content or protected reference, sensitivity, scope, retention, consent state | Explicitly opt-in and user-editable/deletable; retrieval respects session/user scope. |
| `EmbeddingRecord` | memory/document key, model/provider, dimension, vector reference, source/version | Embedding is derived sensitive data; record model/version and delete with source. |

## Relationships and invariants

- A session owns an ordered message timeline and zero or more runs.
- A run belongs to one authenticated owner/session and has a generated correlation ID; provider/model may be unresolved at creation but immutable after selection.
- A tool proposal references a run and exact normalized argument digest. Approval, grant and sandbox checks are all required independently when policy calls for them.
- Memory references its source, scope and retention policy; derived embeddings are removed when the source is removed or consent is withdrawn.
- Audit records must not be rewritten by ordinary application flows. User data deletion/export must define how audit integrity and legal retention requirements interact without silently retaining content.

## Migrations and retention

Use ordered, idempotently recorded schema migrations with backup/restore tests. On incompatible migration failure, fail safely and preserve a recoverable copy rather than discarding user data. Define per-record retention defaults before persistence implementation; give the user export and deletion controls. Define crash recovery for nonterminal runs; never auto-replay side effects after restart without idempotency and policy checks.
