# Derived columns accepted by the analytics tools

**Date:** 2026-09-18   **Owner:** Emir Ceylan   **Status:** done

## What it does now

Any of the three analytics tools can be asked about a column a recipe computed, not only about a column that came straight from the catalog. Before this change, a question such as "when did the non-performing loan ratio change level?" worked only through a special case wired into the orchestrator for change_point and two column names; "which months of that ratio are unusual?" and "where did the ratio's monthly change break?" were refused as invalid arguments. Now change_point, anomaly and lagged_association all accept the two banking ratios, their delta and contribution columns, the Q21 mortgaged-sales share, the Q01 delta columns and the Q02 real-credit column with the transform left at its default, and the special case in the orchestrator is gone.

The model still decides nothing here. The kind of quantity a derived column is, a ratio, a change or a deflated stock, is read from the column's own name and lineage by Python, the same way a registered series' kind is read from the registry.

## How it works

1. A column name is first looked up as a registered series; that path is unchanged.
2. If it is not registered, the name is matched against a short list of derivation patterns: a share of one column over another is a ratio, a delta or growth column is a change, the Q02 real-credit column is a stock.
3. The column must also have a lineage, meaning the registered series it was computed from are known; a delta or growth of a known column inherits that column's lineage automatically.
4. The result is a semantics record whose kind is the derivation's kind, whose status is ready only if every source series is ready, and whose series id points at the first source as a provenance anchor.
5. The transform rules already spoke the ratio and stock vocabulary; a change is analysed in level by every tool, since it is already on a change scale.
6. All three tools reach this through one shared helper, so they cannot disagree about a column, and the verifiers recompute from the transform the tool recorded, as before.
7. Evidence still binds through lineage, so the series ids and source URLs in an evidence file are the real sources, never the anchor.
8. The orchestrator's post-selection override and its import of a recipe module were removed; validated arguments are executed exactly as validated.

## How we know it works

- New tests in `tests/test_derived_column_semantics.py`: eight known derived columns report the expected kind, unit and first source while still resolving to no registered series; unknown derived columns still get no semantics; all four continuations on the real Q09 table succeed with the transform left at auto; the orchestrator source imports no recipe module.
- Through the real graph on the Q09 table: change_point on the ratio, anomaly on the ratio, change_point on the ratio's delta and lagged_association credit-to-ratio all publish, each with five of five verifiers passed. On the previous commit the middle two were refused.
- The refusal test for a column with no lineage still passes, so the safety the old behaviour protected is kept.
- Can's two lineage entries and both of his tests from commit 0390859 still pass unchanged; his override became unnecessary and was removed.
- Full suite count is in the closing note of this report's ledger entry; rerun with `python -m pytest -q`.

## What it does not do

- It does not fill gaps. A delta column is empty in the table's first month by construction, so a change_point or anomaly question on it must start the window one month later. The model does not know this; the refusal names the month, which is the same behaviour as for any other gap.
- A derived column whose name matches no derivation pattern, or whose sources are unknown, is still refused for the auto transform.
- The lagged_association rule still analyses a ratio as percent growth, which is what the registry rule says for ratios. Its descriptor text says "ratio: difference". That inconsistency predates this change and is noted for the descriptor review.

## How to show it

Ask Q09, then "Bu orandaki olağandışı aylar hangileri?" and then "Oran farkında kırılma var mı?" with the window starting in February 2021. All three answers cite the two BDDK series and pass verification.

## Decisions worth knowing

- Kinds live in `column_semantics`, not in a per-recipe map, so the next ratio recipe needs one lineage entry and nothing else.
- A derived column never becomes a registered one. `resolve` still returns nothing for it; only the transform choice sees the derived record.
- The synthetic lagged-association test pair was relabelled as the rate and stock columns. It had been labelled as Q01's delta columns and only worked because a derived column borrowed its first source's semantics.

## Files

- `src/peanottsmor/analytics/column_semantics.py`, `src/peanottsmor/analytics/primitives/transforms.py`, `src/peanottsmor/analytics/recipes/_common.py`, `change_point.py`, `anomaly.py`, `banking_ratios.py`.
- `src/peanottsmor/orchestration/execution.py` (override removed).
- Tests: `tests/test_derived_column_semantics.py`, `tests/test_analytics_tools.py`, `tests/support/analytics.py`.
