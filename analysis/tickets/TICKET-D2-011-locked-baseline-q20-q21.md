# TICKET-D2-011: Complete the locked Q01/Q02/Q20/Q21 baseline

## Status

Gate passed

## Objective

Turn the four locked v1 cases into an honest executable baseline by implementing Q21 and a
production Q20 clarification/refusal path while preserving Q01/Q02 outputs.

## Non-goals

- Do not activate the other 17 questions.
- Do not treat Q21's association as causation.
- Do not fetch Q20's URL before resolving the prompt/URL index conflict.

## Inputs and dependencies

TICKET-D2-010; locked fixture definitions; existing active-table versioning; registered EVDS
housing-sales and housing-rate series.

## Implementation contract

1. Add Q21 as an immutable continuation of the active Q02 table.
2. Compute mortgaged-sales share as `mortgaged / total * 100`, with zero-denominator refusal.
3. Reuse Q01's rate-decrease definition and label the result as association only.
4. Implement Q20's deterministic semantic-conflict detector and typed clarification, followed
   by `data_limitation` if the requested XTUMY series is not registered.
5. Add independent numerical, schema, lineage, wording, and no-fetch assertions.

## Acceptance criteria

- Q01/Q02 regression tests remain unchanged and pass.
- Q21 preserves all parent columns and versions, units the new column as percent, and passes an
  independent recomputation.
- Q20 performs zero network/file fetches before clarification and never invents a number.
- All four locked cases end in the fixture-declared disposition with evidence.

## Scientific validation

The verifier blocks causal wording, wrong denominators, count/percent confusion, altered parent
rows, and silent changes to the rate-decrease rule.

## Review and rollback

Inject denominator-zero, missing-month, wrong-unit, mutated-parent, and conflicting-index faults.
Rollback is removal of the new recipe/guardrail registrations; existing Q01/Q02 remain intact.

## Traceability

Plan 1.1; D2-D002, D2-D007, D2-D010, D2-D012, D2-D013, D2-D028; workplan W1.

## Blockers / open questions

No implementation blocker. Full-suite evidence: 403 tests and 308 subtests pass; Q21-specific
fault injection blocks a wrong ratio and a wrong rate-down relation summary. Independent QA
ownership remains required before the sealed W5 release gate.
