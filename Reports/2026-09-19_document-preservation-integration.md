# Document preservation after the 19 September consolidation

**Date:** 2026-09-19
**Status:** complete

## Decision

The remote documentation consolidation is retained, including deletion of stale personal work
splits, superseded roadmaps and completed ticket drafts. Six records were restored because their
full content is not reproduced by `docs/ARCHITECTURE.md`, `docs/OPEN_WORK.md` or
`docs/HISTORY.md`:

- the organizer's MIA guide;
- the data-agent reverse-engineering research note;
- the detailed Lakehouse closure plan;
- the human-readable 21-question reference;
- the question-to-data coverage matrix;
- T23's unknown third-party source design and acceptance record.

Each restored document now states whether it is a primary source, research record, detailed plan
or human-readable reference, and points readers to the current architecture/open-work authority.
`docs/MIMARI_DIYAGRAM.md` was not restored: its current Phase 4 facts were transferred into the
consolidated architecture document instead of keeping two architecture sources. Personal work
split files remain deleted.

## Integration

The local Phase 4 commit was rebased onto `origin/main`. The remote fixes for
`housing_credit_share` and `real_housing_credit_index` were carried into their canonical
`domains/finance/` modules while the historical recipe paths remain compatibility aliases.
`docs/ARCHITECTURE.md`, `docs/OPEN_WORK.md`, README and the ticket index now record Phase 4 as
complete.

## Verification

- Focused integration gates: **252 passed, 22 subtests passed**.
- Full suite: **1518 passed, 6 skipped, 367 subtests passed**.
- No pull/merge was applied blindly; the remote branch was fetched, reviewed and used as the
  rebase base.
