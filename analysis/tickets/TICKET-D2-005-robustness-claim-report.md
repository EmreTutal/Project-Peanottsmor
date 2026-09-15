# TICKET-D2-005: Execute robustness, audit claims, and publish the Day 2 report

## Status
Blocked

## Context
Gates 6–7 determine whether the primary adjusted association is stable enough to discuss and
enforce the result-dependent wording policy.

## Objective
Produce the bounded robustness table, falsification evidence, claim audit, and final auditable
housing-analysis report.

## Non-goals
- No open-ended multiverse, significance hunting, silent outlier removal, or causal verbs.
- No new primary specification after viewing results.

## Approved design decisions
- D2-D022 — exact six-part robustness grid.
- D2-D023 — 5% minimum-effect rule.
- D2-D024 — adjusted-association ceiling and withholding policy.
- D2-D025 — negative expected direction and contradiction evidence.
- D2-D026–D2-D027 — direct aggregate endpoint and locked version.

## Inputs and dependencies
- Passing or explicitly diagnostic-failed outputs from TICKET-D2-004.

## Implementation contract
1. Run the secondary 1–6 month direct-total endpoint.
2. Run aggregate mortgage share over t+1:t+3 as an alternative outcome.
3. Run the year-over-year comparable three-month-total transformation.
4. Add lagged housing-price growth and lagged real-housing-loan growth as the richer adjustment
   set without replacing the primary core.
5. Run pre-specified future-rate/past-outcome placebo checks.
6. Run leave-one-month-out influence and fixed early/late-sample stability comparisons while
   retaining every month in the primary estimate.
7. Assess direction, magnitude, interval, and diagnostics jointly.
8. Build claim_audit.csv and day2_analysis_report.md with result-dependent wording.

## Deliverables
- output/day2-analysis/<run_id>/robustness_results.csv
- output/day2-analysis/<run_id>/claim_audit.csv
- output/day2-analysis/<run_id>/day2_analysis_report.md
- Final supporting figures and limitations statement

## Acceptance criteria
- Exactly the approved robustness families are labeled confirmatory; extra exploration, if any,
  is segregated and disclosed.
- No full-sample primary observation is deleted.
- Every claim resolves to a current model row, diagnostic row, robustness row, and source.
- If D2-D021 diagnostics fail, no numerical headline is emitted.
- If the 5% interval rule fails, wording is small/inconclusive or suggestive but uncertain.
- Report states period, contrast, horizon, controls, uncertainty, evidence level, and missing
  confounders beside the main result.

## Scientific validation
Placebo or central sign reversal weakens the mechanism. Robustness never upgrades the evidence
above adjusted association.

## Risks and edge cases
Subsamples and 1–6 horizons will be imprecise. A crossing of p=0.05 alone must not determine
the conclusion.

## Review instructions
Regenerate the report from machine-readable artifacts and audit every headline through
claim_audit.csv.

## Traceability
Plan 1.0; D2-D022–D2-D027; primary model HSG-CUM-001.

## Blockers / open questions
TICKET-D2-004 must complete; diagnostic failure is an allowed report outcome, not permission to
change the design.
