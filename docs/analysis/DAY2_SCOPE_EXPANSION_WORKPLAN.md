# Day 2 Scope Expansion Workplan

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

## Outcome

The product will be evaluated against all 21 reviewed questions. Data readiness is not a
support claim: each question stays unsupported until its complete execution and independent
verification path passes. Existing Q01/Q02 outputs and the version 1.0 housing-analysis
specification remain regression baselines.

## Repository baseline

- `main@8082a7d` contains the complete 21-question handoff: 19 questions are
  data-ready and Q17/Q20 are guardrail-ready.
- The catalog/series-binding and operator work is integrated on `main`. The baseline includes
  typed series/panel readers, six registered column operators, immutable operator lineage,
  independent operator verification, the safe web-document boundary, and verified
  change-point/anomaly/lagged-association tools, alongside the Day 2 scientific-analysis
  feature mart (D2-002) and descriptive-diagnostics package (D2-003).
- The public runtime at the pinned baseline has executable deterministic recipes for Q01, Q02,
  Q05, Q13, Q14, Q15, and Q21. Q20 has a tested clarification-then-limitation path; the four
  locked baseline cases plus all four W2 cases pass.
- Baseline test result: 1,048/1,048 passed; 360 subtests passed.
- D2-006 through D2-009 remain the governing runtime, verification, benchmark, and release
  chain; this plan adds activation waves rather than replacing those contracts.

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

## Team coordination points

- **Now:** the Day 2 scientific branch merged into `main`; W2 is complete under D2-D063, and
  D2-002/D2-003 have passed. Backend/QA should stabilize D2-007 so W3 can begin, while safe-fetch
  owners may prepare W4; Kadir/QA should use the merged operator-backed baseline for further
  recipe work.
- **After W0:** Kadir and QA receive the capability matrix and run the four locked cases before
  broader activation.
- **Before W5 — sealed release:** an independent benchmark steward freezes gold answers, tolerances, and split
  custody; Kloudeks/infra confirms the exact model endpoint, limits, and quotas.
- Secrets, tokens, and private endpoint credentials must never enter the repository.

## Immediate next action

The remaining D01 scope decision is closed by D2-D039 without changing Q01. Q05 passed under
D2-D029; Q13 passed under D2-D030–D2-D037; Q14 passed under D2-D040–D2-D049; the integration
order is locked by D2-D038. Q15 is locked under D2-D050–D2-D063 and its panel entity, joins,
thousand/million-TL, endpoint-union ranking, frequency-alignment, typed-limitation,
fault-injection, and full regression gates pass; live MIA routing has not yet been measured for
it separately. W2 is closed. D2-002 and D2-003 are materialized; continue with W3 only after
D2-007 supplies the shared analytical verification/evidence contract, and W4 in parallel once
safe fetch, OCR, PDF, and Excel boundary contracts exist.
