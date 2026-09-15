# TICKET-D2-012: Activate the deterministic table and panel wave

## Status

In progress — Q05 passed; Q13-Q15 pending

## Objective

Activate Q05, Q13, Q14, and Q15 using reviewed catalog operations for ratios,
decomposition, province panels, unit conversion, ranking, and typed limitations.

## Non-goals

- No anomaly, change-point, causal, OCR, PDF, or arbitrary-code execution.
- No implicit exclusion of `YURT DIŞI` and no silent thousand/million-TL conversion.

## Dependencies

TICKET-D2-011 has passed. Q05's independent verifier contract is implemented; Q13-Q15 still
require their panel, entity, unit, and limitation verifiers before activation.

## Acceptance criteria

- Every ratio pins numerator, denominator, population, period, and unit.
- Panel rankings name the entity set and exclude aggregate rows only by recorded policy.
- Q14 returns a verified result only where population/deflator alignment is valid; otherwise it
  returns the fixture-approved typed limitation.
- Independent recomputation catches wrong rows, units, joins, denominators, and ordering.
- Capability matrix changes only these four cases after their individual gates pass.

## Q05 gate result

- BDDK monthly item 1533 was reconciled against items 1534 + 1535 + 1536 for all 66 months.
- All observations passed the predeclared absolute tolerance of 1 million TL; 45 were exact
  and the maximum difference was 1 million TL.
- The recipe and independent verifier cover year-end shares, nominal and CPI-deflated annual
  changes, ranking changes, stock semantics, card exclusion, evidence lineage, and corruption
  tests.
- Deterministic fixture selection, execution, rendering, and narrow evaluation pass. Live MIA
  routing accuracy is unmeasured and is not part of this gate result.

## Scientific validation

All outputs are descriptive. Missingness remains null, transformations preserve lineage, and no
ranking or ratio is interpreted causally.

## Review and rollback

Run property tests over shuffled rows, missing provinces, duplicate periods, zero denominators,
unit mismatches, and the `YURT DIŞI` outer-join case. Disable only the failing question family.

## Traceability

Plan 1.2; D2-D002, D2-D006, D2-D007, D2-D013, D2-D028, D2-D029; workplan W2.

## Blockers / open questions

Q13-Q15 remain closed until independent reference functions confirm panel entities, joins,
units, denominators, ranking, and typed limitations without reusing executor calculations.
