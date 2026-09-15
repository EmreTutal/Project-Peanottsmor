# TICKET-D2-008: Build and freeze the sealed cross-domain benchmark

## Status
Blocked

## Context
The release claim must measure transfer to unseen datasets and at least one unseen domain
without row leakage or post-test repair.

## Objective
Produce a frozen three-domain/six-dataset benchmark, hidden Track A, and three-fold bounded
leave-one-domain-out Track B with executable gold gates.

## Non-goals
- No random row split for generalization.
- No unstructured image/text/geospatial scope in the first release.
- No tuning between sealed folds or overwriting the first official score.

## Approved design decisions
- D2-D002 — Verified Task Success Rate.
- D2-D004 — bounded multi-domain tabular task families.
- D2-D005 — hybrid hidden-dataset/domain and three-fold LODO design.
- D2-D010, D2-D013–D2-D014 — critical gates, tolerances, release threshold.
- D2-D015–D2-D027 — housing primary scenario contract.

## Inputs and dependencies
- TICKET-D2-006 and TICKET-D2-007.
- Named benchmark steward.
- Three domains, two independent datasets per domain.
- Twelve success cases and three controlled failure cases.

## Implementation contract
1. Create dataset registry, licenses/provenance, schema fingerprints, and split manifest.
2. Cover ingestion/schema, cleaning, filter/aggregate, joins/transforms, descriptive statistics,
   time-series, inference/causal guardrails, and evidence-linked reporting.
3. Isolate complete datasets and source schemas between development and hidden tests.
4. Hold one domain out in Track A and freeze three no-between-fold-tuning Track B folds.
5. Store typed gold results, tolerances, mandatory gates, failure severity, and expected
   abstentions.
6. Preserve first-run outputs and version any post-test repair.

## Deliverables
- Benchmark registry, case contracts, fixtures, gold registry, split/leakage manifest
- Track A and Track B runners
- Housing benchmark gold specification linked to plan 1.0
- Rehearsal and sealed-run documentation

## Acceptance criteria
- Exactly three domains, six datasets, fifteen cases.
- Every case has executable mandatory gates and predeclared tolerances.
- No row, dataset, schema, source, or vocabulary leakage across declared boundaries.
- Forecast cases use chronological splits.
- Controlled failures test missing/invalid/unsafe inputs and correct abstention.
- Track B has a four-hour total ceiling and no tuning between folds.

## Scientific validation
The housing case cannot award causal language. Evidence level, method eligibility, and failure
behavior are mandatory scored outputs.

## Risks and edge cases
With only fifteen cases, percentages are coarse. Report counts and case identities alongside
rates.

## Review instructions
Have the benchmark steward reproduce gold answers independently, sign the frozen manifest, and
run leakage checks before model comparison.

## Traceability
Plan 1.0; D2-D002, D2-D004–D2-D005, D2-D010, D2-D013–D2-D027.

## Blockers / open questions
A benchmark steward must be assigned; TICKET-D2-006 and TICKET-D2-007 must pass.
