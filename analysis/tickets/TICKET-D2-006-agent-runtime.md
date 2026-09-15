# TICKET-D2-006: Build the typed global analysis runtime

## Status
Ready

## Context
The product must generalize across unseen tabular datasets rather than hard-code the housing
workflow.

## Objective
Implement a provider-agnostic typed planner, controlled state graph, immutable dataset handles,
guarded universal tools, and bounded recovery/timeout behavior.

## Non-goals
- No domain-specific housing pipeline as the product core.
- No unrestricted Python default path, unbounded ReAct loop, or multi-model router.
- No third-party LLM API dependency.

## Approved design decisions
- D2-D001 — global cross-dataset objective.
- D2-D003 — typed plan and controlled state graph.
- D2-D006 — guarded universal tool interface and restricted fallback.
- D2-D009 — bounded recovery and fail-closed behavior.
- D2-D011 — 60/150 second targets, 180-second cap, four LLM calls, ten tool steps.
- D2-D027 — locked version 1.0.

## Inputs and dependencies
- Existing contracts and orchestration modules under src/peanottsmor/.
- Kloudeks-compatible model adapter interface; exact model is not needed for the mock runtime.

## Implementation contract
1. Define typed plan-step, dataset-handle, operation-result, error, recovery, and trace schemas.
2. Implement state transitions for ingest, inspect, plan, validate, execute, verify, report,
   partial, and abstain.
3. Implement dataset-independent inspect/filter/aggregate/join/transform/statistics/time-series
   primitives over immutable handles.
4. Guard restricted Python fallback with policy checks and identical result validators.
5. Enforce one transient retry, one schema-constrained replan, two total recovery actions, and
   global time/call/step budgets.
6. Emit deterministic execution traces and typed partial/abstaining results.

## Deliverables
- Runtime modules under src/peanottsmor/orchestration/, tools/, and contracts/
- Unit and integration tests with mock model/tool adapters
- Updated architecture and tool-contract documentation

## Acceptance criteria
- Invalid plans cannot execute; handles are immutable and lineage-preserving.
- Deterministic/scientific/permission/data failures are not retried unchanged.
- Limits include recovery work and terminate in typed partial/abstaining state.
- The same runtime completes fixtures from at least three unrelated tabular domains without
  domain-coded branches.
- Restricted Python cannot bypass evidence, sandbox, or output validators.

## Scientific validation
Causal requests route through the evidence ladder; missing identification downgrades wording
rather than prompting repeated analysis until a causal-looking result appears.

## Risks and edge cases
Schema-valid plans can still be methodologically wrong; TICKET-D2-007 supplies independent
method, evidence, and numerical gates.

## Review instructions
Run contract tests, state-transition tests, budget tests, and three-domain mock executions.

## Traceability
Plan 1.0; D2-D001, D2-D003, D2-D006, D2-D009, D2-D011, D2-D027.

## Blockers / open questions
None.
