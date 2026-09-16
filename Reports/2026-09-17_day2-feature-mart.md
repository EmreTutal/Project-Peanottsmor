# Day 2 feature mart and causal-plan materialization

**Date:** 2026-09-17   **Owner:** Can Yüzbey   **Status:** done with limits

## What it does now

The locked Day 2 research design can now be executed as a reproducible feature table instead of remaining a document. A clean checkout can regenerate 42 columns for all 66 months, obtain the exact 61-row primary common sample, and inspect every formula, unit, time-availability rule, causal role, and structural missing value before a model is fitted.

## How it works

1. The builder refuses any dataset whose SHA-256 differs from the locked Day 1 snapshot.
2. It retains all nine canonical columns and builds separately named nominal, real, log, difference, seasonal, lag, lead, and robustness columns.
3. Primary controls end at `t-1`; contemporaneous or future housing-credit stock cannot enter the primary model.
4. The primary outcome is the log of the arithmetic mortgaged-sales total over `t+1:t+3`.
5. Structural lag and lead gaps remain blank instead of being filled with zero.
6. A primary-sample flag requires the locked outcome, exposure, and all primary controls to be present, producing 61 eligible exposure months.
7. One transformation-ledger row explains every derived column and links it to the implementing code.
8. The quality report checks hashes, coverage, missingness, infinities, bounds, sample loss, and leakage rules.
9. An independent verifier recomputes five fixed sample months and every boundary month without importing the builder's calculations.

## How we know it works

- The independent audit recomputes the exposure, lagged CPI and credit controls, direct three-month total, log endpoint, and eligibility flag, then checks all output hashes and ledger coverage.
- Dedicated feature-mart tests went from 0 to 6; the combined feature/diagnostic tests pass 11/11, and the latest repository run passes 666 tests plus 360 subtests. Rerun with `python -m pytest tests/test_day2_feature_mart.py -q`.
- Run `20260916T173242` has 66 rows × 42 columns, quality status `pass`, and a 61-row primary sample from 2021-03 through 2026-03.
- The first two rows are lost only to two-period histories for lagged monthly-change controls; the final three are lost only to the forward endpoint.

## What it does not do

- Does not fit a coefficient, rank models, inspect significance, delete an unusual month, or impute a gap.
- Does not make future outcomes or placebo leads available as primary controls.
- Does not turn prior housing-credit growth from a robustness control into a primary control.
- Does not strengthen the claim above adjusted association; the unmeasured common causes remain in the causal graph.

## How to show it

Run `python scripts/validate_day2_feature_mart.py --run-id 20260916T173242`. Show `status: pass`, the 61-row sample, then open `data/features/day2_feature_matrix.csv` beside the run's `transformation_ledger.csv` and the causal edge list.

## Decisions worth knowing

- The tracked input is the verified Day 1 handoff because it is reproducible from a clean checkout.
- The direct arithmetic three-month total implements D2-D026 and avoids misreporting a sum of log coefficients.
- The early/late robustness boundary is fixed at 2023-09/2023-10 before model results.
- Feature and run artifacts are stored byte-preserving so Windows line endings cannot invalidate their hashes.

## Files

- Plan and graph: `analysis/plans/day2_analysis_plan.md`, `analysis/plans/day2_causal_edges.csv`
- Builder and verifier: `src/peanottsmor/analytics/day2_features.py`, `src/peanottsmor/verification/day2_features.py`
- Scripts: `scripts/build_day2_feature_mart.py`, `scripts/validate_day2_feature_mart.py`
- Tests: `tests/test_day2_feature_mart.py`
- Stable outputs: `data/features/day2_feature_matrix.csv`, `data/quality/day2_feature_quality.json`, `output/day2-analysis/20260916T173242/`

