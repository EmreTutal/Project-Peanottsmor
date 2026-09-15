# TICKET-D2-004: Estimate the primary three-month association and horizon path

## Status
Blocked

## Context
Gate 5 implements D2-D026's repaired cumulative estimand and preserves local projections only
as secondary timing evidence.

## Objective
Estimate one primary adjusted association with next-three-month total mortgaged sales and three
secondary horizon-specific associations, with conservative time-series inference.

## Non-goals
- No causal effect claim, ARDL/ECM, model fishing, or random train/test split.
- No substitution of a narrower confidence interval after seeing results.
- No implementation of superseded D2-D020 as the primary scalar.

## Approved design decisions
- D2-D015–D2-D019 — estimand inputs and core adjustment set.
- D2-D021 — matched baseline, HAC, two-layer inference, hard downgrade.
- D2-D023–D2-D026 — threshold, wording, direction, repaired endpoint.
- D2-D027 — locked version 1.0.

## Inputs and dependencies
- Passing TICKET-D2-002 feature mart and TICKET-D2-003 diagnostics.

## Implementation contract
1. Fit the exposure-free matched baseline with persistence, Fourier seasonality, lagged CPI
   change, and lagged real-consumer-credit change.
2. Fit the primary model for log of t+1:t+3 total sales using rate_change_pp at t and identical
   t-1 controls.
3. Fit secondary log-sales local projections for h=1, 2, and 3 on a documented common sample.
4. Use small-sample-corrected Newey–West/HAC inference; predeclare maxlags=3 for the overlapping
   primary endpoint and maxlags=h+1 for each horizon.
5. Back-transform the primary coefficient and interval with 100*(exp(value)-1).
6. Run a fixed-seed dependence-preserving bootstrap with 2,000 successful replications and
   record its interval beside, not instead of, the HAC interval.
7. Register baseline, primary, secondary, failed, and rejected specifications.

## Deliverables
- output/day2-analysis/<run_id>/model_registry.csv
- output/day2-analysis/<run_id>/model_results.csv
- Updated diagnostics.csv
- Reproducible primary-model script and tests

## Acceptance criteria
- Primary model uses at most the 61 leakage-free rows created by TICKET-D2-002.
- Design matrix has full rank and all reported estimates/intervals are finite.
- Primary headline eligibility is false if hard diagnostics fail.
- Stored results retain unrounded values, sample dates, n, units, and interpretation scope.
- Independent reference calculations reproduce design matrix and point estimates within
  D2-D013 tolerances.
- Bootstrap seed, method, block rule, successful replication count, and failures are recorded.

## Scientific validation
A 5% practically meaningful result is supported only when the entire 95% interval lies beyond
-5% or +5%. The expected direction is negative. A positive or unstable result is reported as
contradictory/sensitive, never repaired by changing the model.

## Risks and edge cases
Overlapping forward outcomes induce serial dependence. Small-sample intervals may be wide;
inconclusive is an allowed and expected output.

## Review instructions
Rebuild the design matrices independently, reproduce coefficients and HAC intervals, and trace
each result row to plan 1.0 and the feature ledger.

## Traceability
Model IDs: HSG-BASE-001, HSG-CUM-001, HSG-LP-H1-001, HSG-LP-H2-001, HSG-LP-H3-001.
Decisions: D2-D015–D2-D019, D2-D021, D2-D023–D2-D027.

## Blockers / open questions
TICKET-D2-002 and TICKET-D2-003 must pass.
