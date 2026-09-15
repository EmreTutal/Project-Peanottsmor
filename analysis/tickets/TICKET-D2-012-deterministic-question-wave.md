# TICKET-D2-012: Activate the deterministic table and panel wave

## Status

Blocked

## Objective

Activate Q04, Q05, Q13, Q14, and Q15 using reviewed catalog operations for ratios,
decomposition, province panels, unit conversion, ranking, and typed limitations.

## Non-goals

- No anomaly, change-point, causal, OCR, PDF, or arbitrary-code execution.
- No implicit exclusion of `YURT DIŞI` and no silent thousand/million-TL conversion.

## Dependencies

TICKET-D2-011 and stable D2-007 verification contracts.

## Acceptance criteria

- Every ratio pins numerator, denominator, population, period, and unit.
- Panel rankings name the entity set and exclude aggregate rows only by recorded policy.
- Q14 returns a verified result only where population/deflator alignment is valid; otherwise it
  returns the fixture-approved typed limitation.
- Independent recomputation catches wrong rows, units, joins, denominators, and ordering.
- Capability matrix changes only these five cases after their gates pass.

## Scientific validation

All outputs are descriptive. Missingness remains null, transformations preserve lineage, and no
ranking or ratio is interpreted causally.

## Review and rollback

Run property tests over shuffled rows, missing provinces, duplicate periods, zero denominators,
unit mismatches, and the `YURT DIŞI` outer-join case. Disable only the failing question family.

## Traceability

Plan 1.1; D2-D002, D2-D006, D2-D007, D2-D013, D2-D028; workplan W2.

## Blockers / open questions

Independent verifier owner must confirm reference functions do not reuse executor logic.
