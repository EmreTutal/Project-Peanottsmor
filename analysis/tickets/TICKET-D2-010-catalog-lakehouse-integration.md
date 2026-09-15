# TICKET-D2-010: Integrate the catalog/lakehouse foundation

## Status

Gate passed

## Objective

Integrate `origin/feat/catalog-series-bindings` with the complete 21-question handoff without
changing verified source values, Q01/Q02 behavior, or the local Q19 fixture contract.

## Non-goals

- Do not mark any newly data-ready question as product-supported.
- Do not replace Q01's reviewed weekly-derived housing stock with the distinct month-end series.
- Do not add inferred frequency conversions or panel aggregation.

## Approved decisions

D2-D001, D2-D002, D2-D006, D2-D007, D2-D013, D2-D027, D2-D028.

## Implementation contract

1. Preserve both handoff packages and their byte-level checksums.
2. Add reviewed dataset, series-binding, and full-v1 catalog registries.
3. Materialize series and panel tables with immutable snapshot lineage.
4. Refuse mixed grains, unnamed panel entities, unregistered series, and out-of-range data.
5. Preserve missing observations as null and retain aggregate panel rows explicitly.

## Acceptance criteria

- Day 1 validator passes with the pinned 66-row SHA-256.
- Every ready series is bound to an existing stored column or has an explicit refusal.
- All dataset snapshots pass package checksum validation.
- Q01 values match the lakehouse value for value; Q02 is unaffected.
- Panel, frequency, missing-value, entity, and refusal tests pass.
- The Q19 local HTTP fixture remains executable.

## Evidence

- `scripts/validate_day1_handoff.py`: PASS, 66 rows, 2021-01 through 2026-06.
- 54 catalog/lakehouse, series-resolution, recipe, and fixture tests: PASS.
- 21 parameterless handoff/scope tests, including the Q19 server check: PASS.

## Review and rollback

Review the merge diff against both parents. Revert the integration commit if any checksum or
Q01/Q02 parity gate later fails; do not repair a failure by rewriting expected hashes.

## Traceability

Plan 1.1; D2-D028; workplan W0.

## Blockers / open questions

None.
