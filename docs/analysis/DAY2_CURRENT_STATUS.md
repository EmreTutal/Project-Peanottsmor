# Day 2 Current Status and Team Needs

```text
status_at: 2026-09-13T21:37:08.2685976+03:00
design_version: 1.0
design_status: locked
branch: data/day1-day2-handoff
pull_request: https://github.com/EmreTutal/Project-Peanottsmor/pull/1
```

## Current position

- Day 1's housing-finance handoff is in the repository with the monthly dataset, source
  registry, quality files, manifests, and reproducible scripts.
- The canonical analytical scope is 66 monthly observations from 2021-01 through 2026-06.
- The result-blind Day 2 design is locked as version 1.0. The primary housing estimand is the
  adjusted percentage association between a one-percentage-point monthly housing-loan-rate
  increase and total mortgaged sales over the following three months.
- The `t+1`, `t+2`, and `t+3` local projections are secondary timing evidence. The maximum
  claim remains adjusted association, not causation.
- Nine implementation tickets now cover the scientific-analysis and global-agent workstreams.

## Immediate blocker

The repository-side Day 1 validator was rerun at the status timestamp and failed on SHA-256
checks for seven handoff files: four CSV files and three quality JSON files. The stored quality
report still describes 66 complete, unique months; therefore the current issue must be
diagnosed as byte/content/checksum provenance before any fitted analysis begins. Canonical
values must not be edited merely to force a checksum match.

## Critical paths

### Data and scientific analysis

`D2-001 input integrity` → `D2-002 plan/DAG/features` → `D2-003 descriptives` →
`D2-004 primary model` → `D2-005 robustness/report`

### Global agent and evaluation

`D2-006 typed runtime` → `D2-007 verifier/evidence` → `D2-008 sealed benchmark` →
`D2-009 model bake-off/release`

D2-001 and D2-006 can start in parallel. D2-004 must not start until Gate 0 passes.

## Inputs and owners needed from the team

| Need | Required role | Expected contribution | Blocks |
|---|---|---|---|
| Checksum diagnosis and clean-checkout validation | Data integrity / reproducibility owner | Own D2-001; distinguish stale checksums, line-ending conversion, and real content changes; deliver a passing immutable manifest | D2-002–D2-005 |
| Typed planner and controlled tool runtime | Backend / agent-runtime engineer | Own D2-006; implement typed state graph, guarded universal tools, immutable handles, budgets, and fail-closed recovery | D2-007–D2-009 |
| Independent numerical and evidence checks | Verification / QA engineer | Own D2-007 after runtime contracts stabilize; build reference computations, invariants, claim gate, and fault-injection tests | D2-008–D2-009 |
| Hidden-case and gold-answer custody | Benchmark steward independent of model tuning | Own D2-008; freeze datasets, splits, gold answers, tolerances, and first-run records without tuning leakage | D2-008–D2-009 |
| Exact inference service constraints | Kloudeks / infrastructure liaison | Provide available open-weights model IDs, endpoint/auth procedure, quotas, concurrency, context limits, latency constraints, and hardware; keep secrets out of Git | D2-009 |
| Repository review and merge | Emre, repository maintainer | Review PR #1, confirm ownership assignments, and merge or request changes | Shared team baseline |

## What the data-analysis owner will do next

After D2-001 passes, continue with D2-002 through D2-005: materialize the locked plan and causal
graph, build the feature mart, generate descriptive evidence, estimate the direct three-month
model with conservative inference, run the bounded robustness suite, and publish the claim
audit/report. No model specification will be changed after results without a versioned user-
approved amendment.

## Repository references

- Locked decisions: `docs/analysis/DAY2_DESIGN_DECISIONS.md`
- Alternative-combination review: `docs/analysis/DAY2_PRELOCK_COMBINATION_REVIEW.md`
- Ticket dependency index: `analysis/tickets/README.md`
- Day 1 handoff: `data/handoff/day1/`
