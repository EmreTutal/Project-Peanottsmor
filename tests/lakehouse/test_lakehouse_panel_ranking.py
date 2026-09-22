"""G17: entity aggregate/rank over a panel, with province/total double-counting
refused and the panel key check intact (Goal_Uygulama_Plani.md bölüm 7).

Panels were only ever reachable one entity at a time before T02
(`reduce_panel_to_series`, gated behind `LakehouseToolRequest.entity`) --
there was no way to rank *across* entities at all. `lakehouse.panel_to_arrow_table`
(`lakehouse/tables.py`) is the new capability: the full panel as one Arrow
table, which the existing, unmodified `sql` tool (`tools/sql.py`,
`lakehouse/sql.py`) can then `GROUP BY`/`ORDER BY`/`SUM` -- "the same generic
tools" the plan asks for, not a bespoke ranking tool.

The double-counting guard is a safe default, not a query-time check: an
aggregate row (`PanelTable.aggregate_entities`, e.g. `YURT DIŞI`) is dropped
by `panel_to_arrow_table` unless a caller explicitly asks to keep it, so a
query that sums or ranks "everything present" cannot accidentally double the
total against its own provinces. Asking to keep it also marks it
(`is_aggregate_entity`), so a query reconciling a published total can filter
on it explicitly instead of having to already know which entity name is the
total.

The panel key check itself -- one row per (period, entity), never two -- is
existing, unmodified behaviour
(`tests/lakehouse/test_lakehouse_binding.py::test_a_panel_with_a_duplicate_period_entity_key_fails_closed`),
exercised again here through the real FinTürk data to show it still holds
for the table `panel_to_arrow_table` is built from.
"""

from __future__ import annotations

import unittest
from pathlib import Path

import pyarrow.compute as pc

from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import ExecutionStatus
from peanottsmor.lakehouse import (
    IS_AGGREGATE_ENTITY_COLUMN,
    build_panel_table,
    panel_to_arrow_table,
)
from peanottsmor.tools.sql import SqlToolRequest, run_sql

ROOT = Path(__file__).resolve().parents[2]
CREDIT_SERIES = "finturk.credits.total_cash"
COLUMN = "finturk_credits_total_cash"


def _panel(start: str = "2021-03", end: str = "2021-03"):
    return build_panel_table(
        (CREDIT_SERIES,),
        catalog=load_catalog(ROOT),
        repo_root=ROOT,
        start_period=start,
        end_period=end,
    )


class RankingProvincesThroughTheRealSqlToolTests(unittest.TestCase):
    def test_the_top_three_provinces_are_ranked_correctly(self) -> None:
        panel = _panel()
        table = panel_to_arrow_table(panel)
        call = run_sql(
            SqlToolRequest(
                inputs=("panel",),
                query=(
                    f"SELECT sehir, {COLUMN} AS total FROM panel "
                    f"ORDER BY {COLUMN} DESC LIMIT 3"
                ),
            ),
            tables={"panel": table},
        )
        self.assertEqual(call.result.status, ExecutionStatus.OK)
        rows = call.verified.execution.rows
        self.assertEqual(len(rows), 3)
        totals = [row["total"] for row in rows]
        self.assertEqual(totals, sorted(totals, reverse=True))
        # A manual recompute from the panel object agrees with the ranked
        # SQL result -- not just "SQL ran", but the right provinces.
        manual = sorted(
            (row["sehir"], row[COLUMN]) for row in panel.rows if row["sehir"] != "YURT DIŞI"
        )
        top_manual = sorted(manual, key=lambda item: item[1], reverse=True)[:3]
        self.assertEqual([row["sehir"] for row in rows], [name for name, _ in top_manual])

    def test_aggregate_entities_are_excluded_by_default_so_a_naive_sum_is_safe(self) -> None:
        panel = _panel()
        table = panel_to_arrow_table(panel)
        self.assertNotIn("YURT DIŞI", table.column("sehir").to_pylist())
        call = run_sql(
            SqlToolRequest(inputs=("panel",), query=f"SELECT SUM({COLUMN}) AS total FROM panel"),
            tables={"panel": table},
        )
        self.assertEqual(call.result.status, ExecutionStatus.OK)
        province_only_total = call.verified.execution.rows[0]["total"]

        # Proof the exclusion is load-bearing: including the aggregate row
        # and naively summing everything DOES double-count against the sum
        # of provinces alone -- exactly what the default avoids by construction.
        with_aggregate = panel_to_arrow_table(panel, include_aggregate_entities=True)
        naive_total = pc.sum(with_aggregate.column(COLUMN)).as_py()
        self.assertNotEqual(naive_total, province_only_total)
        self.assertGreater(naive_total, province_only_total)

    def test_including_aggregates_marks_them_so_a_careful_query_can_exclude_them(self) -> None:
        panel = _panel()
        table = panel_to_arrow_table(panel, include_aggregate_entities=True)
        self.assertIn(IS_AGGREGATE_ENTITY_COLUMN, table.column_names)
        call = run_sql(
            SqlToolRequest(
                inputs=("panel",),
                query=(
                    f"SELECT SUM({COLUMN}) AS total FROM panel "
                    f"WHERE NOT {IS_AGGREGATE_ENTITY_COLUMN}"
                ),
            ),
            tables={"panel": table},
        )
        self.assertEqual(call.result.status, ExecutionStatus.OK)
        careful_total = call.verified.execution.rows[0]["total"]

        default_table = panel_to_arrow_table(panel)
        province_only_total = pc.sum(default_table.column(COLUMN)).as_py()
        self.assertEqual(careful_total, province_only_total)

    def test_the_aggregate_row_itself_is_still_reachable_when_reconciling_a_total(self) -> None:
        panel = _panel()
        table = panel_to_arrow_table(panel, include_aggregate_entities=True)
        call = run_sql(
            SqlToolRequest(
                inputs=("panel",),
                query=(
                    f"SELECT {COLUMN} FROM panel WHERE sehir = 'YURT DIŞI'"
                ),
            ),
            tables={"panel": table},
        )
        self.assertEqual(call.result.status, ExecutionStatus.OK)
        self.assertEqual(len(call.verified.execution.rows), 1)


class PanelKeyUniquenessStillHoldsForThisDataTests(unittest.TestCase):
    def test_every_period_entity_pair_in_the_real_panel_is_unique(self) -> None:
        panel = _panel(start="2021-03", end="2021-12")
        table = panel_to_arrow_table(panel, include_aggregate_entities=True)
        call = run_sql(
            SqlToolRequest(
                inputs=("panel",),
                query=(
                    "SELECT sehir, period, COUNT(*) AS n FROM panel "
                    "GROUP BY sehir, period HAVING COUNT(*) > 1"
                ),
            ),
            tables={"panel": table},
        )
        self.assertEqual(call.result.status, ExecutionStatus.OK)
        self.assertEqual(call.verified.execution.rows, ())


if __name__ == "__main__":
    unittest.main()
