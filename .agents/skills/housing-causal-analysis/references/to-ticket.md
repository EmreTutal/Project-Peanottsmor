# To Ticket Mode

## Purpose

Convert user-approved design decisions into small, reviewable, implementation-ready work items
without introducing new analytical choices.

## Preconditions

Before drafting a ticket, verify:

- `analysis/decisions/day2_design_decisions.md` exists;
- the relevant design version is explicitly locked by the user;
- every substantive choice needed by the ticket has an `approved` decision ID;
- inputs, dependencies, expected artifacts, and scientific validation rules are known;
- the ticket fits one coherent unit of work.

If a precondition fails, do not guess. Create a concise blocker list and return the unresolved
items to `grill-me`.

## Ticket boundaries

A ticket should be independently reviewable and should produce observable evidence. Split a
large plan when feature engineering, descriptive analysis, primary modeling, robustness, or
reporting can be accepted separately. Preserve dependencies between tickets.

Recommended Day 2 sequence:

1. input manifest and feature mart;
2. descriptive evidence and diagnostics;
3. primary model implementation;
4. robustness and falsification suite;
5. claim audit and analysis report.

This is a default decomposition, not a design decision. Merge or split items when the approved
plan requires it.

## Ticket template

Save local drafts as `analysis/tickets/TICKET-D2-<sequence>-<slug>.md` with:

```markdown
# TICKET-D2-<sequence>: <Outcome-oriented title>

## Status
Draft | Ready | Blocked | In progress | Review | Done

## Context
Why this work exists and which scientific gate it satisfies.

## Objective
One observable result this ticket must produce.

## Non-goals
Explicitly excluded adjacent work.

## Approved design decisions
- D2-Dxxx — decision and locked version

## Inputs and dependencies
- Exact paths, schemas, upstream tickets, and external requirements.

## Implementation contract
Ordered steps that implement approved choices without selecting new ones.

## Deliverables
- Exact output paths and formats.

## Acceptance criteria
- Measurable, reproducible conditions for completion.

## Scientific validation
- Quality gates, diagnostics, falsification checks, and failure behavior.

## Risks and edge cases
- Main threats to validity, leakage, instability, or interpretation.

## Review instructions
- Commands or actions a reviewer uses to reproduce and inspect the work.

## Traceability
- Plan version, input hashes, decision IDs, model IDs, and artifact links.

## Blockers / open questions
- Must be empty before status becomes Ready.
```

## Acceptance-criteria rules

Every criterion must be objectively checkable. Include, as applicable:

- exact input/output paths;
- row, column, coverage, uniqueness, missingness, and unit checks;
- deterministic rerun behavior;
- absence of forward-looking leakage;
- agreement with transformation ledger formulas;
- required diagnostics and explicit failure thresholds;
- preservation of rejected/failed model records;
- traceability from claims to results;
- documentation updates.

Avoid criteria such as “model looks good,” “analysis is accurate,” or “chart is clear” without a
defined check.

## External trackers

Draft locally first. If the user requests GitHub, Jira, Linear, or another tracker:

1. identify the exact repository/project and available fields;
2. show the final title, body, labels, dependencies, and acceptance criteria;
3. obtain approval before creating or updating the external item;
4. read the created item back and verify it matches the approved draft.

A request to create a local ticket does not authorize an external write. A repository invitation
does not by itself authorize issue creation.

## Done criteria

A ticket becomes `Done` only when deliverables exist, acceptance checks pass, scientific
validation is recorded, and review instructions reproduce the result. Completion of code alone
is insufficient when the ticket requires analysis artifacts or documentation.
