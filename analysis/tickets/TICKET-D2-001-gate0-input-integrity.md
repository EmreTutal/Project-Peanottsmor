# TICKET-D2-001: Restore and freeze Day 2 input integrity

## Status
Gate passed; downstream work unblocked

## Context
Gate 0 must pass before any modeling. A fresh checkout synchronized with `origin/main` now
passes the repository validator; the earlier mismatch came from an old Windows checkout whose
tracked handoff files had CRLF-converted bytes.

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
- Canonical packaged dataset SHA-256: 27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5
- The L3 Q03 `dataset_sha256` pin matches the canonical packaged dataset hash.
- `input_manifest.json` intentionally records the original upstream `data/mart` artifact hash,
  not the packaged handoff copy.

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

## Verification record

The repository validator was run in a fresh detached checkout after synchronizing this branch
with `origin/main` and returned:

```text
PASS: 66 rows, 2021-01 through 2026-06, sha256=27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5
```

The validator checks the nine-column schema, complete ordered month sequence, uniqueness,
missingness, numeric parsing, positivity, logical bounds, package checksums, manifest integrity
status, and quality-report statuses. `.gitattributes` now preserves byte identity for
`data/handoff/day1/**`. Gate 0 therefore passes and D2-002 may begin.

## Risks and edge cases
Git line-ending conversion can change byte hashes without changing parsed values. Anyone seeing
the old mismatch should pull the latest branch and validate from a fresh checkout rather than
editing the dataset, checksums, or `input_manifest.json`.

## Review instructions
Run the repository handoff validator, recompute hashes independently, and compare the parsed
schema and 66 monthly keys with the quality JSON.

## Traceability
Plan 1.0; D2-D005, D2-D009, D2-D015, D2-D027.

## Blockers / open questions
None.
