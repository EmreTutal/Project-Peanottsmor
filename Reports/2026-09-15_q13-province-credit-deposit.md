# Q13: province credit-to-deposit rankings

**Date:** 2026-09-15   **Owner:** Can Yüzbey   **Status:** done with limits

## What it does now

A user can ask which provinces have the highest and lowest credit-to-deposit ratios for a requested FinTürk quarter. Q13 returns verified top and bottom groups, retains exact cutoff ties, converts the source's thousand-TL balances to million TL, and keeps `YURT DIŞI` as unranked context.

## How it works

1. The recipe selects one requested quarter from the FinTürk credit and deposit panel.
2. It requires complete coverage of all 81 domestic provinces and separates aggregate/context entities.
3. The ratio is `100 × total cash credit / total deposit`, computed at full precision.
4. Source balances are converted from thousand TL to million TL under explicit unit metadata.
5. Provinces are ranked on unrounded ratios and every exact tie at the tenth boundary is preserved.
6. `YURT DIŞI` is shown as context but cannot enter a province ranking.
7. The map is published only if a trusted province-geometry join exists; otherwise the numeric result survives with a typed limitation.
8. Independent verifiers recompute panel shape, arithmetic, scale, rankings, ties, map status, and descriptive-language rules.

## How we know it works

- Fault tests block a changed ratio, false unit, aggregate inserted into rankings, missing boundary member, fake map, causal explanation, or false coverage label.
- Dedicated Q13 tests went from 0 to 5; the latest focused data/science run passed 49/49 and the full repository passed 666 tests plus 360 subtests. Rerun with `python -m pytest tests/test_q13_province_credit_deposit.py -q`.
- For 2026-Q2 the panel has all 81 provinces, ten highest and ten lowest rows, plus one context row.
- Gaziantep ranks first with 845,449.468 million TL credit, 292,162.321 million TL deposit, and a 289.376626% ratio.

## What it does not do

- Does not rank `YURT DIŞI` as a province.
- Does not publish a map without a verified geometry crosswalk.
- Does not assign an economic cause to a province's ratio or turn a ranking into performance advice.
- Does not fill an absent province or silently call incomplete coverage complete.

## How to show it

Ask `2026 ikinci çeyrekte kredi/mevduat oranı en yüksek ve en düşük illeri göster.` Point at Gaziantep's first-place arithmetic, the ten-high/ten-low groups, the separate `YURT DIŞI` row, and the map limitation.

## Decisions worth knowing

- Total cash credit and total deposit are the locked measure pair; narrower decompositions remain optional context.
- Rankings use full precision and expand only for exact boundary ties.
- Missing geometry limits presentation, not the verified numeric table.
- The claim ceiling is descriptive, with research hypotheses kept separate from observed findings.

## Files

- Recipe: `src/peanottsmor/analytics/recipes/province_credit_deposit.py`
- Independent checks: `src/peanottsmor/verification/province_credit_deposit.py`
- Registration and answer: `src/peanottsmor/scripts/registry.py`, `src/peanottsmor/evidence/claims.py`
- Tests: `tests/test_q13_province_credit_deposit.py`
- Decisions: `docs/analysis/DAY2_DESIGN_DECISIONS.md` D2-D030–D2-D037

