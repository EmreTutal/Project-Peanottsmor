# Day 2 Scope Expansion Workplan

```text
plan_version: 1.7
status: locked
decision_basis: D2-D001 through D2-D058
acceptance_target: Q01-Q21
activation_policy: verified waves; fail closed
created_at: 2026-09-15T03:33:47.4690149+03:00
aligned_at: 2026-09-16T20:43:36+03:00
phase_0_status: pass
repository_baseline: main@af5aa5a
capability_matrix: docs/analysis/CAPABILITY_MATRIX.json
capability_summary: 7 supported; 1 guardrail; 13 blocked; 0 unsupported
test_result: 1026/1026 passed; 360 subtests passed
```

## Outcome

The product will be evaluated against all 21 reviewed questions. Data readiness is not a
support claim: each question stays unsupported until its complete execution and independent
verification path passes. Existing Q01/Q02 outputs and the version 1.0 housing-analysis
specification remain regression baselines.

## Repository baseline

- `main@af5aa5a` contains the complete 21-question handoff: 19 questions are
  data-ready and Q17/Q20 are guardrail-ready.
- The catalog/series-binding and operator work is integrated on `main`. The baseline includes
  typed series/panel readers, six registered column operators, a versioned panel-HHI component,
  immutable operator lineage, independent operator verification, the safe web-document boundary,
  and verified change-point/anomaly/lagged-association tools.
- The public runtime has executable deterministic recipes for Q01, Q02, Q05, Q13, Q14, Q15,
  and Q21. Q20 has a tested clarification-then-limitation path; the four locked baseline cases
  plus all four W2 cases pass.
- The working-tree result is 1,026/1,026 tests and 360 subtests passed: 1,025 tests pass in the sandbox,
  and the single local-socket fixture test passes in an isolated permitted run.
- D2-006 through D2-009 remain the governing runtime, verification, benchmark, and release
  chain; this plan adds activation waves rather than replacing those contracts.

## Execution map

| Wave | Scope | Entry condition | Exit gate | Primary owner |
|---|---|---|---|---|
| W0 | Integrate catalog/lakehouse foundation | Complete handoff and feature branch available | **Passed:** catalog binding tests pass; Q01/Q02 values and hashes are unchanged | Backend/data integration |
| W1 | Complete locked baseline: Q01, Q02, Q20, Q21 | W0 passes | **Passed:** four locked cases have deterministic disposition, evidence, and regression tests | Runtime + verification |
| W2 | Deterministic expansion: Q05, Q13, Q14, Q15 | W1 passes | **Passed:** all four questions passed execution, evidence, fault injection, independent verification, regression, fixture evaluation, and required question-specific live gates | Runtime + QA |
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

- **Now:** work from `main@af5aa5a`; W2 has passed. D2-002 and the parallel W3/W4 activation
  work are the immediate gates. Kadir/QA should
  use the merged operator-backed baseline for further recipe work.
- **After W0:** Kadir and QA receive the capability matrix and run the four locked cases before
  broader activation.
- **Before W5 — sealed release:** an independent benchmark steward freezes gold answers, tolerances, and split
  custody; Kloudeks/infra confirms the exact model endpoint, limits, and quotas.
- Secrets, tokens, and private endpoint credentials must never enter the repository.

## Immediate next action

The remaining D01 scope decision is closed by D2-D039 without changing Q01. Q05 passed under
D2-D029; Q13 passed under D2-D030–D2-D037; Q14 passed under D2-D040–D2-D049; the integration
order is locked by D2-D038. Q15 is locked under D2-D050–D2-D058 and its panel entity, joins,
thousand/million-TL, ranking, frequency-alignment, typed-limitation, fault-injection, full
regression, and fixture gates pass. Its explicitly authorized live MIA smoke selected the
expected recipe and reached `answer` (`routing=ok`, 1/1). Q15 is active and W2 is closed;
continue W3 and W4 in parallel while D2-002 is materialized.
