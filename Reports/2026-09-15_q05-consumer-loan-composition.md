# Q05: consumer-loan composition and real growth

**Date:** 2026-09-15   **Owner:** Can Yüzbey   **Status:** done with limits

## What it does now

A user can compare housing, vehicle, and personal-loan balances at each 2021–2025 year end. Q05 returns nominal balances, shares of BDDK's direct consumer-loan total, nominal and CPI-adjusted annual changes, ranks, and rank changes, with an independent reconciliation against the official total.

## How it works

1. The recipe selects December month-end stocks for 2021 through 2025.
2. It reads BDDK items 1534, 1535, and 1536 as housing, vehicle, and personal loans.
3. Item 1533 is the direct denominator and explicitly excludes individual credit cards.
4. The three components are reconciled with the direct total under the locked 1 million TL rounding tolerance.
5. Component shares use the direct total; annual nominal changes compare adjacent year ends.
6. Real annual changes deflate balances with the registered 2025=100 CPI series.
7. Full-precision shares determine ranks before display rounding.
8. Independent verifiers recompute arithmetic, denominator identity, units, ranking, year coverage, and claim wording before rendering.

## How we know it works

- Fault tests block a changed share, real growth rate, direct total, card inclusion, reversed year range, or unreadable reconciliation.
- Dedicated Q05 tests went from 0 to 5; the latest focused data/science run passed 49/49 and the full repository passed 666 tests plus 360 subtests. Rerun with `python -m pytest tests/test_q05_consumer_loan_composition.py -q`.
- The output contains 15 component-year rows, and component rank order changes 0 times across the five year ends.
- In 2021 housing loans are 38.4804% of the 776,748 million TL direct total; in 2025 personal loans are 75.1352% of the 2,939,960 million TL total, with 17.6272% real annual growth.

## What it does not do

- Does not include individual credit cards in the denominator.
- Does not mix BDDK's monthly bulletin stock with the weekly last-observation series used by other questions.
- Does not compute the first year's annual change, because 2020 is outside the requested package.
- Does not treat balance growth as new loan originations or a causal effect of rates.

## How to show it

Ask `2021-2025 yıl sonlarında konut, taşıt ve ihtiyaç kredilerinin tüketici kredileri içindeki paylarını, nominal ve reel değişimlerini karşılaştır.` Point at the 15 rows, the unchanged rankings, the direct-total reconciliation, and the separate nominal/reel columns.

## Decisions worth knowing

- The denominator is the official direct BDDK total, not merely the sum of components, so source drift is detectable.
- A maximum 1 million TL difference is allowed only for published rounding and is checked over all available months.
- CPI-adjusted and nominal growth remain separate measures and labels.

## Files

- Recipe: `src/peanottsmor/analytics/recipes/consumer_loan_composition.py`
- Independent checks: `src/peanottsmor/verification/consumer_loan_composition.py`
- Registration and answer: `src/peanottsmor/scripts/registry.py`, `src/peanottsmor/evidence/claims.py`
- Tests: `tests/test_q05_consumer_loan_composition.py`
- Design decision: `docs/analysis/DAY2_DESIGN_DECISIONS.md` D2-D029

