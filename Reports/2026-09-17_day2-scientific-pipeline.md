# Day 2 scientific pipeline: feature mart and descriptive diagnostics

**Date:** 2026-09-17   **Owner:** Can Yüzbey   **Status:** done with limits

## What it does now

The system can now turn the 66-month housing-finance dataset into a documented, leak-free feature mart and a full set of descriptive statistics and pre-model diagnostics, without fitting any model or picking a result. Anyone can regenerate the same 42 derived columns, the same 61-row primary sample, the same four labelled charts, and the same correlation and stationarity tables from the canonical input, and get byte-identical numbers back. This closes Gates 0–4 of the locked Day 2 analysis design and unblocks the primary model.

## How it works

1. Gate 0 recomputes row count, coverage, duplicates, and hashes of the canonical 66-month dataset and stops if they do not match the locked plan.
2. Gate 2/3 turns the approved causal graph into 42 derived columns (real credit indices, rate changes, log sales, seasonality terms, lags) in a transformation ledger, each with a formula, unit, and time-availability rule.
3. Forward-looking sums (t+1 to t+3 mortgaged sales) are built only from information available at each date, which structurally drops the last few months and caps the primary sample at 61 rows.
4. A feature-quality report checks positivity of log inputs and denominators, the 0–100 bound on mortgage share, and that no lag reaches into the future.
5. Gate 4 produces four labelled SVG figures (canonical levels, nominal vs. real credit, sales/rate/share, transformed series), a correlation table restricted to the 61-row common sample, and summary statistics over all 66 months.
6. ADF and KPSS tests run as a complementary pair per series rather than a single verdict, because 66 months gives low power to either test alone.
7. Candidate unusual months are flagged with a predeclared Tukey-fence rule and a fixed early/late split is recorded, both without excluding or redefining any month.
8. A closed report generator writes only from the verified statistics, diagnostics, and manifest hashes — it cannot invent a number that is not in those files.

## How we know it works

- Independent verifiers re-derive the feature mart and the descriptive package from the raw CSV and compare row counts, sample boundaries, and hashes against the run's own output, not against the generating code.
- 11 tests cover the feature mart and the descriptive/diagnostic package (`tests/test_day2_feature_mart.py`, `tests/test_day2_descriptives.py`); rerun with `PYTHONPATH=src python -m pytest tests/test_day2_feature_mart.py tests/test_day2_descriptives.py -q`.
- `python scripts/validate_day2_feature_mart.py` and `PYTHONPATH=src python scripts/validate_day2_descriptives.py --run-id 20260916T180000` both report `status: pass`.
- On real data: feature mart is 66 rows × 42 columns with a 61-row primary sample (2021-03–2026-03); the descriptive package has 234 statistic rows, 28 correlation rows, and 61 diagnostic rows across 4 figures; the raw (non-adjusted) correlation between the monthly rate change and log next-three-month sales is -0.448.

## What it does not do

- Does not estimate the primary rate-to-sales association or any coefficient — that is Gate 5 (TICKET-D2-004), still to come.
- Does not decide whether the data are stationary; ADF and KPSS disagree on roughly half the series (10 non-rejections vs. 9 rejections) and that ambiguity is recorded, not resolved.
- Does not drop or reweight the 9 flagged unusual months (2021-11, 2021-12, 2022-06, 2023-03, 2023-06 to 2023-09, 2025-05) — they stay in the sample.
- Does not use causal language anywhere; every statement in this pipeline is labelled descriptive.

## How to show it

Run `PYTHONPATH=src python scripts/validate_day2_descriptives.py --run-id 20260916T180000` and show the `"status": "pass"` JSON, then open `output/day2-analysis/20260916T180000/day2_descriptive_report.md` and the four SVGs in `output/day2-analysis/20260916T180000/figures/` next to it.

## Decisions worth knowing

- The primary common sample is capped at 61 of 66 rows because forward 3-month sums cannot be computed for the last months — this loss is structural, not a data-quality drop.
- Nominal and CPI-deflated credit series are kept under separate column names; nothing is silently deflated for you.
- Unusual months and the stationarity ambiguity are surfaced but never used to change the locked model spec — that rule is enforced by TICKET-D2-004's "hard diagnostic-downgrade" contract, not by this pipeline.
- Both gate outputs are dated `2026-09-16` (build) and committed `2026-09-17` (this session) after independent re-validation.

## Files

- Feature mart: `src/peanottsmor/analytics/day2_features.py`, `src/peanottsmor/verification/day2_features.py`
- Descriptive/diagnostic package: `src/peanottsmor/analytics/day2_descriptives.py`, `src/peanottsmor/verification/day2_descriptives.py`
- Scripts: `scripts/build_day2_feature_mart.py`, `scripts/validate_day2_feature_mart.py`, `scripts/build_day2_descriptives.py`, `scripts/validate_day2_descriptives.py`
- Tests: `tests/test_day2_feature_mart.py`, `tests/test_day2_descriptives.py`
- Tickets and status: `analysis/tickets/TICKET-D2-002-plan-dag-feature-mart.md`, `analysis/tickets/TICKET-D2-003-descriptive-diagnostics.md`, `docs/analysis/DAY2_CURRENT_STATUS.md`
- Run artifacts: `output/day2-analysis/20260916T173242/` (D2-002), `output/day2-analysis/20260916T180000/` (D2-003)
