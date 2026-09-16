# Q21: mortgaged-sales share continuation

**Date:** 2026-09-15   **Owner:** Can Yüzbey   **Status:** done with limits

## What it does now

After Q01 builds the housing-credit/rate table and Q02 adds real credit, the user can ask how the share of mortgaged sales changed when the housing-loan rate fell. Q21 appends one verified percentage column without altering any parent value, then reports the direction counts with a non-causal warning.

## How it works

1. Q21 refuses to run unless the active artifact was produced by Q02.
2. It preserves all 60 parent months and every existing column byte-for-byte.
3. For each month it calculates `100 × mortgaged sales / total sales` from the registered sales series.
4. It compares month-to-month rate direction with month-to-month share direction.
5. The result records how many rate-down months had a higher, lower, or unchanged mortgage share.
6. Independent checks recompute the ratio, month keys, parent preservation, direction counts, evidence binding, and series binding.
7. The renderer writes only the verified counts and adds that co-movement is not evidence of causality.

## How we know it works

- The verifier catches a changed ratio, a changed direction count, a missing month, a changed parent column, or an attempt to run from Q01 instead of Q02.
- Dedicated Q21 tests went from 0 to 5; the latest focused data/science run passed 49/49 and the full repository passed 666 tests plus 360 subtests. Rerun with `python -m pytest tests/test_q21_mortgaged_share.py -q`.
- On the real 60-month table there are 32 rate-down months: mortgage share increased in 20, decreased in 12, and was unchanged in 0.
- The mortgage-share value is 15.2904% in the first month and 11.5390% in the final month of the locked Q01–Q02 window.

## What it does not do

- Does not run as an independent question without the Q02 table, because that would break the continuation chain and provenance.
- Does not claim rate cuts caused the mortgage-share changes.
- Does not alter Q01/Q02 values, hashes, transformations, or source definitions.
- Does not infer borrower demand, approvals, or new loan originations from sales shares.

## How to show it

Run Q01, continue with Q02, then ask `Faizin düştüğü aylarda ipotekli satışların toplam satışlardaki payı nasıl değişti?` Point at the added share column, the 32/20/12 counts, and the verification record showing parent preservation.

## Decisions worth knowing

- Q21 is a continuation, not an independent recipe, because it depends on the active Q02 table.
- The denominator is total monthly housing sales, not credit stock or total mortgages.
- A direction count is descriptive evidence; it is never promoted to a causal effect.

## Files

- Recipe: `src/peanottsmor/analytics/recipes/mortgaged_sales_share.py`
- Independent checks: `src/peanottsmor/verification/mortgaged_share.py`
- Orchestration and answer: `src/peanottsmor/orchestration/engine.py`, `src/peanottsmor/evidence/claims.py`
- Tests: `tests/test_q21_mortgaged_share.py`
- Fixture: `tests/fixtures/agent_questions_v1.json`

