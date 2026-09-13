# Day 2 Ticket Index

Design version: **1.0 (locked)**
Created: **2026-09-13T21:16:49.4888311+03:00**

These tickets are local implementation drafts derived only from approved decisions
D2-D001 through D2-D027. D2-D020 is preserved as superseded by D2-D026.

## Execution order

| Ticket | Workstream | Initial status | Depends on |
|---|---|---|---|
| TICKET-D2-001 | Input integrity and provenance | Ready | — |
| TICKET-D2-002 | Analysis plan, causal graph, feature mart | Blocked | D2-001 |
| TICKET-D2-003 | Descriptive evidence and pre-model diagnostics | Blocked | D2-002 |
| TICKET-D2-004 | Primary model and inference | Blocked | D2-002, D2-003 |
| TICKET-D2-005 | Robustness, claim audit, report | Blocked | D2-004 |
| TICKET-D2-006 | Typed agent runtime and guarded tools | Ready | — |
| TICKET-D2-007 | Deterministic verification and evidence UI contract | Blocked | D2-006 |
| TICKET-D2-008 | Sealed cross-domain benchmark | Blocked | D2-006, D2-007, benchmark steward |
| TICKET-D2-009 | Model bake-off and release gate | Blocked | D2-008, Kloudeks model/quota list |

## Parallel start

Start D2-001 and D2-006 in parallel. Do not begin fitted housing analysis before D2-001 passes.
Do not run the sealed benchmark before its fixtures, split manifest, and gold answers are frozen.

## Current blocker

The repository-side Day 1 validator currently reports SHA-256 mismatches for seven handoff
artifacts after the latest team change. D2-001 owns diagnosis and a deterministic repair. The
CSV contents must not be edited merely to make stored checksums pass.

## Ownership and external inputs needed

- **Data integrity / reproducibility owner:** take D2-001 and deliver a clean-checkout pass.
- **Backend / agent-runtime engineer:** take D2-006 now.
- **Verification / QA engineer:** prepare for D2-007 after D2-006 contracts stabilize.
- **Independent benchmark steward:** own hidden splits and gold answers for D2-008.
- **Kloudeks / infrastructure liaison:** provide exact model IDs, quotas, endpoint/auth flow,
  concurrency, context, latency, and hardware constraints for D2-009; never commit secrets.
- **Repository maintainer (Emre):** review PR #1 and confirm team ownership.

Current status and handoff detail: `docs/analysis/DAY2_CURRENT_STATUS.md`.
