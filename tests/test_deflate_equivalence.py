"""Does `deflate@1.0.0` produce Q02's numbers, month for month?

Q02 has four verifiers, a reference-month defaulting rule and a Turkish warning
attached to it. Rewriting it on top of the operator is a migration, and the
migration is only safe to claim if the operator already agrees with the recipe
on the numbers. This is that claim, fixed as a test before anything moves --
the same shape the catalog migration used: prove the two paths agree first, then
switch, so the switch can show it preserved value instead of asserting it.

The two paths differ in exactly one respect on purpose, and it is not the
arithmetic: Q02 reads CPI off the reviewed dataset itself, while the operator
requires the price column to be in the table already. So the setup here asks the
lakehouse for both series -- which is what a plan step would do -- and that
difference is the reason `snapshot_ids` stays complete on the operator path.
"""

from __future__ import annotations

import unittest
from decimal import Decimal
from pathlib import Path

from peanottsmor.analytics.operators import DeflateParams, apply_deflate
from peanottsmor.analytics.recipes.deflate_housing_credit import (
    SCRIPT_REF as Q02_REF,
    DeflateHousingCreditParams,
    deflate_housing_credit,
)
from peanottsmor.analytics.recipes.housing_credit_rate import (
    SCRIPT_REF as Q01_REF,
    HousingCreditRateParams,
    analyze_housing_credit_rate,
)
from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import (
    ActiveArtifactRef,
    AssertionStatus,
    lift_series_table,
)
from peanottsmor.lakehouse import build_series_table, column_name
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.scripts.spec import ExecutionContext
from peanottsmor.verification.base import VerificationInput
from peanottsmor.verification.deflate import verify_matches_operator
from peanottsmor.verification.operators import verify_deflate_recomputed
from peanottsmor.verification.registry import PENDING_VERIFIERS

ROOT = Path(__file__).resolve().parents[1]

CREDIT = "bddk.housing_loans.total"
CPI = "evds.cpi"
CREDIT_COLUMN = column_name(CREDIT)
CPI_COLUMN = column_name(CPI)

START, END = "2021-01", "2021-12"
BASE_MONTH = "2021-06"


def q02_rows(base_month: str) -> list[dict[str, object]]:
    """Run Q01 then Q02 exactly as the MVP does, and hand back Q02's table."""

    context = ExecutionContext(repo_root=ROOT)
    q01 = analyze_housing_credit_rate(
        HousingCreditRateParams(start_month=START, end_month=END), context
    )
    continuation = ExecutionContext(
        repo_root=ROOT,
        active_artifact=ActiveArtifactRef(artifact_id="artifact_test", version=1),
        active_rows=tuple(q01.table_rows),
        active_producer=Q01_REF,
    )
    payload = deflate_housing_credit(
        DeflateHousingCreditParams(base_month=base_month), continuation
    )
    return payload.table_rows


def operator_rows(base_month: str):
    """The same deflation as a plan step: lakehouse brings both series, then one operator."""

    table = lift_series_table(
        build_series_table(
            (CREDIT, CPI),
            catalog=load_catalog(ROOT),
            repo_root=ROOT,
            start_period=START,
            end_period=END,
        )
    )
    return apply_deflate(
        DeflateParams(
            column=CREDIT_COLUMN,
            price_column=CPI_COLUMN,
            base_period=base_month,
        ),
        table,
    ).table


class TheTwoPathsAgreeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.recipe = q02_rows(BASE_MONTH)
        self.operator = operator_rows(BASE_MONTH)
        self.real_column = f"housing_loans_real_{BASE_MONTH.replace('-', '_')}_try_million"
        self.operator_column = f"{CREDIT_COLUMN}_real_{BASE_MONTH.replace('-', '_')}"

    def test_the_two_paths_cover_the_same_months(self) -> None:
        self.assertEqual(
            [str(row["month_start"])[:7] for row in self.recipe],
            [str(row["period"]) for row in self.operator.rows],
        )

    def test_every_deflated_value_matches_to_the_last_published_digit(self) -> None:
        for recipe_row, operator_row in zip(
            self.recipe, self.operator.rows, strict=True
        ):
            month = str(recipe_row["month_start"])[:7]
            with self.subTest(month):
                self.assertEqual(
                    Decimal(str(recipe_row[self.real_column])),
                    Decimal(str(operator_row[self.operator_column])),
                )

    def test_the_base_month_comes_back_as_its_own_nominal_value(self) -> None:
        # At t = base the factor is exactly one. True on both paths, and the
        # cheapest place a rounding or ordering mistake would surface.
        for row in self.operator.rows:
            if row["period"] == BASE_MONTH:
                self.assertEqual(
                    Decimal(str(row[CREDIT_COLUMN])),
                    Decimal(str(row[self.operator_column])),
                )
                break
        else:  # pragma: no cover - the base month is inside the window
            self.fail(f"{BASE_MONTH} tabloda yok")

    def test_the_agreement_holds_for_a_different_base_month(self) -> None:
        # One matching base month could be a coincidence of that month's CPI.
        recipe = q02_rows("2021-02")
        operator = operator_rows("2021-02")
        recipe_column = "housing_loans_real_2021_02_try_million"
        operator_column = f"{CREDIT_COLUMN}_real_2021_02"

        for recipe_row, operator_row in zip(recipe, operator.rows, strict=True):
            self.assertEqual(
                Decimal(str(recipe_row[recipe_column])),
                Decimal(str(operator_row[operator_column])),
            )


