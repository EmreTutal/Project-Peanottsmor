# TICKET-D2-012: Activate the deterministic table and panel wave

## Status

Gate passed — Q05/Q13/Q14/Q15 activated

## Objective

Activate Q05, Q13, Q14, and Q15 using reviewed catalog operations for ratios,
decomposition, province panels, unit conversion, ranking, and typed limitations.

## Non-goals

- No anomaly, change-point, causal, OCR, PDF, or arbitrary-code execution.
- No implicit exclusion of `YURT DIŞI` and no silent thousand/million-TL conversion.

## Dependencies

TICKET-D2-011 has passed. Q05, Q13, Q14, and Q15 independent verifier contracts are
implemented. Q15's separately reported live MIA routing smoke also passed, and Q15 is in the
default product registry.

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

## Q13 gate result

- The 2026-Q2 FinTürk slice contains 81 valid provinces and one separate `YURT DIŞI` row.
- Rankings use the unrounded `toplam_nakdi_krediler / toplam_mevduat` ratio and include exact
  boundary ties. Source values remain thousand TRY; the table's million-TRY view is reversible.
- `nakdi_krediler + takipteki_alacaklar` reconciles to the total for all 82 source rows and is
  retained as optional evidence without becoming the main numerator.
- No trusted entity-to-geometry registry exists, so the financial table passes while the map
  returns `map_limitation`; centroid and fuzzy-name fallbacks are prohibited.
- Independent checks reject corrupted ratios, scales, membership, aggregate ranking, map
  fallbacks, causal wording, and false coverage labels.

## Q14 gate result

- Exact 2021-Q1 and 2026-Q2 FinTürk endpoints contain one shared complete-case universe of 81
  provinces; March 2021 and June 2026 CPI observations are present and positive.
- Credit and deposit are ranked separately by unrounded cumulative real percentage growth.
  Boundary ties are retained; absolute real TRY-per-person change affects display order only.
- Both groups contain ten rows and have two provinces in common. Annualized growth and absolute
  real change remain secondary fields and cannot change membership.
- TÜİK's reviewed official population source is annual and currently ends at 31 December 2025,
  so the exact 2026-Q2 independent denominator check is `not_testable`; no projection,
  interpolation, or denominator substitution is used. The source assessment is recorded in
  `docs/analysis/Q14_TUIK_POPULATION_ASSESSMENT.md`.
- Independent checks reject wrong endpoints, CPI values, deflation, growth, rank membership,
  overlap, projected population, map fallback, and causal wording. The verified financial table
  passes while the map remains a typed limitation.

## Q15 local gate result

- D2-D050–D2-D058 lock the source fields, 81-province universe, separate `YURT DIŞI`
  evidence, 0–10,000 HHI formula, quarter-to-quarter change/contribution formulas, complete
  grid, ranking/tie rules, and descriptive claim ceiling as design version 1.7.
- The recipe publishes 3,564 rows covering 22 quarters, 81 provinces, and two sectors. The
  independent raw-CSV path recomputes every balance, share, HHI, change, contribution, rank,
  tie, foreign row, and unit conversion without importing the executor's calculations.
- Injected wrong denominators, shares, HHI values, units, periods, contributions, rankings,
  missing/duplicate rows, aggregate membership, sector identity, map fallback, and causal
  language all fail closed.
- The explicit Q15 fixture reaches the expected `answer` disposition (`1/1`) while
  correctly reporting routing as unmeasured. Day 1 validation, Q01/Q02 parity, and the full
  1,026/1,026 code suite pass; see `docs/analysis/Q15_ACCEPTANCE.md`.
- With explicit user approval, the live MIA Q15 routing smoke selected the expected recipe,
  reached `answer`, and reported `routing=ok` (`1/1`). Q15 is activated and W2 passes.

## Review and rollback

Run property tests over shuffled rows, missing provinces, duplicate periods, zero denominators,
unit mismatches, and the `YURT DIŞI` outer-join case. Disable only the failing question family.

## Traceability

Plan 1.7; D2-D002, D2-D006, D2-D007, D2-D013, D2-D028–D2-D058; workplan W2.

## Blockers / open questions

None for W2. Live MIA routing quality for Q05, Q13, and Q14 remains a separate measurement and
does not reopen their deterministic acceptance gates.
