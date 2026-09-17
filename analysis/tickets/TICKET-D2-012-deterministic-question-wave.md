# TICKET-D2-012: Activate the deterministic table and panel wave

## Status

Gate passed — Q05/Q13/Q14/Q15 independently verified

## Objective

Activate Q05, Q13, Q14, and Q15 using reviewed catalog operations for ratios,
decomposition, province panels, unit conversion, ranking, and typed limitations.

## Non-goals

- No anomaly, change-point, causal, OCR, PDF, or arbitrary-code execution.
- No implicit exclusion of `YURT DIŞI` and no silent thousand/million-TL conversion.

## Dependencies

TICKET-D2-011 has passed. Q05, Q13, Q14, and Q15 independent verifier contracts are
implemented. Q15 decisions D2-D050–D2-D063 are locked as design 1.7.

## Acceptance criteria

- Every ratio pins numerator, denominator, population, period, and unit.
- Panel rankings name the entity set and exclude aggregate rows only by recorded policy.
- Q14 returns a verified result only where population/deflator alignment is valid; otherwise it
  returns the fixture-approved typed limitation.
- Q15 requires a unique complete 81-province × 22-quarter tourism/agriculture panel, excludes
  `YURT DIŞI` from domestic denominators, and computes every share against its own same-quarter
  sector total.
- Q15 publishes separate 2021-Q1 and 2026-Q2 tie-preserving top groups, tracks their union over
  all 22 quarters, and reports percentage-point share and rank changes.
- Q15 independently recomputes quarterly HHI across all 81 provinces and CR10 across exactly
  ten largest shares; HHI is the primary sector-wide concentration measure.
- Q15 uses registered tourism/agriculture stocks as primary. Broad exposure is a separate
  `not_testable`-capable robustness view and cannot alter the primary result.
- Q15 labels source values as nominal stock, converts thousand TRY to million TRY exactly for
  display, emits no unsupported causal/materiality wording, and limits only the map when trusted
  geometry is unavailable.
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

## Q15 implementation contract

1. Bind only `finturk.sectoral.tourism` and `finturk.sectoral.agriculture` as primary series.
2. Reject missing, duplicate, non-finite, negative, non-quarterly, or incomplete domestic panel
   cells; preserve true zero balances and require positive sector-quarter denominators.
3. Produce primary province-quarter share rows, endpoint ranking rows, and quarterly CR10/HHI
   rows with full-precision evidence and deterministic display rounding.
4. Include exact endpoint boundary ties in published groups; keep CR10 mathematically fixed at
   ten shares and record a tenth-boundary tie as metadata.
5. Keep `YURT DIŞI` out of all primary denominators/rankings and record its source balance
   separately for every sector-quarter.
6. Mark broad exposure `not_testable` unless reviewed metadata proves primary, non-performing,
   and non-cash components compatible and non-overlapping; never silently sum them.
7. Generate four endpoint choropleths only with a complete trusted geometry crosswalk and a
   fixed scale within each sector; otherwise emit a typed map-only limitation.
8. Verify calculations with independent reference functions that do not reuse recipe outputs.
9. Activate Q15 only after corruption tests cover entities, periods, units, denominators,
   rankings, ties, concentration metrics, broad-exposure status, maps, and claim language.

## Q15 deliverables

- `src/peanottsmor/analytics/recipes/province_sector_concentration.py`
- `src/peanottsmor/verification/province_sector_concentration.py`
- Runtime, registry, renderer, fixture, capability, and narrow-evaluation integration
- `tests/test_q15_province_sector_concentration.py`
- Updated status, workplan, data matrix, and registry artifacts

## Q15 scientific validation

- The evidence level is descriptive.
- A higher share, HHI, or CR10 is not sector growth, economic performance, risk, or causation.
- No generic competition-law HHI threshold or invented practical-importance threshold applies.
- HHI governs sector-wide concentration wording; CR10 is separately disclosed top-tail context.
- Nominal stock movement is never described as real growth or new credit origination.

## Q15 gate result

- The primary panel contains all 81 domestic provinces for all 22 quarters from 2021-Q1
  through 2026-Q2; one `YURT DIŞI` row per quarter is preserved as excluded context.
- Tourism and agriculture each produce ten-row endpoint top groups. Their start/end unions
  contain 11 tourism provinces and 12 agriculture provinces, with all quarterly shares retained.
- HHI falls from 3026.388627 to 2806.988274 for tourism and from 281.256829 to 264.228919 for
  agriculture. These are exact descriptive comparisons without an invented materiality label.
- Broad exposure is `not_testable` because repository metadata does not establish non-overlap
  among primary, non-performing, and non-cash components. No silent sum is used.
- No trusted 81-province geometry registry exists, so four requested endpoint maps return a
  typed map-only limitation while the verified numeric answer passes.
- Independent checks reject changed shares, denominators, HHI, endpoint membership, ranks,
  trajectories, broad-exposure sums, fake map fallbacks, and causal wording.
- The full repository suite passes with 655 tests and 360 subtests; the deterministic narrow
  evaluation passes all eight active cases. Live model routing remains unmeasured.

## Review and rollback

Run property tests over shuffled rows, missing provinces, duplicate periods, zero denominators,
unit mismatches, and the `YURT DIŞI` outer-join case. Disable only the failing question family.

## Traceability

Plan 1.7; D2-D002, D2-D006, D2-D007, D2-D013, D2-D028–D2-D063; workplan W2.

## Blockers / open questions

None for W2. Trusted map geometry and broad-exposure composition metadata remain optional future
inputs; their typed limitations do not block the verified primary numeric answer. Live MIA
routing quality for Q05, Q13, Q14, and Q15 remains a separate measurement and does not reopen
their deterministic acceptance gates.
