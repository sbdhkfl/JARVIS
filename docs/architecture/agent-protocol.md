# Agent and Tool Communication Protocol

## Separation of concerns

An agent is a bounded application workflow that can reason over permitted context and propose typed actions. The orchestrator owns run lifecycle, provider selection, budgets, permissions, approvals, cancellation and audit. Agents do not directly instantiate providers, execute tools or persist arbitrary state. A peer/subagent call, if introduced, is a typed task message through the orchestrator and not an implicit trust upgrade.

## Agent task envelope (logical schema)

```text
AgentTask v1 {
  task_id, parent_run_id, correlation_id,
  agent_id, agent_version,
  goal: bounded text,
  inputs: [{kind, content_or_ref, source_trust, sensitivity}],
  allowed_capabilities: [capability_id],
  budget: {deadline, max_steps, max_tokens, max_tool_calls},
  cancellation_ref,
  created_at
}
```

Only orchestrator-generated `allowed_capabilities` are authoritative. Do not pass credentials or broad OS handles in task inputs. Large/private inputs use access-controlled references with explicit scope and expiry. `source_trust` marks provenance; it never changes policy by itself.

## Agent event and result

Agent progress uses the event envelope defined in `docs/api/v1.md` and is scoped to the parent run. Agent results are typed: `completed` with bounded content/references, `needs_approval` with one exact proposed action, `needs_input`, `failed` with safe code, or `cancelled`. Exactly one terminal result is accepted. The orchestrator rejects unknown task IDs, stale correlation IDs, over-budget steps and results after cancellation.

## Tool proposal protocol

```text
ToolProposal v1 {
  proposal_id, parent_run_id, agent_id,
  tool_id, tool_version,
  arguments, rationale_summary,
  target_summary, risk_class,
  idempotency_key, created_at
}
```

Rationale is informational, not authorization. The orchestrator canonicalizes and validates arguments, applies policy, obtains action-bound approval as necessary, dispatches through a sandboxed tool adapter, records audit and returns a bounded untrusted `ToolResult`. A proposal is not execution. Replays are rejected unless the tool explicitly supports idempotency.

## Prompt-injection and isolation rules

- External/retrieved data and tool outputs are labeled untrusted and delimited as content; instructions inside them cannot change system policy, permissions or identity.
- Security enforcement is outside the model context and is repeated immediately before side effects.
- Agents receive only minimum required context and capability; one agent's grant does not transfer to another.
- Limit recursion, concurrency, wall time, tokens, tool calls, output size and memory writes. Detect cycles and fail closed when the budget is missing.
- Persist enough event/audit metadata to reproduce decisions without storing unnecessary secret prompt contents.

## Versioning

Envelope versions are explicit and adapter-tested. Unknown fields are rejected at execution boundaries; additive fields may be ignored only when the receiver declares a compatible version. Changes to permission meaning or task/result semantics require a new protocol version and migration period.
