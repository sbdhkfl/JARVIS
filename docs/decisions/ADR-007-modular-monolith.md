# ADR-007: Begin with a Modular Monolith

- **Status:** Accepted
- **Date:** 2026-12-12
- **Decision owner:** Chief Architect
- **Team review:** Requested; implementation must preserve module boundaries.

## Context

JARVIS needs local-first deployment across desktop platforms, replaceable AI integrations, a growing set of application capabilities, and independent testability. The current folder contains a small Python backend scaffold but no deployment, workload, or team-scale evidence that justifies distributed services.

## Decision

Begin with one backend process organized into explicit transport, application/domain, provider/tool/platform adapter and persistence modules. Use stable internal ports and contracts so providers and platform integrations remain replaceable. Keep client applications separate from backend policy and secrets. Split a module into another process only when a concrete deployment, isolation, reliability or scaling requirement is demonstrated.

## Consequences

**Benefits:** lower local deployment complexity; fewer network/security surfaces; simpler end-to-end testing; provider adapters can be replaced independently; domain logic is testable without OS/vendor services.

**Costs/risks:** a single process can become coupled without dependency rules; long-running/blocked work can affect the app if not isolated; OS sandboxing and UI remain platform-specific. Enforce module boundaries, bounded concurrency, cancellation and worker isolation, and review dependency direction in tests/PRs.

## Alternatives considered

- Microservices from the outset: rejected because no independent scaling or operational boundary is demonstrated, while service management and local security costs are high.
- Single unstructured application module: rejected because it entangles providers, policy, clients and platform access and undermines replaceability/testability.

## Revisit when

A module needs independent privilege isolation, separate lifecycle or independent release/scaling; local-only deployment becomes insufficient; or concrete profiling shows process-level contention that cannot be solved within the modular monolith. Any split must retain local-first behavior and explicit authenticated interfaces.
