# Day 2 Ticket Index

Design version: **1.7 (locked)**
Created: **2026-09-13T21:16:49.4888311+03:00**
Aligned baseline: **`main@8082a7d` (2026-09-17)**
Current capability source: **`docs/analysis/CAPABILITY_MATRIX.json`**
Current capability summary: **9 supported, 2 guardrail, 10 blocked, 0 unsupported**
Verified tests: **1,269/1,269 passed; 361 subtests passed**

> **Frozen index.** The header above is the 17 September 2026 baseline and is asserted by
> `tests/test_capability_matrix.py`; do not edit it without changing the test in the same
> commit. The ticket files were removed on 19 September 2026 except the two that
> `docs/analysis/CAPABILITY_MATRIX.json` cites as evidence (a test asserts they exist). Removed
> tickets: `git show 4f8ed95:analysis/tickets/<file>`. Open work is tracked in
> [`docs/OPEN_WORK.md`](../../docs/OPEN_WORK.md); the story of each ticket is in
> [`docs/HISTORY.md`](../../docs/HISTORY.md). T23 is also retained because it is the detailed
> design and acceptance record for the still demo-relevant unknown third-party source scenario.

Tickets were local implementation drafts derived from approved decisions D2-D001 through
D2-D063 (`docs/analysis/DAY2_DESIGN_DECISIONS.md`). D2-D020 is preserved as superseded by D2-D026.

## Final status of every ticket

| Ticket | Workstream | Status on 19 Sept 2026 | File |
|---|---|---|---|
| D2-001 | Input integrity and provenance | Gate passed | removed |
| D2-002 | Analysis plan, causal graph, feature mart | Gate passed (run `20260916T173242`) | removed |
| D2-003 | Descriptive evidence and pre-model diagnostics | Gate passed (run `20260916T180000`) | removed |
| D2-004 | Primary model and inference | Never started; dropped | removed |
| D2-005 | Robustness, claim audit, report | Never started; dropped | removed |
| D2-006 | Typed agent runtime and guarded tools | Built as registry + LangGraph + `RunBudget`; the three-domain criterion was never run | removed |
| D2-007 | Deterministic verification and evidence UI contract | Built per recipe; no generic claim checker | removed |
| D2-008 | Sealed cross-domain benchmark | Never built (no steward) | removed |
| D2-009 | Model bake-off and release gate | Never run (no Kloudeks model/quota list) | removed |
| D2-010 | Catalog/lakehouse branch integration | Gate passed (`ea492f1`) | removed |
| D2-011 | Locked baseline completion (Q20/Q21) | Gate passed | [TICKET-D2-011](TICKET-D2-011-locked-baseline-q20-q21.md) |
| D2-012 | Deterministic question wave (Q05/Q13-Q15) | Gate passed | [TICKET-D2-012](TICKET-D2-012-deterministic-question-wave.md) |
| D2-013 | Analytical-operator wave (Q03/Q04/Q06-Q12/Q16) | Partly: Q03, Q04, Q09 built; Q08 open; rest cut | removed |
| D2-014 | URL/file-boundary wave (Q17-Q20) | Q17 guardrail, Q18/Q19 supported, Q20 guardrail; live search not done | removed |
| D2-015 | Sealed 21-question release gate | Never run | removed |
| T02 | Generic operator continuation + catalog append | Done 19 Sept (`a1182eb`); live numbers kept in `docs/analysis/MIA_ROUTING_PROBE_T02.md` | removed |
| T12 | Generic chart and visual theme | Done; decisions in `docs/deployment_decisions.md` T12-D001..D006 | removed |
| T13 | Public deployment | Dropped 18 Sept (T13-D005) | removed |
| T23 | New-source flexibility (design C+) | Done 18-19 Sept (`61ca32a`, `1650e8a`); contract in `docs/ARCHITECTURE.md` §5, §8 | [TICKET-T23](TICKET-T23-new-source-flexibility.md) |
| T24 | Data-docs reconciliation | Done 18 Sept; superseded by `data/README.md` | removed |

## Gate 0 result

The repository validator passes in a fresh checkout synchronized with `origin/main`:

```text
PASS: 66 rows, 2021-01 through 2026-06, sha256=27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5
```

This hash matches `CHECKSUMS.sha256`. An old checkout may retain
CRLF-converted bytes; pull the latest branch and use a fresh checkout if the validator still
reports mismatches. `input_manifest.json` records the original upstream artifact and its
different hash is intentional. Do not rewrite it to match the packaged dataset.
