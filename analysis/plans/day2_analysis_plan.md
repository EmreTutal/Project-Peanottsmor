# Day 2 Housing-Finance Pre-Analysis Plan

```text
plan_version: 1.0
design_version: 1.0
design_status: locked
evidence_goal: adjusted association
canonical_input: data/handoff/day1/p0_monthly_dataset.csv
canonical_input_sha256: 27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5
population: Türkiye national monthly housing-finance observations
window: 2021-01 through 2026-06
author: Codex with user-owned decisions D2-D015 through D2-D027
materialized_at: 2026-09-16
```

This plan materializes the result-blind decisions approved before model fitting. It must not be
silently replaced after results are observed. Any substantive revision requires a dated,
user-approved amendment in the decision register.

## Research question and evidence goal

Primary question: In Türkiye's monthly data, how is a one-percentage-point increase in the
monthly change of the housing-loan rate at month `t` associated with total mortgaged housing
sales during `t+1` through `t+3`, after the pre-specified adjustment set?

The goal is explanatory dynamic association, not forecasting or causal-effect identification.
The strongest permitted evidence label is **adjusted association**. Policy/funding conditions,
income and employment, housing supply, exchange rates, expectations, regulation, and lending
standards are not adequately measured, and no exogenous rate variation has been established.

## Primary specification

| Element | Locked definition |
|---|---|
| Unit | National calendar month |
| Exposure | `rate_change_pp = housing_loan_rate_percent[t] - housing_loan_rate_percent[t-1]` |
| Primary outcome | `log(sum(mortgaged_sales[t+1:t+3]))` |
| Estimand | Adjusted percentage association between a `+1` percentage-point monthly rate change and the direct next-three-month total, reported as `100 * (exp(beta) - 1)` |
| Primary horizon | Cumulative `t+1` through `t+3` |
| Expected direction | Negative |
| Primary model | One parsimonious regression of the direct aggregate endpoint on the exposure and locked controls |
| Uncertainty | Small-sample-corrected HAC/Newey-West for the overlapping endpoint; fixed-seed moving-block bootstrap as corroboration |
| Claim ceiling | Adjusted association; causal verbs prohibited |

The primary common sample is expected to contain 61 rows, from exposure months 2021-03
through 2026-03. The first two months lack two-period histories required by the lagged monthly
change controls; the last three months lack the complete forward outcome. These are structural
missing values and will not be imputed.

## Secondary outcomes

Three local-projection-style horizon regressions use
`log(mortgaged_sales[t+1])`, `log(mortgaged_sales[t+2])`, and
`log(mortgaged_sales[t+3])` as secondary timing evidence. They do not replace the direct
three-month aggregate endpoint and their coefficients must not be summed and described as a
percentage change in arithmetic total sales.

## Adjustment set and causal roles

| Variable | Timing | Role | Primary policy |
|---|---|---|---|
| `rate_change_pp` | `t` | Exposure | Include |
| `lag1_log_mortgaged_sales` | `t-1` | Outcome persistence and pre-exposure demand-state proxy | Include |
| `season_sin_annual`, `season_cos_annual` | known at `t` | Deterministic seasonality | Include |
| `lag1_monthly_log_cpi_change_pct` | change ending at `t-1` | Inflation/common-condition proxy | Include |
| `lag1_monthly_log_real_consumer_loans_change_pct` | change ending at `t-1` | Broad credit/demand proxy | Include |
| Contemporaneous/future housing-loan stock | `t` or later | Mediator/possible collider | Prohibited |
| `lag1_monthly_log_housing_price_index_change_pct` | change ending at `t-1` | Housing-demand/price-state proxy | Robustness only |
| `lag1_monthly_log_real_housing_loans_change_pct` | change ending at `t-1` | Prior housing-credit condition; may reflect earlier exposure | Robustness only |

The machine-readable time-indexed graph is
[`day2_causal_edges.csv`](day2_causal_edges.csv). It marks unavailable common causes explicitly
and therefore does not claim conditional exchangeability.

## Transformations and time availability

The executable ledger is generated under
`output/day2-analysis/<run_id>/transformation_ledger.csv`. Monetary stocks retain their nominal
columns and gain separately named 2025-price real versions using `stock / CPI * 100`. Monthly
log changes are calculated before lagging. No centered windows, full-sample scaling, random
splits, interpolation, winsorization, or zero-filling are permitted.

