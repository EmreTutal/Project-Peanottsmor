# Day 2 Ticket Index

Design version: **1.7 (locked)**
Created: **2026-09-13T21:16:49.4888311+03:00**
Aligned baseline: **`main@PENDING_MERGE_COMMIT` (2026-09-17)**
Current capability source: **`docs/analysis/CAPABILITY_MATRIX.json`**
Current capability summary: **7 supported, 1 guardrail, 13 blocked, 0 unsupported**
Verified tests: **1,048/1,048 passed; 360 subtests passed**

These tickets are local implementation drafts derived from approved decisions D2-D001 through
D2-D063. D2-D020 is preserved as superseded by D2-D026.

## Execution order

| Ticket | Workstream | Current status | Depends on |
|---|---|---|---|
| TICKET-D2-001 | Input integrity and provenance | Gate passed | — |
| TICKET-D2-002 | Analysis plan, causal graph, feature mart | Gate passed | D2-001 |
| TICKET-D2-003 | Descriptive evidence and pre-model diagnostics | Gate passed | D2-002 |
| TICKET-D2-004 | Primary model and inference | Ready with hard diagnostic-downgrade rule | D2-002, D2-003 |
| TICKET-D2-005 | Robustness, claim audit, report | Blocked | D2-004 |
| TICKET-D2-006 | Typed agent runtime and guarded tools | Ready | — |
| TICKET-D2-007 | Deterministic verification and evidence UI contract | Blocked | D2-006 |
| TICKET-D2-008 | Sealed cross-domain benchmark | Blocked | D2-006, D2-007, benchmark steward |
| TICKET-D2-009 | Model bake-off and release gate | Blocked | D2-008, Kloudeks model/quota list |
| TICKET-D2-010 | Catalog/lakehouse branch integration | Gate passed | D2-001 |
| TICKET-D2-011 | Locked baseline completion (Q20/Q21) | Gate passed | D2-010 |
| TICKET-D2-012 | Deterministic question wave (Q05/Q13-Q15) | Gate passed | D2-011; per-question verifier contracts |
| TICKET-D2-013 | Analytical-operator wave (Q03/Q04/Q06-Q12/Q16) | Blocked | D2-012, D2-007 |
| TICKET-D2-014 | URL/file-boundary wave (Q17-Q20) | In progress: boundary landed, activation blocked | live search; Q17-Q19 recipe/evidence smoke |
| TICKET-D2-015 | Sealed 21-question release gate | Blocked | D2-008, D2-009, D2-013, D2-014 |

## Parallel start

D2-002 and D2-003 have passed; D2-004 may start under the locked hard diagnostic-downgrade rule
while D2-006 proceeds in parallel. Do not run the sealed benchmark before its fixtures, split
manifest, and gold answers are frozen.

## Gate 0 result

The repository validator passes in a fresh checkout synchronized with `origin/main`:

```text
PASS: 66 rows, 2021-01 through 2026-06, sha256=27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5
```

This hash matches both `CHECKSUMS.sha256` and the L3 Q03 fixture pin. An old checkout may retain
CRLF-converted bytes; pull the latest branch and use a fresh checkout if the validator still
reports mismatches. `input_manifest.json` records the original upstream artifact and its
different hash is intentional. Do not rewrite it to match the packaged dataset.

## Ownership and external inputs needed

- **Data-analysis owner:** D2-002 and D2-003 passed; start D2-004 without revising the locked model from the descriptive results.
- **Backend / agent-runtime engineer:** take D2-006 now.
- **Verification / QA engineer:** prepare for D2-007 after D2-006 contracts stabilize.
- **Independent benchmark steward:** own hidden splits and gold answers for D2-008.
- **Kloudeks / infrastructure liaison:** provide exact model IDs, quotas, endpoint/auth flow,
  concurrency, context, latency, and hardware constraints for D2-009; never commit secrets.
- **Repository maintainer (Emre):** keep `main`, the status document, workplan, ticket index,
  and capability matrix aligned after every gate transition.

Current status and critical path: `docs/analysis/DAY2_CURRENT_STATUS.md`. Per-question current
status is read only from `docs/analysis/CAPABILITY_MATRIX.json`; historical fixture scope is not
a current support claim.

## Version 1.7 activation rule

D2-D028 makes Q01-Q21 the acceptance target, not an immediate support claim. Execute
TICKET-D2-010 through TICKET-D2-015 in order of their dependencies. A question enters the
supported set only when its own execution, evidence, and independent verification gates pass.
D2-D029 activates Q05 after direct BDDK total reconciliation; this advances W2 but does not
imply that W2 is complete. D2-D030–D2-D037 activate Q13, and D2-D038 requires the
operator-backed integration baseline to pass before Q14 design and implementation.
D2-D039 preserves Q01's weekly-last-observation definition and closes its separate live-source
acceptance record without rebaselining Q01/Q02/Q21. D2-D040–D2-D049 activate Q14 with exact
endpoint/deflator alignment, separate credit and deposit rankings, and typed TÜİK robustness.
D2-D050–D2-D063 activate Q15 with a complete domestic panel, endpoint-union tracking, CR10/HHI,
bounded broad-exposure robustness, map limitations, and descriptive claim gates. Its execution,
evidence, and independent verification gates pass; live MIA routing has not yet been measured
for it separately. W2 is complete.
