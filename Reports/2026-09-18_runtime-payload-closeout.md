# Runtime payload P2: routing readiness for the new recipes and close-out

**Date:** 2026-09-18   **Owner:** Emir Ceylan   **Status:** done with limits

## What it does now

Every registered recipe now has routing phrasings the live model can be measured against, including the three recipes KADIR registered on 17 Sept: the house price index continuation for Q03, the credit/deposit ratio for Q04 and the non-performing loan ratio for Q09. Until today those three were listed in the probe tests as "unmeasured, owed by Emir". The measurement itself is one command away and waits only for the MIA key, which is not on this machine.

The rest of the runtime payload is closed: a table the Lakehouse tool published loads as the active table and continues through the graph (reported separately on 17 Sept), the DuckDB claim is gone from the package, and the optional Q10 recipe is declared out with a measured reason rather than left open.

## How it works

1. A routing case is one Turkish question, the recipe it must select, and the arguments the question fixes; the probe asks the live model three times and counts a case only if all three answers are right.
2. Thirty new cases were added: ten ask to add the house price index to an active Q02 table, ten ask for the credit/deposit ratio, ten ask for the non-performing loan ratio, each with the month window spelled out because both ratio recipes require it.
3. Every expected argument set was validated against the recipe's own parameter model, so a correct routing is also a runnable one.
4. Three refusal cases were added: the province-level house price index on an active table, the credit/deposit ratio at weekly frequency, and the house price index asked with no table at all.
5. Two existing refusal cases were reworded. They asked for exactly the two ratios the new recipes compute, so as refusal targets they were stale; they now ask for foreign-currency and consumer-loan variants that no recipe covers.
6. The probe tests' "unmeasured" lists are empty in both files, so a recipe added without phrasings fails the suite from now on.
7. When the key is present, two commands produce the raw reports and the counts go into a V4 section of the routing record.

## How we know it works

- Fixture tests: 25 pass across the two probe test files, including the rule that continuation cases name the table they continue and the rule that every registered recipe has phrasings.
- Full suite on the merged tree: 1310 passed, 6 skipped, 2 failed. The two failures are the Q19 narrow-evaluation fixture gap CAN recorded in the clean-install report; they are EMRE's and predate this work.
- Rerun with `python -m pytest -q`.
- KADIR's V3 record already measured the three analytics tools live (anomaly 10/10, change point 8/10, lagged association 9/10, refusals 40/40). The 17 Sept draft I had for the same tools was dropped in favour of that committed version.

## What it does not do

- It does not contain the live numbers for the three new recipes. No `.env` and no `MIA_API_KEY` exist on this machine. Commands, when the key arrives:
  `python scripts/probe_mia_structured_output.py --mode guided_json --output runtime/logs/mia_selector_probe_v9.json`
  `python scripts/probe_mia_refusal_routing.py --output runtime/logs/mia_refusal_probe_v5.json`
- It does not verify Q03, Q04 or Q09 on the deployed app. There is no public URL; CAN's deployment is blocked on GitHub admin rights.
- It does not add the Q10 securities-share recipe. The V3 record measured that registry growth alone dropped Q21 routing from 10/10 at eight recipes to 2/10 at twelve. The registry now has eighteen selectable descriptors, Q10 is not in the demo script, and a nineteenth recipe two days before the freeze risks turns that already work.
- The refusal record's 40/40 includes the two reworded cases in their old form; the next run will score them in their new form.
- One risk to watch on the next run: Q21 and the house price index continuation both extend the Q02 table with empty arguments and neighbouring descriptions. Q21 is already the family that falls as the registry grows.

## How to show it

Not a demo item. For a judge asking how routing is guarded: open `tests/test_mia_probe.py` and show that the unmeasured list is empty and that the coverage test compares the registered recipe set against the phrased set, so a recipe cannot be added silently.

## Decisions worth knowing

- Superseded my own fixture draft rather than merging it. KADIR's committed scorer handles optional windows and schema defaults, which mine did not, and the record was already written against it.
- Reworded stale refusal cases instead of deleting them, so case ids stay stable across records.
- Declared Q10 out on a measured number, not on time pressure alone.
- Updated only the "current worktree" test-count line in the two status documents. The "baseline" line is a historical figure for commit 8082a7d and is correct as recorded.

## Files

- Fixtures: `tests/fixtures/mia_selector_variants.json` (KFE01–10, CDR01–10, NPL01–10), `tests/fixtures/mia_selector_negative_variants.json` (N02, N04 reworded; N47–N49 added (renumbered on merge)).
- Tests: `tests/test_mia_probe.py`, `tests/test_mia_refusal_probe.py`.
- Records: `docs/analysis/MIA_ROUTING_PROBE_V3.md` (KADIR), `docs/analysis/DAY2_CURRENT_STATUS.md` and `DAY2_SCOPE_EXPANSION_WORKPLAN.md` (test counts).
- Work split: `Temporary Work Split Folder/EMIR.md` items 1, 2, 4, 5 updated; T09 row in `STATUS_AND_WORK_SPLIT.md`.
- Earlier report for item 1: `Reports/2026-09-17_tool-table-continuation.md`.
