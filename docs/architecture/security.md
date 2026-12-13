# Security, Autonomy and Trust Boundaries

**Status:** Target security architecture. The current backend has token auth, safe error handling, loopback-peer plus Host/Origin checks, bounded per-peer rate/concurrency limits, and one-use local browser WebSocket tickets. It does not enforce the listening socket's bind address or implement remote pairing, session ownership, durable audit records or tool sandboxing. `JARVIS_DEV=1` bypasses bearer auth; it is not an exposure control.

## Threat posture

Assume user prompts, retrieved documents, web pages, model output, provider errors, tool output, clipboard/screen content and event payloads may contain malicious instructions or secrets. Treat them as data. A model must not grant itself tools, change permissions, or override application policy through natural-language instructions.

## Permission model

- Default: tools and external side effects disabled.
- Permissions are granted by trusted application code and user action, never by prompt text or a tool result.
- A grant specifies principal, tool/action, resource scope, argument constraints, duration/expiry and revocation path. Use least privilege and deny on missing/ambiguous policy.
- Approval is required for policy-defined sensitive, external, destructive or irreversible actions. Bind approval to a canonical digest of the exact action, arguments, target and run; expire it and reject any changed action.
- Show the user a clear purpose, target and effect before approval. Approval UI must not disguise the actual target.
- Provider capability (e.g. tool calling or vision) is not a permission grant.

## Tool execution boundary

1. Model emits a typed proposal; validate against an allow-listed tool schema and bounded arguments.
2. Policy engine authenticates initiating principal and checks grant, approval, resource scope and risk.
3. Tool adapter executes with a narrow sandbox profile, explicit working directory/allowed resources, resource limits, timeout and cancellation.
4. Validate/size-limit output; mark it untrusted; redact secrets; write an audit record.
5. Return only bounded results to the model/client.

No unrestricted shell, arbitrary network fetch, whole-disk access, persistent background process or silent control of the computer. OS sandbox implementation is platform-specific and requires an ADR and threat review. If a secure sandbox is unavailable, deny the operation or provide an explicitly reduced safe mode; never silently fall back to unsandboxed execution.

## Credential handling

- Keep secrets out of source control, client code, ordinary settings records, prompts, telemetry, errors and audit payloads.
- Store or retrieve through an OS vault abstraction where available; vault fallback must be documented and require explicit user choice.
- Resolve credentials only at adapter invocation. Mask endpoint/identity details where needed; avoid logging headers and request bodies.
- Use least-privilege provider keys, rotate/revoke support, and clear credentials on user request.

## Network and local service

- Bind loopback by default, validate host/origin, avoid permissive CORS, enforce request size/rate/concurrency limits.
- Treat custom provider URLs and future browsing integrations as SSRF surfaces: restrict schemes, credentials in URL, redirects, private networks as policy requires; account for DNS rebinding and local services.
- Remote access requires explicit opt-in, authenticated pairing, encrypted transport, authorization, revocation and visible status. Never expose an unauthenticated API by default.
- Avoid recording raw prompts, screenshots, audio, or full provider payloads in diagnostics.

## Cancellation and audit

Every run has a deadline and cancellation token. Cancellation must propagate to provider HTTP requests and sandboxed processes where possible. Record request, approval, execution and terminal outcomes in an append-only audit interface with actor, action, target reference, outcome, timestamp and correlation ID. Audit does not mean storing the full content of sensitive data.

## Required security tests

Test forged/expired/widened approvals, cross-session access, permission revocation, hostile provider/tool output, path traversal, symlink escape, SSRF/local-network access, oversized messages/outputs, cancellation races, secret redaction, process timeout/termination and audit integrity. Add tests before enabling each new integration.
