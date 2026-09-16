# Q14: real per-capita province growth rankings

**Date:** 2026-09-16   **Owner:** Can Yüzbey   **Status:** done with limits

## What it does now

A user can compare province-level real per-capita credit and deposit growth from 2021-Q1 to 2026-Q2. Q14 returns separate top-ten credit and deposit rankings, exact CPI-deflated start/end values, cumulative and annualized growth, and the overlap between both leading groups.

## How it works

1. The recipe selects exactly 2021-Q1 and 2026-Q2 from the FinTürk per-capita panel.
2. It requires the same complete set of 81 domestic provinces at both endpoints and excludes aggregate/context rows.
3. FinTürk's published nominal TRY-per-person values remain the primary province measure.
4. March 2021 CPI and June 2026 CPI deflate the endpoint values to a common 2025-price basis.
5. Credit and deposit growth are calculated and ranked separately at full precision.
6. Cumulative growth and annualized growth are both reported, with exact boundary ties retained.
7. The overlap between both top groups is computed as a separate descriptive result.
8. Independent verifiers recompute endpoint coverage, deflation, growth, ranks, ties, overlap, population status, map status, and claim wording.

## How we know it works

- Fault tests block a changed deflated value, changed CPI input, changed rank, false overlap, missing row, projected population, fake map, or causal explanation.
- Dedicated Q14 tests went from 0 to 5; the latest focused data/science run passed 49/49 and the full repository passed 666 tests plus 360 subtests. Rerun with `python -m pytest tests/test_q14_province_real_per_capita_growth.py -q`.
- All 81 provinces are eligible. The credit and deposit top groups each contain ten rows, with Ardahan and Kars appearing in both.
- Kilis ranks first for real per-capita credit growth: 67,709.300912 to 99,999.723825 real TRY per person, a 47.689789% cumulative increase and 7.710299% annualized increase.

## What it does not do

- Does not project or interpolate a 2026-Q2 TÜİK population value that is not available at the exact endpoint.
- Does not publish a province map without a trusted geometry crosswalk.
- Does not combine the credit and deposit rankings into one score.
- Does not attribute a province's growth to sector structure, policy, migration, or another cause.

## How to show it

Ask `2021 ilk çeyrek ile 2026 ikinci çeyrek arasında illerin kişi başına reel kredi ve mevduat büyümesini karşılaştır.` Point at the separate credit/deposit groups, Kilis's recomputable deflation, the Ardahan/Kars overlap, and the typed population limitation.

## Decisions worth knowing

- Credit and deposit remain separate outcomes because combining them would hide different balance-sheet dynamics.
- Source-published per-capita values are primary; an independent TÜİK reconstruction is allowed only when exact endpoint population exists.
- Endpoint CPI alignment is exact: 2021-03 and 2026-06.
- Cumulative and annualized changes are both shown, but neither is labelled causal or predictive.

## Files

- Recipe: `src/peanottsmor/analytics/recipes/province_real_per_capita_growth.py`
- Independent checks: `src/peanottsmor/verification/province_real_per_capita_growth.py`
- Tests: `tests/test_q14_province_real_per_capita_growth.py`
- Population assessment: `docs/analysis/Q14_TUIK_POPULATION_ASSESSMENT.md`
- Decisions: `docs/analysis/DAY2_DESIGN_DECISIONS.md` D2-D040–D2-D049

