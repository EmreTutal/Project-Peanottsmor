# Day 2 descriptive evidence and pre-model diagnostics

**Date:** 2026-09-17   **Owner:** Can Yüzbey   **Status:** done with limits

## What it does now

Before the primary housing model is fitted, the project can now describe the levels, transformations, seasonality, persistence, and fixed-window instability in the locked data. The package produces machine-readable statistics and correlations, complementary stationarity diagnostics, four labelled figures, a short descriptive report, and a manifest binding every output to the verified feature mart.

## How it works

1. The stage refuses a feature mart whose quality status or SHA-256 does not match D2-002.
2. It computes overall and month-of-year summaries while keeping nominal and CPI-deflated credit under separate names and scales.
3. The correlation table uses the same locked 61-row common sample for every pre-specified variable pair.
4. Autocorrelations at lags 1, 3, 6, and 12 describe persistence without selecting a model.
5. ADF and KPSS run in complementary constant and trend views with recorded lag, bandwidth, and approximate critical values.
6. One annual sine/cosine pair is checked for its descriptive coverage of log-sales seasonality.
7. The fixed early/late windows compare 2021-01–2023-09 with 2023-10–2026-06; no breakpoint is searched from the outcome.
8. Tukey fences flag unusual rate changes and sales months, but every observation remains in the feature mart and eligible primary sample.
9. Independent verification recomputes key summaries and the primary descriptive correlation, checks all schemas and hashes, and scans every figure for period, evidence, source, and SVG labels.

## How we know it works

- The package contains 234 descriptive rows, 28 common-sample correlation rows, 61 diagnostic rows, and four deterministic SVG figures.
- Dedicated D2-003 tests went from 0 to 5; feature plus diagnostic tests pass 11/11, and the latest repository run passes 666 tests plus 360 subtests. Rerun with `python -m pytest tests/test_day2_descriptives.py -q`.
- `python scripts/validate_day2_descriptives.py --run-id 20260916T180000` returns `status: pass` and independently confirms all 61 primary rows.
- In the locked common sample, monthly rate change and log next-three-month mortgaged-sales total have a raw descriptive correlation of `-0.448`; no adjustment or causal interpretation is attached.

## What it does not do

- Does not estimate the primary exposure coefficient, compare model significance, or authorize a causal statement.
- Does not declare a single stationarity verdict: ADF and KPSS produce conflicting evidence in this 66-month sample.
- Does not choose a structural breakpoint or remove the nine flagged unusual months.
- Does not change the locked D2-004 model because an early/late difference or raw correlation looks large.

## How to show it

Run `python scripts/validate_day2_descriptives.py --run-id 20260916T180000`, then open `output/day2-analysis/20260916T180000/day2_descriptive_report.md` and the four files under `figures/`. Point at the 61-row correlation binding, stationarity ambiguity, fixed split, and explicit retention of unusual months.

## Decisions worth knowing

- All correlations share one 61-row sample so differences are not caused by changing row sets.
- ADF uses fixed lag 1 and KPSS uses Bartlett bandwidth 4; both conventions are recorded and neither can automatically change the model.
- `|SMD| >= 0.5` is only a contextual early/late instability flag, not a deletion or breakpoint rule.
- The strongest evidence label remains descriptive until D2-004 estimates the locked adjusted association and passes its diagnostics.

## Files

- Producer and verifier: `src/peanottsmor/analytics/day2_descriptives.py`, `src/peanottsmor/verification/day2_descriptives.py`
- Scripts: `scripts/build_day2_descriptives.py`, `scripts/validate_day2_descriptives.py`
- Tests: `tests/test_day2_descriptives.py`
- Ticket: `analysis/tickets/TICKET-D2-003-descriptive-diagnostics.md`
- Run artifacts: `output/day2-analysis/20260916T180000/`

