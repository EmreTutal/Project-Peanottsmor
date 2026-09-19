# Day 2 Scope Expansion Workplan: frozen phase-0 baseline (17 September 2026)

> **Frozen record.** This file is the phase-0 baseline of 17 September 2026 and is kept because
> `tests/test_capability_matrix.py::test_matrix_pins_the_phase_zero_repository_baseline` asserts
> strings in the block below. It is not the current state. The narrative sections (position,
> critical paths, team needs, next actions) were removed on 19 September; they are summarized in
> [`docs/HISTORY.md`](../HISTORY.md), and what is still open is in
> [`docs/OPEN_WORK.md`](../OPEN_WORK.md). Per-question status is read only from
> [`CAPABILITY_MATRIX.json`](CAPABILITY_MATRIX.json). Do not edit the block without changing the
> test in the same commit.

```text
plan_version: 1.7
status: locked
decision_basis: D2-D001 through D2-D063
acceptance_target: Q01-Q21
activation_policy: verified waves; fail closed
created_at: 2026-09-15T03:33:47.4690149+03:00
aligned_at: 2026-09-17T00:00:00+03:00
phase_0_status: pass
repository_baseline: main@8082a7d
capability_matrix: docs/analysis/CAPABILITY_MATRIX.json
capability_summary: 9 supported; 2 guardrail; 10 blocked; 0 unsupported
baseline_test_result: 1,048/1,048 passed; 360 subtests passed
current_worktree_test_result: 1,310 passed, 6 skipped, 2 failed; 361 subtests passed (measured 2026-09-18 on main@c9c09ce plus Emir's uncommitted P2 work; the 2 failures are the known Q19 narrow-eval fixture-wiring gap recorded in Reports/2026-09-18_t14-clean-install-verification.md; live Search/Q17/Q18/OCR/Q19 public URL opt-in)
```

## Execution map

| Wave | Scope | Entry condition | Exit gate | Primary owner |
|---|---|---|---|---|
| W0 | Integrate catalog/lakehouse foundation | Complete handoff and feature branch available | **Passed:** catalog binding tests pass; Q01/Q02 values and hashes are unchanged | Backend/data integration |
| W1 | Complete locked baseline: Q01, Q02, Q20, Q21 | W0 passes | **Passed:** four locked cases have deterministic disposition, evidence, and regression tests | Runtime + verification |
| W2 | Deterministic expansion: Q05, Q13, Q14, Q15 | W1 passes | **Passed:** all four questions passed execution, evidence, fault injection, independent verification, regression, and fixture evaluation; live routing is measured separately per question | Runtime + QA |
| W3 | Analytical operators: Q03, Q04, Q06-Q12, Q16 | W2 passes | Change, anomaly, and associational outputs pass method/claim gates and time-order checks | Analysis + QA |
| W4 | URL/file boundary: Q17-Q20 | W2 passes; safe fetch contracts exist | File-type routing, provenance, OCR/PDF/Excel checks, and conflict refusals pass | Backend + QA |
| W5 — sealed release | Sealed Q01-Q21 release evaluation | W3 and W4 pass | Mandatory verified-task gates pass with no unsupported capability claim | Benchmark steward |

W3 and W4 may run in parallel after their entry conditions. W5 — sealed release is the only point at which the
repository may claim full 21-question support.

Status after 19 September: W0, W1, W2 and W4 passed. Of W3, Q03, Q04 and Q09 have recipes and
rehearsal records but are still `blocked` in the matrix; Q08 is open; Q06, Q07, Q10-Q12 and Q16
were cut. The W5 sealed release was never run (no benchmark steward).

## Cross-cutting rules

1. Preserve immutable source snapshots, checksums, series identity, units, frequency, panel
   entity axes, nulls, and transformation lineage.
2. Never infer a frequency conversion, stock/flow rule, panel entity, or causal interpretation
   from a prompt alone; use reviewed registry policy or refuse.
3. Deterministic recomputation, not model fluency or tool success, decides numerical validity.
4. Q01/Q02 are parity anchors. Any changed published value stops the integration.
5. Q03/Q06/Q07/Q10 and related analytical questions retain the adjusted-association ceiling
   unless a separately approved identification design exists.
6. Every wave updates the single canonical `docs/analysis/CAPABILITY_MATRIX.json` with
   `supported`, `guardrail`, `blocked`, or `unsupported` status and the evidence for that status.

## Stop conditions

- Dataset or catalog checksum mismatch.
- A ready series has no reviewed binding, or a binding points to a missing column.
- Mixed frequencies, panel entities, stock/flow semantics, or units are combined without an
  explicit reviewed transformation.
- Q01/Q02 parity changes.
- A mandatory numerical, lineage, method, permission, or claim-language gate fails.
- A sealed benchmark answer or hidden split becomes visible to the component being tuned.