class WhatTheOperatorPathAddsTests(unittest.TestCase):
    def test_the_operator_path_records_the_cpi_snapshot_the_recipe_does_not(self) -> None:
        # Q02 reads CPI through `load_housing_dataset`, so the CPI file is not
        # in the produced table's snapshot list. On the operator path the
        # lakehouse brought it, and it is.
        operator = operator_rows(BASE_MONTH)

        self.assertIn(CPI, operator.series_ids)
        self.assertTrue(operator.snapshot_ids)

    def test_the_operator_records_which_columns_the_number_came_from(self) -> None:
        operator = operator_rows(BASE_MONTH)
        column = operator.derived_columns[0]

        self.assertEqual(column.producer.script_id, "deflate")
        self.assertEqual(column.inputs, (CREDIT_COLUMN, CPI_COLUMN))
        self.assertEqual(column.params, {"base_period": BASE_MONTH})
        self.assertIn(BASE_MONTH, column.unit)


class TheMigrationIsVerifiedNotJustTestedTests(unittest.TestCase):
    """The two checks the migration made possible, on a real Q02 payload.

    An equivalence test proves the two paths agree today. It runs in CI, not in
    a run. These are the checks that fire when the recipe actually executes --
    and the second exists because the migration opened a seam: Q02 computes on
    a table keyed on `period` and publishes on rows keyed on `month_start`, so a
    correctly computed column can still land on the wrong rows.
    """

    def setUp(self) -> None:
        context = ExecutionContext(repo_root=ROOT)
        q01 = analyze_housing_credit_rate(
            HousingCreditRateParams(start_month=START, end_month=END), context
        )
        self.parent_rows = tuple(dict(row) for row in q01.table_rows)
        continuation = ExecutionContext(
            repo_root=ROOT,
            active_artifact=ActiveArtifactRef(artifact_id="artifact_test", version=1),
            active_rows=tuple(q01.table_rows),
            active_producer=Q01_REF,
        )
        self.payload = deflate_housing_credit(
            DeflateHousingCreditParams(base_month=BASE_MONTH), continuation
        )

    def _input(self, rows=None) -> VerificationInput:
        return VerificationInput(
            run_id="run_1",
            script_ref=Q02_REF,
            arguments={"base_month": BASE_MONTH},
            table_rows=tuple(dict(row) for row in (rows or self.payload.table_rows)),
            summary=dict(self.payload.result.summary),
            evidence=dict(self.payload.evidence),
            parent_rows=self.parent_rows,
            derived_table=self.payload.derived_table,
        )

    def test_the_payload_carries_the_operator_table(self) -> None:
        # Without this the operator checks report NOT_APPLICABLE on a run that
        # used an operator from end to end.
        self.assertIsNotNone(self.payload.derived_table)
        self.assertEqual(
            self.payload.derived_table.derived_columns[0].producer.script_id, "deflate"
        )

    def test_the_operator_check_actually_runs_rather_than_standing_down(self) -> None:
        check = verify_deflate_recomputed(self._input())

        self.assertIs(check.status, AssertionStatus.PASSED)

    def test_the_published_column_is_confirmed_to_be_the_operators(self) -> None:
        check = verify_matches_operator(self._input())

        self.assertIs(check.status, AssertionStatus.PASSED)

    def test_a_value_landing_on_the_wrong_month_is_caught(self) -> None:
        # The seam: arithmetic correct, mapping wrong. Every other Q02 check
        # reads only the published table and would pass this.
        rows = [dict(row) for row in self.payload.table_rows]
        column = f"housing_loans_real_{BASE_MONTH.replace('-', '_')}_try_million"
        rows[0][column], rows[1][column] = rows[1][column], rows[0][column]

        check = verify_matches_operator(self._input(rows))

        self.assertIs(check.status, AssertionStatus.FAILED)
        self.assertEqual(check.failure_code, "operator_value_not_carried")

    def test_a_payload_without_an_operator_table_stands_down(self) -> None:
        data = VerificationInput(
            run_id="run_1",
            script_ref=Q02_REF,
            table_rows=tuple(dict(row) for row in self.payload.table_rows),
            evidence=dict(self.payload.evidence),
        )

        self.assertIs(
            verify_matches_operator(data).status, AssertionStatus.NOT_APPLICABLE
        )

    def test_both_checks_are_bound_to_q02s_plan_template(self) -> None:
        # Registered and reachable: a verifier nobody runs reads as coverage
        # the plans do not have.
        bound = PLAN_TEMPLATES["deflate_housing_credit"].verifier_ids

        self.assertIn("operator.deflate_recomputed", bound)
        self.assertIn("deflate.matches_operator", bound)
        self.assertNotIn("operator.deflate_recomputed", PENDING_VERIFIERS)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
