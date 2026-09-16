# TICKET-D2-002: Materialize the locked plan, causal graph, and feature mart

## Status
Gate passed

## Context
Gates 1–3 translate the result-blind design into executable features without changing the
canonical dataset.

## Objective
Produce an approved-plan-equivalent causal specification and leakage-free feature matrix for
the primary and pre-declared secondary analyses.

## Non-goals
- No fitted coefficients, model ranking, outlier deletion, or imputation.
- No post-exposure housing-loan-stock adjustment in the primary model.
- No new lag search.

## Approved design decisions
- D2-D015–D2-D019 — question, horizon, transformation, pathway, controls.
- D2-D022 — bounded robustness features.
- D2-D025 — negative expected direction and contradiction rule.
- D2-D026 — direct next-three-month total endpoint.
- D2-D027 — locked version 1.0.

## Inputs and dependencies
- TICKET-D2-001 must pass.
- Locked decision register and new input manifest.
- Canonical monthly dataset and series registry.

## Implementation contract
1. Write analysis/plans/day2_analysis_plan.md and a time-indexed DAG/edge list.
2. Classify every variable as exposure, outcome, confounder proxy, mediator, sensitivity
   control, seasonality term, or unavailable confounder.
3. Create rate_change_pp, log mortgaged sales, lagged log outcome, Fourier sine/cosine terms,
   lagged monthly log CPI change, and lagged monthly log change in real consumer loans.
4. Create forward_mortgaged_sales_total_1_3 and its natural log from t+1 through t+3.
5. Create only pre-declared robustness features: 1–6 total, aggregate mortgage share,
   year-over-year comparable three-month total, lagged housing-price growth, and lagged real
   housing-loan-stock growth.
6. Preserve leading/trailing missing values caused by lags and leads; never fill with zero.
7. Write a machine-readable transformation ledger and feature-quality report.

## Deliverables
- analysis/plans/day2_analysis_plan.md
- analysis/plans/day2_causal_edges.csv
- data/features/day2_feature_matrix.csv
- data/quality/day2_feature_quality.json
- output/day2-analysis/<run_id>/transformation_ledger.csv

## Acceptance criteria
- Primary common sample is no larger than 61 rows and every lost row has a formula-based reason.
- All log inputs and denominators are positive; mortgage share remains within 0–100.
- All t-1 controls use only information dated before exposure t.
- The primary forward total equals the row-wise sum of t+1, t+2, and t+3 sales.
- Reruns are byte-stable apart from documented timestamps.
- Feature-quality status is pass before D2-003 or D2-004 proceeds.

## Scientific validation
The DAG lists unmeasured policy, income/employment, supply, exchange-rate, expectations,
regulation, and lending-standard causes. Identification remains adjusted association.

## Risks and edge cases
End-of-sample forward totals are structurally missing. BDDK month-end stocks and EVDS monthly
flows must not be silently treated as identical observation timing.

## Review instructions
Recompute every derived column from canonical inputs and audit five randomly selected months
plus all boundary months.

## Traceability
Plan 1.0; D2-D015–D2-D019, D2-D022, D2-D025–D2-D027.

## Blockers / open questions
None. TICKET-D2-001 passed and D2-002 was independently verified.

## Gate result

- Run: `20260916T171738`
- Canonical input: 66 rows, 2021-01–2026-06,
  SHA-256 `27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5`
- Feature mart: 66 rows, 42 columns; quality status `pass`
- Primary common sample: 61 rows, 2021-03–2026-03
- Independent audit: five fixed random months and all seven boundary months passed
- Automated tests: `tests/test_day2_feature_mart.py`
- Full repository suite: 661 tests and 360 subtests passed
- No model was fitted and no primary specification was changed.
