# TICKET-D2-009: Select the model and enforce the release gate

## Status
Blocked

## Context
The primary open-weights model must be selected from actual Kloudeks availability using paired,
equal-compute evidence rather than model size or reputation.

## Objective
Run the fixed paired bake-off, select one champion model, execute the sealed benchmark, and
produce a release/no-release decision.

## Non-goals
- No first-release specialist router or ensemble.
- No prompt, schema, sampling, or budget changes between candidate runs.
- No post-sealed-test tuning counted as the original score.

## Approved design decisions
- D2-D002 — Verified Task Success Rate primary.
- D2-D008 — two/three-model paired bake-off and ordered tie-breakers.
- D2-D009, D2-D011 — bounded recovery and equal compute.
- D2-D014 — critical-zero release and global-readiness thresholds.
- D2-D027 — locked version 1.0.

## Inputs and dependencies
- Frozen TICKET-D2-008 benchmark.
- Exact Kloudeks model list, quotas, hardware/endpoint constraints, and credentials.
- Stable runtime/verifier from TICKET-D2-006 and TICKET-D2-007.

## Implementation contract
1. Register two or three available open-weights candidates.
2. Freeze prompts, tool schemas, temperature, seed policy, call/step/time ceilings, and cases.
3. Run repeated paired development trials and preserve every trace.
4. Select primarily by VTSR; break ties by worst-family accuracy, variance, latency, then
   resource use in that order.
5. Freeze the champion configuration before sealed evaluation.
6. Run Track A once and Track B without between-fold tuning.
7. Enforce release and wording gates exactly.

## Deliverables
- Candidate registry and bake-off manifest
- Paired run matrix and model-selection report
- Frozen deployment configuration
- Sealed benchmark report and release decision

## Acceptance criteria
- Every candidate receives identical cases and declared compute limits.
- Release requires at least 10/11 Track A cases, all three controlled failures, the housing
  scenario, and zero critical failures.
- “Cross-domain capable” additionally requires every Track B fold to complete and the worst
  domain to pass at least 4/5 cases.
- Results are reported as counts as well as percentages.
- First sealed score is immutable; repairs create a new benchmark version.

## Scientific validation
A high aggregate cannot hide fabricated evidence, wrong units/dates/population, leakage, causal
overclaim, or unsafe execution.

## Risks and edge cases
The 180-second/four-call/ten-step limits are provisional until the paired bake-off; a material
change requires a recorded design amendment before the benchmark freeze.

## Review instructions
Recompute VTSR from raw case outcomes, verify ordered tie-breakers, audit critical failures, and
compare frozen configs across candidates.

## Traceability
Plan 1.0; D2-D002, D2-D008–D2-D009, D2-D011, D2-D014, D2-D027.

## Blockers / open questions
Exact Kloudeks model/quota information and TICKET-D2-008 are required.
