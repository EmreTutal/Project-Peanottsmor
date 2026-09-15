# TICKET-D2-003: Produce descriptive evidence and pre-model diagnostics

## Status
Blocked

## Context
Gate 4 describes the data and time-series properties before fitted results are allowed to
influence interpretation.

## Objective
Create reproducible descriptive tables, figures, and diagnostic evidence that characterize
levels, transformations, seasonality, persistence, and potential instability.

## Non-goals
- No model-family change, result-selected breakpoint, causal conclusion, or row deletion.
- No primary coefficient estimation.

## Approved design decisions
- D2-D015–D2-D019 — variables, timing, transformation, controls.
- D2-D022 — pre-declared influence and stability scope.
- D2-D024–D2-D025 — claim ceiling and contradiction logic.
- D2-D027 — locked version 1.0.

## Inputs and dependencies
- Passing outputs from TICKET-D2-002.

## Implementation contract
1. Produce canonical level plots with units, period, definition, and source.
2. Compare nominal and CPI-deflated credit stocks.
3. Plot mortgaged sales, total sales, mortgage share, rate level, and rate change.
4. Report month-of-year summaries and Fourier representation diagnostics.
5. Produce summary statistics, lag autocorrelations, and pre-specified correlation tables.
6. Run ADF and KPSS as complementary diagnostics where material; record ambiguity.
7. Flag candidate influential months and fixed early/late stability windows without excluding
   or redefining them.

## Deliverables
- output/day2-analysis/<run_id>/descriptive_statistics.csv
- output/day2-analysis/<run_id>/diagnostics.csv
- output/day2-analysis/<run_id>/figures/
- A short descriptive section for the final report

## Acceptance criteria
- Every figure names variable, unit, transformation, source, and 2021-01–2026-06 period.
- Nominal and real series are never mixed under the same label.
- Diagnostic rows include statistic, value, reference/threshold, status, and interpretation.
- No breakpoint or exclusion is selected from the outcome to improve a later coefficient.
- All unusual observations remain in the feature mart.

## Scientific validation
Descriptions use descriptive language only. Stationarity tests inform diagnostics but do not
automatically authorize ARDL/ECM or causal language.

## Risks and edge cases
With 66 months, seasonal and unit-root tests have low power. Visual and economic evidence must
remain visible beside test statistics.

## Review instructions
Regenerate all artifacts from the feature mart and verify figure labels against the series
registry.

## Traceability
Plan 1.0; D2-D015–D2-D019, D2-D022, D2-D024–D2-D025, D2-D027.

## Blockers / open questions
TICKET-D2-002 must pass.
