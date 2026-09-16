# Q15: province-level sector credit concentration

**Date:** 2026-09-16   **Owner:** Emre Tutal   **Status:** done with limits

## What it does now

A user can ask how tourism and agriculture-and-fishing credit is distributed and concentrated across provinces from 2021-Q1 to 2026-Q2. For 22 quarters the system returns each of the 81 provinces' balance, share, rank, HHI concentration, quarter-on-quarter HHI change, and each province's contribution to that change. The result is descriptive only and is published only after independent verification passes.

## How it works

1. The registered Q15 recipe selects the locked 2021-Q1–2026-Q2 window and two FinTürk series.
2. The lakehouse reader builds a panel of 22 quarters, 81 provinces, and a separate `YURT DIŞI` (abroad) row.
3. The panel-HHI operator stops on missing or duplicate keys, a wrong unit, a missing period, or a zero total.
4. For each sector and quarter, province shares are taken from the sum of the 81 domestic provinces.
5. HHI is `10000 * sum(share^2)` and the province contribution is `10000 * (share_t^2 - share_t-1^2)`, both at full precision.
6. The table shows balances in million TL while the raw thousand-TL value and the conversion rule stay in the evidence.
7. Five independent verifiers re-read the raw CSV without importing the recipe calculation and compare the result.
8. A closed renderer writes a Turkish answer from verified period, province, sector, and HHI summaries only.

## How we know it works

- Checks separately recompute panel shape, share and HHI arithmetic, reconciliation of HHI change with province contributions, ranking/ties, and the unit-universe-claim contract.
- Fault injections block a wrong share, HHI, scale, period, contribution, rank, sector, `YURT DIŞI` membership, map fallback, and causal language.
- The latest full run passed 1,025 sandbox tests and 360 subprocess tests; the one local-socket test the sandbox blocked passed in an allowed isolated run. Combined result is 1,026/1,026. Rerun: `.venv/bin/python -m pytest -q`.
- On real data the largest quarterly tourism HHI rise is `207.282746` points in 2021-Q3→2021-Q4, and the agriculture-and-fishing rise is `34.242228` points in 2023-Q3→2023-Q4.
- The selector fixture has 10 positive Q15 phrasings and one construction-sector near-miss; a separate live Q15 smoke record passed 1/1.

## What it does not do

- Does not infer new lending or an economic cause from the credit stock.
- Does not include the `YURT DIŞI` balance in the domestic-province HHI; it stays in context evidence only.
- Does not publish a map, because there is no verified province-geometry join.
- Does not compute sectors other than tourism and agriculture-and-fishing under this locked recipe.
- Does not fill a missing province or silently drop to a shorter period grid.

## How to show it

In the UI ask `2021 ilk çeyrek-2026 ikinci çeyrek arasında turizm ve tarım kredilerinin il bazındaki dağılımını ve yoğunlaşmasını göster.` Point at the two maximum HHI-increase periods in the answer, the `province_share_percent`, `hhi_0_10000`, and `hhi_contribution_qoq` columns in the table, then the five passing verification records in the evidence file.

## Decisions worth knowing

- The user's word “tarım” (agriculture) was bound to the combined source series `ziraat_ve_balikcilik`, and the full name is kept in the output.
- The denominator is the 81 domestic provinces only; `YURT DIŞI` is separate evidence.
- The first group is ranked on unrounded share, and every exact tie at tenth place is kept.
- The evidence ceiling is descriptive; a cause is not assigned to a rise in concentration.

## Files

- Recipe: `src/peanottsmor/analytics/recipes/province_sector_concentration.py`
- Panel calculation: `src/peanottsmor/analytics/operators/panel_hhi.py`
- Independent checks: `src/peanottsmor/verification/province_sector_concentration.py`
- Registration and answer: `src/peanottsmor/scripts/registry.py`, `src/peanottsmor/orchestration/engine.py`, `src/peanottsmor/evidence/claims.py`
- Tests: `tests/test_q15_province_sector_concentration.py`, `tests/fixtures/mia_selector_variants.json`, `tests/fixtures/mia_selector_negative_variants.json`
- Acceptance record: `docs/analysis/Q15_ACCEPTANCE.md`
