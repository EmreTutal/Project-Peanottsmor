# Tool tables as active artifacts

**Date:** 2026-09-17   **Owner:** Emir Ceylan   **Status:** done

## What it does now

A table published by the Lakehouse tool can be the table a follow-up question continues. Before this change the orchestrator could only continue tables written by a recipe run, so a Lakehouse table such as "non-performing loans and total credit, 2021-01 to 2026-06" was a dead end: asking "when did the level change?" on it was refused as missing context, and the three analytics tools could only be reached by hand. Now the same question runs change_point on that table through the ordinary graph entry point, publishes the result as version 2 of the same artifact with version 1 as its parent, and the evidence file names the exact bytes of the input table. Operator-written versions load the same way.

The producer of a tool table is reported as what it is. A recipe artifact still says which script and version made it. A tool artifact says the tool's name and no script, so nothing downstream can mistake a Lakehouse table for a recipe's output.

## How it works

1. A version directory holds `table.csv` and one record beside it: `result.json` when a recipe run wrote it, `metadata.json` when a tool or an operator did.
2. The loader reads whichever record is present; a version with a table but no record is refused as missing context, as before.
3. For a `metadata.json` record it checks that the record names the same artifact id and version as the directory, so a copied version cannot pass as a new one.
4. It checks the table's sha256 against the record, so bytes that moved since they were cited are refused with the same code the recipe path uses.
5. A `tool` producer is kept as a name; a `script` producer written as `script_id@version` is parsed back into a script reference, and a record that does not parse is refused rather than treated as a tool.
6. The loaded table carries the rows as text, its columns, the producer, the tool name if any, and the parent link from the record.
7. The description handed to the model reads the month range from `month_start` for recipe tables and from `period` for tool tables, and names the producer as `{"tool": "lakehouse"}` when there is no script.
8. The rest of the run is unchanged: the recipe gets the rows, the verifiers recompute, and publishing writes version n+1 under the same id with the active version as parent.
9. The artifact projection used by the inspect step reads the same two records and reports the tool name and parent version for tool tables, with the bytes of recipe projections unchanged.

## How we know it works

- Ten new tests in `tests/test_tool_table_continuation.py`. They cover: a Lakehouse version loads with tool "lakehouse" and no script, and its cells equal what the typed table reader returns; an operator record parses back into its script reference; three malformed script records are refused; appended bytes are refused; a copied version directory is refused; a version with no record is missing context; the model's description names the tool and the 2021-01 to 2026-06 range; the projection names the tool and the `period` column.
- One graph test runs change_point on the Lakehouse table of non-performing loans and total credit (66 rows). It checks version 2 under the same id with version 1 as parent, the evidence `input_table_sha256` equal to the version 1 table hash, the series id bound to BDDK, verification marked safe, the regime column present, and version 1 unchanged.
- One graph test shows a recipe that insists on a Q01 parent still refuses a tool table with `missing_context` and publishes nothing.
- The suite went from 1042 to 1052 tests. Rerun with `python -m pytest -q`. On this Windows machine three web tests fail for a reason that predates this change: the document parser worker runs with a stripped environment and the Microsoft Store Python then cannot import the package. Nothing in those tests touches the loader.

## What it does not do

- It does not build the ratio column Q09 and Q04 need. That is the first gap in `docs/analysis/W3_Q09_ACTIVATION.md` and belongs to the recipe owner.
- It does not run the Lakehouse tool from the app. The graph still starts every turn with a recipe; a Lakehouse table becomes active only when something publishes it into the store and the session points at it.
- A recipe that requires a specific parent script, such as the Q02 deflation, still refuses a tool table. That is the intended behaviour and is tested.
- The reference-month check for Q02 now reads months from either key, but Q02 itself continues to require a Q01 parent, so tool tables never reach it.

## How to show it

1. Publish a Lakehouse table into the store for `bddk.nonperforming_loans.month_end` and `bddk.total_credit.month_end`, 2021-01 to 2026-06, and set it as the active table.
2. Ask "Takipteki alacakların seviyesi ne zaman değişti?" with the fixture selector choosing change_point on the non-performing loans column.
3. Point at the answer's artifact list: same id, version 2, parent version 1. Open `evidence.json` in the version 2 directory and show `input_table_sha256` next to the version 1 table hash in `metadata.json`.

## Decisions worth knowing

- The tool table's producer is `None` plus a tool name, not a made-up script reference. The table metadata contract documents that a tool has no script identity, and inventing one would put a false producer in every downstream record.
- Version and id in the record must match the directory. The typed table reader does not check this; the active-artifact path does, because lineage is the point of that path.
- The projection adds a `tool` field only when the table came from a tool, so every recipe projection hashes to the same value as before.
- The model sees `period` tables with the same `start_month` and `end_month` keys as before rather than a new pair of keys, so the selector prompt and its probes are unchanged.

## Files

- Loader and record parsing: `src/peanottsmor/evidence/artifacts.py`.
- Model-facing description and month reading: `src/peanottsmor/orchestration/execution.py`, used in `src/peanottsmor/orchestration/langgraph_adapter.py`.
- Projection: `src/peanottsmor/evidence/projection.py`.
- Tests: `tests/test_tool_table_continuation.py`.
- Record of the gap and its closure: `docs/analysis/W3_Q09_ACTIVATION.md`, section 2.
