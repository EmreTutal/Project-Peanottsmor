# Day 2 scientific pipeline: locked design to pre-model diagnostics

**Date:** 2026-09-17   **Owner:** Can Yüzbey   **Status:** done with limits

## What it does now

The project now has one result-blind scientific path from the approved research question to a leak-free feature mart and reproducible pre-model diagnostics. Before any coefficient was inspected, the design fixed the exposure, three-month outcome, adjustment set, uncertainty policy, robustness checks, practical threshold, and claim ceiling. The implementation regenerates 42 derived columns, a 61-row primary sample, four labelled charts, and fixed correlation and stationarity tables from the canonical 66-month input.

## How it works

1. The locked plan defines monthly housing-loan-rate change as the exposure and the log of total mortgaged sales over `t+1:t+3` as the primary outcome.
2. The adjustment set uses lagged sales, annual Fourier seasonality, lagged CPI change, and lagged real consumer-loan growth; contemporaneous or future housing-credit stock is excluded as a potential mechanism variable.
3. Gate 0 recomputes row count, coverage, duplicates, and hashes of the canonical dataset and stops on any mismatch.
4. The causal graph is materialized as 42 derived columns with a ledger of formulas, units, roles, and time-availability rules; structural lag/lead gaps are never filled.
5. Forward three-month outcomes and two-period histories cap the common primary sample at 61 rows from 2021-03 through 2026-03.
6. Gate 4 writes fixed summary statistics, a 61-row correlation table, persistence measures, complementary ADF/KPSS diagnostics, and four labelled SVG figures.
7. A predeclared Tukey-fence rule and fixed early/late split flag unusual periods without deleting, reweighting, or redefining observations.
8. Independent verifiers re-derive both stages and bind every result to input and output hashes before the closed report generator may use it.

## How we know it works

- The feature mart and descriptive package pass independent hash, schema, boundary, formula, and sample checks; 11 dedicated tests cover the two executable stages. Rerun with `PYTHONPATH=src python -m pytest tests/test_day2_feature_mart.py tests/test_day2_descriptives.py -q`.
- `python scripts/validate_day2_feature_mart.py --run-id 20260916T173242` and `PYTHONPATH=src python scripts/validate_day2_descriptives.py --run-id 20260916T180000` both report `status: pass`.
- Run `20260916T173242` contains 66 rows × 42 columns and a 61-row primary sample; run `20260916T180000` contains 234 statistic rows, 28 correlation rows, 61 diagnostic rows, and four figures.
- The raw common-sample correlation between monthly rate change and log next-three-month mortgaged sales is -0.448. This is descriptive, not the locked adjusted estimate. The latest integrated repository run passes 666 tests plus 360 subprocess subtests.

## What it does not do

- Does not estimate or publish the primary coefficient; Gate 5 (TICKET-D2-004) remains pending the locked diagnostic-downgrade rule.
- Does not resolve ADF/KPSS ambiguity by choosing the test with the preferred result.
- Does not drop or reweight the nine flagged unusual months; all remain in the sample.
- Does not claim an identified causal effect because important common causes remain unmeasured.

## How to show it

Open `docs/analysis/DAY2_DESIGN_DECISIONS.md` at D2-D015 and D2-D026, run both validators, then show the `status: pass` outputs beside `output/day2-analysis/20260916T180000/day2_descriptive_report.md` and its four SVG figures. This demonstrates that the estimand was fixed before the diagnostics were inspected.

## Decisions worth knowing

- The goal is adjusted association, not forecasting or an identified causal effect.
- The direct arithmetic three-month sales total avoids mislabelling a sum of log-response coefficients.
- The five-row sample loss is structural: two early rows lack lag histories and three late rows lack the full future outcome.
- Diagnostics may withhold the numerical headline, but they cannot change the locked outcome, controls, window, or claim wording after results are seen.

## Files

- Design: `docs/analysis/DAY2_DESIGN_DECISIONS.md`, `analysis/plans/day2_analysis_plan.md`, `analysis/plans/day2_causal_edges.csv`
- Feature mart: `src/peanottsmor/analytics/day2_features.py`, `src/peanottsmor/verification/day2_features.py`
- Diagnostics: `src/peanottsmor/analytics/day2_descriptives.py`, `src/peanottsmor/verification/day2_descriptives.py`
- Scripts and tests: `scripts/build_day2_feature_mart.py`, `scripts/validate_day2_feature_mart.py`, `scripts/build_day2_descriptives.py`, `scripts/validate_day2_descriptives.py`, `tests/test_day2_feature_mart.py`, `tests/test_day2_descriptives.py`
- Tickets and artifacts: `analysis/tickets/TICKET-D2-002-plan-dag-feature-mart.md`, `analysis/tickets/TICKET-D2-003-descriptive-diagnostics.md`, `output/day2-analysis/20260916T173242/`, `output/day2-analysis/20260916T180000/`
