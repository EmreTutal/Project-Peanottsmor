# Verified question flows for the benchmark

**Date:** 2026-09-17   **Owner:** Can Yüzbey   **Status:** done with limits

## What it does now

Four high-value benchmark paths now turn the approved datasets into deterministic, independently checked answers: Q05 consumer-loan composition, Q13 province credit-to-deposit rankings, Q14 real per-capita province growth, and the Q01→Q02→Q21 mortgaged-sales-share continuation. Together they demonstrate component reconciliation, cross-sectional rankings, inflation adjustment, chained provenance, and explicit limits on causal language. Q15 remains documented separately in its team-owned mission report.

## How it works

1. Each question is bound to a registered recipe, source identity, unit, frequency, requested period, and strongest permitted claim.
2. Q05 reconciles housing, vehicle, and personal-loan balances with BDDK's direct consumer-loan total, then reports shares and nominal/real year-end changes.
3. Q13 computes full-precision FinTürk credit-to-deposit ratios for all 81 provinces, excludes `YURT DIŞI` from rankings, and retains exact cutoff ties.
4. Q14 deflates the published per-capita credit and deposit endpoints with exact-month CPI, ranks the two outcomes separately, and reports their top-group overlap.
5. Q21 runs only after Q02, preserves its 60-row parent table, adds mortgaged-sales share, and counts share directions in rate-down months.
6. Independent verifier modules recompute arithmetic, row coverage, source binding, units, rankings, parent preservation, and allowed wording before an answer is rendered.
7. Missing trusted map geometry or exact endpoint population becomes a typed presentation limitation rather than a fabricated input.

## How we know it works

- The four paths have 20 dedicated tests; the latest focused data/science run passes 49 tests and the integrated repository run passes 666 tests plus 360 subprocess subtests. Rerun with `python -m pytest tests/test_q05_consumer_loan_composition.py tests/test_q13_province_credit_deposit.py tests/test_q14_province_real_per_capita_growth.py tests/test_q21_mortgaged_share.py -q`.
- Q05 produces 15 component-year rows, no rank changes, and reconciles the direct total within the locked 1 million TL tolerance.
- Q13 returns all 81 provinces plus separate context; Gaziantep's verified 2026-Q2 ratio is 289.376626%.
- Q14 returns ten credit and ten deposit leaders; Ardahan and Kars overlap, while Kilis's real per-capita credit grows 47.689789% cumulatively.
- Q21 retains 60 months and finds 32 rate-down months: mortgage share rises in 20, falls in 12, and is unchanged in 0.

## What it does not do

- Does not interpret balance growth as new lending or any co-movement/ranking as a causal effect.
- Does not add credit cards to Q05's denominator, rank `YURT DIŞI` as a province, or merge Q14's credit and deposit outcomes into one score.
- Does not publish a province map without a trusted geometry crosswalk or project unavailable 2026-Q2 population.
- Does not prove live model/API routing for every question; these reports cover the deterministic data, recipe, and verification layers.

## How to show it

Run the four test files above, then ask the system the Q05, Q13, and Q14 benchmark questions and execute Q01→Q02→Q21 as a continuation. Show one recomputable anchor from each answer, the verifier result, and the limitation text instead of relying only on the rendered prose.

## Decisions worth knowing

- Calculations and ranks use full precision; rounding is display-only and exact boundary ties are retained.
- Nominal and real measures remain separate, with the CPI month and price basis recorded.
- Q21 is a continuation because its provenance depends on the active Q02 table; it is not an independent recipe.
- Independent verification is part of answer eligibility, not an optional test performed after publication.

## Files

- Recipes: `src/peanottsmor/analytics/recipes/consumer_loan_composition.py`, `province_credit_deposit.py`, `province_real_per_capita_growth.py`, `mortgaged_sales_share.py`
- Verifiers: `src/peanottsmor/verification/consumer_loan_composition.py`, `province_credit_deposit.py`, `province_real_per_capita_growth.py`, `mortgaged_share.py`
- Orchestration and claims: `src/peanottsmor/orchestration/engine.py`, `src/peanottsmor/evidence/claims.py`
- Tests: `tests/test_q05_consumer_loan_composition.py`, `tests/test_q13_province_credit_deposit.py`, `tests/test_q14_province_real_per_capita_growth.py`, `tests/test_q21_mortgaged_share.py`
- Related team report: `Reports/2026-09-16_q15-sector-concentration.md`
