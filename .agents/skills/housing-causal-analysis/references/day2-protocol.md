# Day 2 Protocol

## Objective

Build a defensible analytical layer for the relationship among housing-loan rates, credit
stocks, housing sales, mortgaged sales, inflation, and housing prices. The protocol is a
sequence of decision gates, not a promise that the available observational data identify a
causal effect.

## 1. Start a run

Create a run identifier in UTC or in the project timezone using `YYYYMMDDTHHMMSS`. Store
run-specific outputs under `output/day2-analysis/<run_id>/`. Keep stable, machine-readable
feature data under `data/features/` and quality reports under `data/quality/`.

Record:

- input paths and SHA-256 hashes;
- row and column counts;
- first and last month;
- code revision when a repository is available;
- Python and package versions;
- random seed, if any;
- run timestamp and timezone.

Abort modeling if the canonical input does not have 66 unique monthly rows from 2021-01 to
2026-06 or if the P0 quality report is not `pass`.

## 2. Freeze the analysis question

Write a short pre-analysis plan before fitting models. A recommended primary question is:

> How is a change in the housing-loan rate associated with subsequent mortgaged housing
> sales over a pre-specified monthly horizon, after accounting for outcome persistence,
> seasonality, inflation, and broad macro-financial conditions available in the data?

This wording is deliberately associational unless a credible source of exogenous rate
variation is established.

Candidate roles:

| Role | Preferred variable | Notes |
|---|---|---|
| Primary exposure | `housing_loan_rate_percent` | Use level or monthly change as pre-specified. |
| Primary outcome | `housing_sales_mortgaged_count` | Consider log level or annual log change. |
| Secondary outcome | Mortgage share | `100 * mortgaged sales / total sales`. |
| Mechanism/mediator | Real housing-loan stock | Do not control for it when estimating the total rate effect without explicit mediation analysis. |
| Price context | `housing_price_index` | May be outcome, confounder proxy, or mediator depending on timing. Decide before adjustment. |
| Inflation context | `cpi_2025_100` | Use for deflation and macro control; do not mix roles silently. |
| Broad credit context | Consumer-loan stock | A macro/credit condition proxy, not a universal control. |

For every question specify:

- outcome and transformation;
- exposure and transformation;
- contemporaneous or cumulative horizon;
- target population and date range;
- estimand in words and units;
- expected sign and mechanism;
- minimum effect size worth discussing;
- assumptions that would invalidate interpretation.

## 3. Build the causal graph

Start with a time-indexed edge list. Plausible edges to assess include:

- policy and funding conditions → housing-loan rate;
- policy and funding conditions → credit supply and macro demand;
- inflation and income conditions → housing demand and nominal credit;
- housing-loan rate → mortgage demand → housing-loan stock → mortgaged sales;
- housing prices ↔ housing demand, with timing made explicit;
- housing supply and construction → prices and sales;
- seasonality → total and mortgaged sales;
- macro shocks → rates, credit, prices, and sales.

The P0 dataset does not currently measure all nodes. Explicitly list missing candidates such as
policy rate, income/employment, construction/supply, exchange rate, demographic demand,
lending standards, and regulatory interventions. Decide whether additional collection is
needed before claiming identification.

Do not control for:

- a mediator when estimating a total effect;
- a collider affected by both exposure and outcome causes;
- future values or variables measured after the outcome horizon;
- a trending proxy solely because it improves fit.

## 4. Engineer features

Retain canonical columns and add derived columns with one ledger row per transformation.
Recommended candidates, subject to the pre-analysis plan:

```text
mortgaged_sales_share_pct = 100 * housing_sales_mortgaged_count / housing_sales_total_count
real_housing_loans_index = housing_loans_total_try_million / cpi_2025_100 * 100
real_consumer_loans_index = consumer_loans_total_try_million / cpi_2025_100 * 100
rate_change_pp = housing_loan_rate_percent - lag(housing_loan_rate_percent, 1)
log_mortgaged_sales = log(housing_sales_mortgaged_count)
yoy_log_mortgaged_sales = 100 * (log(y_t) - log(y_t-12))
yoy_log_real_housing_loans = 100 * (log(real_credit_t) - log(real_credit_t-12))
```

Use names that encode units and transformations. Retain missing leading values introduced by
lags or annual differences; do not fill them with zero. Prefer pre-declared lags such as 1, 3,
6, and 12 months only when the mechanism justifies them. Avoid generating every possible lag
and selecting the strongest one.

Feature checks:

- denominators are positive;
- mortgage share is within 0–100;
- logarithm inputs are positive;
- lags do not cross forward in time;
- no infinite values;
- rows lost per transformation are reported;
- units remain traceable to the source dictionary.

## 5. Describe before modeling

Produce at minimum:

- levels plot for each canonical series;
- nominal and real credit comparison;
- mortgaged sales and mortgage-share plot;
- exposure/outcome plot with clearly labeled axes;
- month-of-year summaries for sales seasonality;
- correlation table for pre-specified transformed variables;
- table of summary statistics and autocorrelation.

Annotate known policy or market regimes only from documented dates. Do not choose regime
boundaries by visually searching for the split that yields the preferred result.

## 6. Diagnose time-series properties

Evaluate:

- trend and deterministic components;
- seasonal patterns;
- autocorrelation and partial autocorrelation;
- plausible structural breaks;
- integration or stationarity using more than one diagnostic when material;
- residual serial correlation and heteroskedasticity;
- parameter stability.

ADF or KPSS tests inform modeling but do not replace graphical and economic reasoning. With
66 observations, treat borderline tests cautiously and keep the specification compact.

## 7. Estimate in layers

Use a transparent progression:

1. descriptive contemporaneous relationship;
2. autoregressive baseline for the outcome;
3. pre-specified distributed-lag model;
4. richer adjustment set justified by the graph;
5. an alternative dynamic specification if diagnostics warrant it;
6. a quasi-experimental design only if its identifying variation and assumptions are
   documented independently of the result.

Record every fitted specification in the model registry. Use HAC/Newey-West or another
justified time-series uncertainty estimator where applicable. Report coefficient scale,
confidence interval, sample size, lag structure, residual diagnostics, and fit measures.

## 8. Robustness and falsification

Pre-declare a compact robustness grid. Recommended checks:

- level change versus annual log change;
- nominal versus real housing credit;
- lag windows consistent with 1–3, 1–6, or 1–12 month mechanisms;
- inclusion/exclusion of seasonal indicators;
- exclusion diagnostics for isolated influential months, while retaining the primary full
  sample estimate;
- early/late sample stability;
- placebo leads of the exposure;
- alternative outcome: mortgage share versus mortgaged-sales count.

Do not call a result robust because one alternative remains significant. Assess direction,
magnitude, uncertainty, diagnostics, and sensitivity together.

## 9. Claim audit

For each planned headline statement, record:

- claim text;
- evidence level;
- estimand or statistic;
- model/result identifier;
- diagnostic and robustness references;
- key assumption;
- strongest alternative explanation;
- approved wording.

Downgrade or remove statements that cannot be linked to evidence. End with the most useful
next data acquisition or design improvement, not with unsupported certainty.
