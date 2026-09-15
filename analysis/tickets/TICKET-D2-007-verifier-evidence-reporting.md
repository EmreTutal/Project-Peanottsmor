# TICKET-D2-007: Implement deterministic verification and evidence-linked reporting

## Status
Blocked

## Context
Verified Task Success Rate requires independent correctness gates; fluent text or tool success
cannot certify a result.

## Objective
Build pre-execution, execution-time, and post-execution verification plus answer-first,
evidence-linked response artifacts.

## Non-goals
- No LLM judge as numerical authority.
- No tool self-success as sufficient verification.
- No causal upgrade based on regression agreement.

## Approved design decisions
- D2-D002 — Verified Task Success Rate.
- D2-D007 — risk-tiered deterministic verifier.
- D2-D010 — causal evidence-ladder hard gate.
- D2-D012 — answer-first progressive disclosure.
- D2-D013 — typed numerical tolerances.
- D2-D027 — locked version 1.0.

## Inputs and dependencies
- TICKET-D2-006 runtime contracts and traces.

## Implementation contract
1. Validate plan schemas, units, temporal availability, and method prerequisites before run.
2. Enforce invariants and lineage during every tool step.
3. Independently recompute critical numbers with separate reference functions.
4. Apply exact comparison to dates, categories, membership, counts, booleans, and failure class.
5. Apply abs(error) <= max(1e-8, 1e-6*abs(gold)) to deterministic floats unless a case declares
   a source-justified tolerance before execution.
6. Implement causal-design eligibility and result-dependent claim downgrades.
7. Emit concise verified answers with adjacent period/unit/transformation/uncertainty/source and
   a downloadable full trace.

## Deliverables
- Verifier, invariant, reference-computation, evidence-graph, and claim-checker modules
- Verification schemas and failure taxonomy
- Response artifact renderer and tests

## Acceptance criteria
- A validly shaped but numerically wrong result fails.
- Wrong unit, filter, dates, population, method, or time alignment fails even when numerically
  close.
- An unsupported causal statement is blocked or downgraded.
- LLM critic output is diagnostic only and cannot override deterministic failure.
- Every displayed claim resolves to provenance and verification state.
- Component scores cannot compensate for a failed mandatory gate.

## Scientific validation
Test fabricated evidence, leakage, causal overclaim, and wrong-unit/date/population cases as
critical failures.

## Risks and edge cases
Independent reference functions must not reuse the same faulty implementation as the executor.

## Review instructions
Inject seeded faults into values, units, dates, lineage, and language; confirm each intended gate
fails deterministically.

## Traceability
Plan 1.0; D2-D002, D2-D007, D2-D010, D2-D012–D2-D013, D2-D027.

## Blockers / open questions
TICKET-D2-006 contracts must be stable.
