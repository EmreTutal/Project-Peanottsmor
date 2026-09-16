# Analytics tools: change_point, anomaly, causality

**Date:** 2026-09-16   **Owner:** Emir Ceylan   **Status:** done with limits

## What it does now

The agent can answer three kinds of question about any column of a table it has already built, such as the housing credit and loan rate table from Q01. "When did the level or growth of this series change?" runs change_point. "Which months are unusual for this series?" runs anomaly. "Do changes in A go with later changes in B, and how strong is the evidence?" runs causality. Each answer is a short Turkish sentence, a new version of the table with the finding attached as a column, and an evidence file that lets anyone recompute the numbers.

The language model never chooses a statistical method, a transform or a threshold. It only picks the tool and fills in the column name and a few bounded settings. Python decides everything else from the series registry, runs the computation, checks it independently, and only then shows the user a number.

## How it works

Every tool follows the same nine steps.

1. The model selects the tool and names the column, an optional month window, and one or two settings that stay inside fixed ranges.
2. Python loads the active table and refuses the run if the column is missing, the window has a gap, or there are fewer than 24 months. Nothing is ever filled in.
3. The series registry says whether the column is a rate, an index, a stock or a flow. Rates and indices are analysed as they are. Stocks and flows are turned into month-on-month growth. A column the registry does not know must state its transform, or the run is refused.
4. The tool runs its method on the transformed series.
   - change_point: a mean-shift search (PELT) on the standardised series. It reruns at half and one and a half times the penalty and calls a break stable only if it survives all three.
   - anomaly: a robust score, distance from the median in units of the median absolute deviation. Flows are first cleaned of their seasonal pattern. If change_point already split the table into regimes, scores are computed inside each regime so a level shift is not mistaken for a run of outliers.
   - causality: three guards in a fixed order (enough overlap, no constant series, stationarity), then cross-correlation over lags 0 to 6, a Granger test with a corrected threshold, and two reruns on perturbed windows.
5. The tool writes a compact summary under one kilobyte, an evidence file, and the output table: change_point adds a regime label per month, anomaly adds a flag and a score per month, causality leaves the table untouched.
6. Independent verifiers re-read the published table and recompute the result from scratch with the recorded settings. Their code is written separately from the tool's, so a shared bug cannot confirm itself.
7. Verifiers also confirm that every column of the previous table survived byte for byte and that the new column is well formed.
8. The answer sentence is composed only from values the verifiers confirmed. The tool's own prose is thrown away. A number the verifiers did not confirm cannot appear.
9. For causality, the answer is one of five evidence grades and never a causal claim. Phrases such as "neden olur" or "yol açar" are blocked at two points, and a question asked at the causal level always gets the warning that policy rate, income and housing supply were not controlled for.

## How we know it works

- Every result passes through three tool-specific verifiers plus the evidence-binding check before publication. If the recomputed breaks, scores, correlations or grade differ from what the tool claimed, the run stops with a named failure code and nothing is published.
- Every verifier is tested against a deliberately corrupted result: a moved break, a flipped flag, a changed score, an invented significant lag, a tampered CSV on disk. Each corruption is caught with the expected code.
- Test count went from 333 to 527 with the tools added. Rerun with `python -m pytest -q`. The four-question narrow evaluation is unchanged.
- Real data: the housing loan rate has exactly one stable break, at 2023-07, at every penalty tried. Housing loan growth breaks at 2023-02, 2023-08 and 2024-08. The loan rate against loan stock gives a weak association, not a causal finding.
- Synthetic data: a planted level shift at month 40 is found at month 40. A planted spike is the only month flagged. A planted three-month lead is found at lag 3. Two unrelated random walks are refused as non-stationary in levels and show nothing once differenced, which is the spurious-correlation trap the guards exist for.

## What it does not do

- It does not explain causes. change_point reports dates, anomaly reports unusual months, causality reports an association grade. All three say so in their answer.
- It does not fill gaps. A missing month inside the window is a refusal that names the month.
- anomaly without a prior change_point run flags most months after a level shift. This is documented and tested; the tool warns and recommends running change_point first.
- causality needs at least 36 overlapping months and stationary series. On 66 months of data this is a narrow margin, and the robustness reruns often cannot be completed, which caps the grade at weak association.
- A regime with only one or two months gets scores of zero in anomaly, so outliers inside a tiny regime are not flagged.
- The Streamlit screen still shows an `inconclusive` finding as an error. Publishing is correct; the display needs a branch from the UI owner.
- The model's routing to these three tools has not been measured against the live endpoint. All tests use the fixture selector.

## How to show it

1. Ask Q01 to build the housing credit and rate table for 2021-01 to 2025-12.
2. Ask "Faizin seviyesi ne zaman değişti?" and point at the answer naming 2023-07 and the new regime column in the table.
3. Ask "Kredi büyümesinde olağandışı aylar hangileri?" and point at the flag and score columns.
4. Ask "Faiz düşüşü kredi stokunu artırır mı?" and point at the grade sentence, the confounder warning, and the evidence file showing every lag, both reruns and the rule that produced the grade.
5. Open the evidence file of any step and show the verification block: which checks ran and what they recomputed.

## Decisions worth knowing

- Breaks are labelled by the first month of the new regime, so a growth regime that starts with the July-to-August change is dated 2023-08.
- The change_point sensitivity band is half to one and a half times the penalty. Doubling dropped breaks that PELT keeps at every penalty up to 1.6 times.
- Summaries are capped so they stay under one kilobyte: four breaks, fourteen anomalies, thirteen lags. Full lists are always in the evidence file.
- Evidence carries two hashes: the pinned handoff dataset and the input table's own bytes. The second is the honest one; the first is what the shared evidence check requires today.
- Derived columns such as the Q02 real credit column bind to their source series through a lineage map, so evidence still points at BDDK and EVDS.

## Files

- Recipes: `src/peanottsmor/analytics/recipes/change_point.py`, `anomaly.py`, `lagged_association.py`, shared helpers in `_common.py`.
- Shared foundation: `src/peanottsmor/analytics/primitives/transforms.py`, `src/peanottsmor/analytics/column_semantics.py`.
- Verifiers: `src/peanottsmor/verification/change_point.py`, `anomaly.py`, `lagged_association.py`.
- Answer templates: `src/peanottsmor/evidence/analytics_claims.py`.
- Registration: `src/peanottsmor/scripts/registry.py`, `config/scripts/registry.v1.json`, `src/peanottsmor/orchestration/engine.py`, `src/peanottsmor/verification/registry.py`, `src/peanottsmor/evidence/claims.py`.
- Tests: `tests/test_change_point*.py`, `tests/test_anomaly*.py`, `tests/test_lagged_association*.py`, `tests/test_transforms.py`, `tests/test_column_semantics.py`, shared builders in `tests/support/analytics.py`.