Annual seasonality is represented by one sine/cosine pair. The fixed stability split divides
the 66-month window into equal chronological halves: early is 2021-01–2023-09 and late is
2023-10–2026-06. The split is not selected from fitted results.

## Model progression

1. Descriptive exposure/outcome relationship; no inferential claim.
2. Matched exposure-free baseline with exactly the same persistence, seasonality, and macro
   controls as the primary model.
3. Primary direct aggregate-endpoint specification.
4. Secondary `t+1`, `t+2`, and `t+3` horizon-path specifications.
5. Pre-declared robustness and falsification models only.

No random train/test split or result-driven model ranking is allowed. A predictive claim would
require a separate time-ordered design.

## Diagnostics and hard failure responses

Gate 5 must assess design rank, effective sample size, residual serial correlation,
heteroskedasticity, influential observations, parameter stability, trend/non-stationarity risk,
and the bootstrap's convergence and usable replicate count. HAC bandwidth must be documented
and tied to the endpoint's overlap; it may not be selected to obtain a preferred interval.

If the design is rank-deficient, the effective sample is inadequate, material residual
dependence remains, estimates are unstable, or the bootstrap fails, the numerical headline is
withheld and the result is labelled `diagnostic_failed`/exploratory. Descriptive evidence may
still be reported.

## Locked robustness and falsification grid

1. Replace the primary 1–3 total with the 1–6 total.
2. Replace the outcome with aggregate 1–3 mortgage share.
3. Replace the outcome transformation with the year-over-year comparable 1–3 total.
4. Add lagged housing-price growth and lagged real housing-loan-stock growth.
5. Test future rate-change leads as placebos; they are prohibited from the primary model.
6. Run leave-one-month-out influence and the fixed early/late stability comparison while
   retaining all months in the primary full-sample estimate.

This grid is closed. It must not be expanded after seeing coefficients and no robustness model
may silently replace the primary specification.

## Practical importance and contradiction rules

A 5% exact back-transformed change in the direct next-three-month total per `+1` percentage
point rate increase is the pre-specified smallest effect size of interest. Direction and
magnitude are supported only if the entire 95% interval lies beyond `-5%` or `+5%`. A point
estimate beyond 5% with an interval crossing that boundary is `suggestive_but_uncertain`;
otherwise the result is small or inconclusive.

A supported positive association, a material future-rate placebo relationship, or sign reversal
across central robustness checks contradicts the simple borrowing-cost mechanism. Such evidence
must be reported, not used to redefine the hypothesis.

## Exclusion and missing-value rules

- Do not delete or winsorize observations because they weaken a result.
- Do not impute structural leading or trailing missing values.
- Do not use contemporaneous or future housing-credit stocks as controls.
- Do not treat BDDK month-end stocks as if they had the same timing as EVDS monthly flows.
- Exclusion of a corrupt observation requires source evidence, a preserved decision entry, and
  a user-approved plan amendment; no such exclusion is approved in version 1.0.

## Claim template

If all diagnostic, robustness, and practical-importance rules pass, the maximum wording is:

> In Türkiye's 2021-01–2026-06 monthly data, a one-percentage-point monthly increase in the
> housing-loan rate was associated with an estimated X% change in total mortgaged sales over
> the following three months after the pre-specified adjustments (95% CI: L to U).

Every use must add that unmeasured policy, income/employment, supply, exchange-rate,
expectations, regulation, and lending-standard factors prevent a causal interpretation.

## Revision rule

New source evidence, an invalid transformation, a failed identification assumption, or an
infeasible diagnostic may motivate an amendment. The amendment must state its impact, preserve
version 1.0, receive explicit user approval, and be registered before the revised model is fit.
An inconvenient coefficient or wide interval is not a valid reason to revise this plan.

## Decision traceability

This plan implements D2-D015–D2-D019, D2-D021–D2-D027. D2-D020 is superseded by D2-D026.
The canonical register is
[`docs/analysis/DAY2_DESIGN_DECISIONS.md`](../../docs/analysis/DAY2_DESIGN_DECISIONS.md).
