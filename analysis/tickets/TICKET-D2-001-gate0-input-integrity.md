# TICKET-D2-001: Restore and freeze Day 2 input integrity

## Status
Ready

## Context
Gate 0 must pass before any modeling. The canonical workspace quality report says pass, but the
repository handoff validator currently reports seven checksum mismatches.

## Objective
Produce one verified, immutable 66-month input snapshot and a run manifest whose hashes can be
recomputed identically by a clean checkout.

## Non-goals
- No feature engineering or modeling.
- No edits to values merely to match a stored hash.
- No source substitution or EVDS consumer-credit-and-card use.

## Approved design decisions
- D2-D005 — leakage-safe data separation.
- D2-D009 — deterministic/data failures fail closed.
- D2-D015 — fixed housing benchmark population and period.
- D2-D027 — locked design version 1.0.

## Inputs and dependencies
- data/mart/p0_monthly_dataset.csv
- data/quality/p0_monthly_dataset_quality.json
- data/catalog/series_registry.csv
- team-repo/data/handoff/day1/
- Current workspace dataset SHA-256: c38d588d6e5b1dabc018a743dded9d7722a2245f4fab33a1d6e5ab3e529ab8d4
- Current workspace quality SHA-256: 0c90d2fa8fc356b69ff1194afa55c43a40e7023b96cd68f52971944e8cd746a6

## Implementation contract
1. Compare repository blobs, checked-out bytes, and canonical workspace artifacts.
2. Determine whether mismatches arise from stale manifests, line-ending conversion, or content.
3. Fix the checksum/line-ending policy without altering economic values.
4. Recompute coverage, schema, types, missingness, duplicates, positivity, and logical bounds.
5. Create a new run ID and record hashes, row/column counts, dates, code revision, environment,
   timezone, and later-used random seed.
6. Stop and escalate if economic content differs or source identity is ambiguous.

## Deliverables
- output/day2-analysis/<run_id>/input_manifest.json
- data/quality/p0_monthly_dataset_quality.json
- Reproducible checksum validation update and test evidence
- Updated data provenance note if line-ending policy changes

## Acceptance criteria
- Exactly 66 unique monthly rows from 2021-01 through 2026-06.
- Required nine columns exist with zero missing values and no duplicate months.
- Clean-checkout checksum validation returns pass.
- Canonical economic values are unchanged.
- Every input hash in the manifest matches a fresh SHA-256 computation.
- A failed condition stops D2-002 through D2-005.

## Scientific validation
Gate 0 is pass/fail. No warning-only override and no manual spreadsheet repair is permitted.

## Risks and edge cases
Git line-ending conversion can change byte hashes without changing parsed values. A deterministic
repository policy must distinguish byte identity from content equivalence and state which one
the manifest guarantees.

## Review instructions
Run the repository handoff validator, recompute hashes independently, and compare the parsed
schema and 66 monthly keys with the quality JSON.

## Traceability
Plan 1.0; D2-D005, D2-D009, D2-D015, D2-D027.

## Blockers / open questions
None.
