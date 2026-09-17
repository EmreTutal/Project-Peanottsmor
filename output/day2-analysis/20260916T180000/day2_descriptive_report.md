# Day 2 Descriptive Evidence and Pre-Model Diagnostics

Run `20260916T180000` | Period 2021-01–2026-06 | Evidence level: **descriptive**

No primary exposure coefficient is estimated in this report. All 66 months remain in the feature mart; the locked primary common sample contains 61 exposure months.

## Descriptive snapshot

- The housing-loan rate ranged from 17.10% to 44.72% (mean 30.47%).
- Monthly mortgaged sales ranged from 5,668 to 48,262 (mean 20,720).
- The mortgaged-sales share ranged from 4.43% to 26.69% (mean 15.97%).
- In the locked 61-row common sample, the descriptive correlation between monthly rate change and the log next-three-month sales total is -0.448; this is not an adjusted or causal estimate.
- Nominal and CPI-deflated credit stocks are shown under separate labels and scales.

## Pre-model diagnostics

ADF/KPSS checks produced 10 unit-root non-rejections and 9 stationarity rejections across level/trend views. Small-sample disagreement is treated as diagnostic ambiguity, not as permission to change the locked model.
Candidate unusual months under predeclared Tukey fences: 2021-11, 2021-12, 2022-06, 2023-03, 2023-06, 2023-07, 2023-08, 2023-09, 2025-05. Every flagged month is retained.
The fixed early/late split is 2021-01–2023-09 versus 2023-10–2026-06; no breakpoint was selected from the outcome.

## Interpretation boundary

These artifacts describe levels, transformations, persistence, seasonality, and possible instability. They do not establish an adjusted association, prediction improvement, or causal effect. D2-004 may proceed only under the locked specification and its hard diagnostic-downgrade rule.

## Machine-readable evidence

- `descriptive_statistics.csv`
- `correlation_table.csv`
- `diagnostics.csv`
- `figures/`
