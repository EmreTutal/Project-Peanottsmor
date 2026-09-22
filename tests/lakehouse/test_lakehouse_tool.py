"""The first public tool, and the first real refusals to cross the envelope.

`tests/core/test_tool_boundary.py` proves the translation against synthetic handlers.
This proves it against the library that actually raises: every refusal the
lakehouse has is provoked here with repository data and checked for the status
and code the agent will route on. A refusal that escaped as an exception would
not fail loudly -- it would end the run somewhere up the stack with a traceback
instead of a verdict the planner can repair.

The two cases worth naming:

* `evds.consumer_loans_and_cards.total` is registered, authoritative and
  correctly hashed, and a reviewer marked it `definition_mismatch` because it
  includes credit cards. The tool reports `invalid` / `series_not_ready` and
  carries the reviewed reason, rather than answering with a sourced wrong number.
* A FinTurk panel asked for as a wide table is refused, not silently reduced to
  whichever province sorted first.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import ExecutionStatus
from peanottsmor.lakehouse import build_series_table, column_name
from peanottsmor.tools import LakehouseToolRequest, run_lakehouse
from peanottsmor.tools.boundary import SUMMARY_BYTE_LIMIT

ROOT = Path(__file__).resolve().parents[2]

CREDIT = "bddk.housing_loans.total"
RATE = "evds.housing_loan_rate"
REJECTED = "evds.consumer_loans_and_cards.total"
PANEL = "finturk.credits.total_cash"


def call(**kwargs):
    defaults = {"start_month": "2021-02", "end_month": "2026-06"}
    return run_lakehouse(
        LakehouseToolRequest(**{**defaults, **kwargs}),
        catalog=load_catalog(ROOT),
        repo_root=ROOT,
    )


class TheSuccessPathTests(unittest.TestCase):
    def test_a_table_comes_back_with_a_shape_summary_and_no_rows_in_it(self) -> None:
        result = call(series_ids=(CREDIT, RATE))
        self.assertEqual(result.result.status, ExecutionStatus.OK)
        self.assertEqual(result.result.tool_name, "lakehouse")
        self.assertEqual(result.result.summary["row_count"], 65)
        self.assertEqual(result.result.summary["series_count"], 2)
        self.assertEqual(result.result.summary["grain"], "monthly")
        # The rate is read from the medallion Gold slice, the credit from day 1.
        self.assertEqual(
            result.result.summary["snapshot_ids"],
            ["day1.p0_monthly@27af3b282d65", "gold.evds_housing_loan_rate@05e4832c8032"],
        )
        self.assertIsNotNone(result.table)
        self.assertEqual(len(result.table.rows), 65)

    def test_the_tool_and_the_library_return_the_same_numbers(self) -> None:
        result = call(series_ids=(CREDIT, RATE))
        direct = build_series_table(
            (CREDIT, RATE),
            catalog=load_catalog(ROOT),
            repo_root=ROOT,
            start_period="2021-02",
            end_period="2026-06",
        )
        self.assertEqual(result.table.rows, direct.rows)

    def test_the_summary_stays_inside_the_budget_for_a_wide_request(self) -> None:
        """The reason the summary lists no per-series detail.

        Eleven ids with their units and rules would not fit, and the boundary
        would drop the digest of a request that was entirely legitimate.
        """

        many = (
            "bddk.total_credit.month_end",
            "bddk.total_deposits.month_end",
            "bddk.fx_deposits.month_end",
            "bddk.housing_loans.month_end",
            "bddk.vehicle_loans.month_end",
            "bddk.personal_loans.month_end",
            "bddk.individual_credit_cards.month_end",
            "bddk.sme_loans.month_end",
            "bddk.nonperforming_loans.month_end",
            "bddk.securities.month_end",
            "bddk.total_assets.month_end",
        )
        result = call(series_ids=many)
        self.assertEqual(result.result.status, ExecutionStatus.OK)
        self.assertEqual(result.result.summary["series_count"], len(many))
        size = len(
            json.dumps(
                result.result.summary, ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")
        )
        self.assertLess(size, SUMMARY_BYTE_LIMIT)


class TheRefusalsTests(unittest.TestCase):
    def test_more_than_two_datasets_fail_closed(self) -> None:
        result = call(
            series_ids=(CREDIT, RATE, "evds.commercial_loan_rate"),
        )
        self.assertEqual(result.result.status, ExecutionStatus.INVALID)
        self.assertEqual(result.result.error_code, "multi_dataset_join_unsupported")
        self.assertIsNone(result.table)

    def test_a_reviewer_rejected_series_is_invalid_with_the_reason(self) -> None:
        result = call(series_ids=(REJECTED,))
        self.assertEqual(result.result.status, ExecutionStatus.INVALID)
        self.assertEqual(result.result.error_code, "series_not_ready")
        self.assertIsNone(result.table)
        self.assertTrue(
            any("definition_mismatch" in w for w in result.result.warnings_tr)
        )

    def test_an_unregistered_id_is_invalid(self) -> None:
        result = call(series_ids=("bddk.not_a_series",))
        self.assertEqual(result.result.status, ExecutionStatus.INVALID)
        self.assertEqual(result.result.error_code, "series_not_registered")

    def test_months_nobody_published_are_invalid_and_repairable(self) -> None:
        result = call(series_ids=(CREDIT,), start_month="2015-01", end_month="2015-06")
        self.assertEqual(result.result.status, ExecutionStatus.INVALID)
        self.assertEqual(result.result.error_code, "data_out_of_range")

    def test_a_reversed_window_is_invalid(self) -> None:
        result = call(series_ids=(CREDIT,), start_month="2026-06", end_month="2021-02")
        self.assertEqual(result.result.status, ExecutionStatus.INVALID)
        self.assertEqual(result.result.error_code, "arguments_invalid")

    def test_a_panel_without_an_entity_is_refused_not_silently_reduced(self) -> None:
        result = call(series_ids=(PANEL,), start_month="2021-03", end_month="2026-06")
        self.assertEqual(result.result.status, ExecutionStatus.INVALID)
        self.assertEqual(result.result.error_code, "panel_requires_entity")

    def test_an_unknown_province_is_invalid(self) -> None:
        result = call(
            series_ids=(PANEL,),
            entity="ATLANTIS",
            start_month="2021-03",
            end_month="2026-06",
        )
        self.assertEqual(result.result.status, ExecutionStatus.INVALID)
        self.assertEqual(result.result.error_code, "panel_entity_unknown")

    def test_mixing_a_panel_with_a_series_is_refused(self) -> None:
        result = call(
            series_ids=(CREDIT, PANEL), start_month="2021-03", end_month="2026-06"
        )
        self.assertEqual(result.result.status, ExecutionStatus.INVALID)
        self.assertIsNone(result.table)


class ThePanelPathTests(unittest.TestCase):
    def test_a_named_province_reduces_to_a_time_series(self) -> None:
        result = call(
            series_ids=(PANEL,),
            entity="ANKARA",
            start_month="2021-03",
            end_month="2026-06",
        )
        self.assertEqual(result.result.status, ExecutionStatus.OK)
        self.assertEqual(result.result.summary["grain"], "quarterly")
        self.assertIsNotNone(result.table)
        self.assertTrue(all(column_name(PANEL) in row for row in result.table.rows))


if __name__ == "__main__":
    unittest.main()
