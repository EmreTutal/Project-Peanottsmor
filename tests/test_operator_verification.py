"""Do the operator verifiers actually catch a wrong number?

The interesting question about a verifier is never whether it passes on correct
output -- a function returning PASSED unconditionally does that too. It is
whether it fails on corrupted output. So most of these tests take a table an
operator produced, change one cell or one record, and assert the verdict turns.

`verification/operators.py` imports nothing from `analytics/operators/`, which
is what makes the pass meaningful: the arithmetic is stated twice, in two files,
and the check is that the two agree.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from peanottsmor.analytics.operators import (
    DeflateParams,
    DeltaParams,
    FilterMonthsParams,
    PctChangeParams,
    RatioParams,
    RebaseIndexParams,
    apply_deflate,
    apply_delta,
    apply_filter_months,
    apply_pct_change,
    apply_ratio,
    apply_rebase_index,
)
from peanottsmor.contracts import (
    AssertionStatus,
    DerivedTable,
    Frequency,
    MeasureType,
    ScriptRef,
    TableColumn,
)
from peanottsmor.verification.base import VerificationInput
from peanottsmor.verification.operators import (
    DEFLATE_ID,
    DELTA_ID,
    FILTER_CODE,
    FILTER_MONTHS_ID,
    LINEAGE_CODE,
    LINEAGE_ID,
    MISMATCH_CODE,
    PCT_CHANGE_ID,
    RATIO_ID,
    REBASE_INDEX_ID,
    UNREADABLE_CODE,
    verify_deflate_recomputed,
    verify_delta_recomputed,
    verify_filter_months_applied,
    verify_lineage_intact,
    verify_pct_change_recomputed,
    verify_ratio_recomputed,
    verify_rebase_index_recomputed,
)
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.verification.registry import PENDING_VERIFIERS, VERIFIERS

ROOT = Path(__file__).resolve().parents[1]
REF = ScriptRef(script_id="delta", version="1.0.0")


def a_table(values: list[float | None], name: str = "value") -> DerivedTable:
    periods = tuple(f"2021-{index + 1:02d}" for index in range(len(values)))
    return DerivedTable(
        periods=periods,
        source_columns=(
            TableColumn(
                name=name,
                series_id="test.series",
                source_column="raw",
                dataset_id="test_dataset",
                snapshot_id="test_dataset@000000000000",
                unit="milyon TL",
                measure_type=MeasureType.STOCK,
                frequency=Frequency.MONTHLY,
                aggregation_rule="as_is",
            ),
        ),
        rows=tuple(
            {"period": period, name: value}
            for period, value in zip(periods, values, strict=True)
        ),
        snapshot_ids=("test_dataset@000000000000",),
        series_ids=("test.series",),
    )


def an_input(table: DerivedTable) -> VerificationInput:
    return VerificationInput(
        run_id="run_1",
        script_ref=REF,
        table_rows=tuple(dict(row) for row in table.rows),
        derived_table=table,
    )


def with_cell(table: DerivedTable, index: int, column: str, value) -> DerivedTable:
    """The same table with one cell changed. The corruption these tests need."""

    rows = [dict(row) for row in table.rows]
    rows[index][column] = value
    return table.model_copy(update={"rows": tuple(rows)})


class DeltaVerifierTests(unittest.TestCase):
    def setUp(self) -> None:
        self.table = apply_delta(
            DeltaParams(column="value"), a_table([100.0, 110.0, 105.0])
        ).table

    def test_a_correct_delta_column_passes(self) -> None:
        check = verify_delta_recomputed(an_input(self.table))

        self.assertIs(check.status, AssertionStatus.PASSED)

    def test_one_wrong_cell_fails_and_names_the_period(self) -> None:
        corrupted = with_cell(self.table, 1, "value_delta", 11.0)

        check = verify_delta_recomputed(an_input(corrupted))

        self.assertIs(check.status, AssertionStatus.FAILED)
        self.assertEqual(check.failure_code, MISMATCH_CODE)
        self.assertIn("2021-02", str(check.observed))

    def test_a_first_row_filled_with_zero_fails(self) -> None:
        # The exact mistake the operator avoids: a zero that reads as "no
        # change" for a period that has no predecessor.
        corrupted = with_cell(self.table, 0, "value_delta", 0.0)

        check = verify_delta_recomputed(an_input(corrupted))

        self.assertIs(check.status, AssertionStatus.FAILED)

    def test_a_filled_gap_fails(self) -> None:
        table = apply_delta(
            DeltaParams(column="value"), a_table([100.0, None, 130.0])
        ).table
        corrupted = with_cell(table, 2, "value_delta", 30.0)

        check = verify_delta_recomputed(an_input(corrupted))

        self.assertIs(check.status, AssertionStatus.FAILED)

    def test_a_table_with_no_delta_column_is_not_applicable(self) -> None:
        check = verify_delta_recomputed(an_input(a_table([1.0, 2.0])))

        self.assertIs(check.status, AssertionStatus.NOT_APPLICABLE)

    def test_a_result_with_no_derived_table_is_not_applicable(self) -> None:
        data = VerificationInput(
            run_id="run_1", script_ref=REF, table_rows=({"period": "2021-01"},)
        )

        self.assertIs(
            verify_delta_recomputed(data).status, AssertionStatus.NOT_APPLICABLE
        )

    def test_an_unreadable_cell_is_not_testable_rather_than_passed(self) -> None:
        # Not running is never the same as passing.
        corrupted = with_cell(self.table, 1, "value_delta", "bilinmiyor")

        check = verify_delta_recomputed(an_input(corrupted))

        self.assertIs(check.status, AssertionStatus.NOT_TESTABLE)
        self.assertEqual(check.failure_code, UNREADABLE_CODE)


class PctChangeVerifierTests(unittest.TestCase):
    def test_a_correct_column_passes(self) -> None:
        table = apply_pct_change(
            PctChangeParams(column="value"), a_table([100.0, 110.0, 99.0])
        ).table

        self.assertIs(
            verify_pct_change_recomputed(an_input(table)).status,
            AssertionStatus.PASSED,
        )

    def test_a_wrong_cell_fails(self) -> None:
        table = apply_pct_change(
            PctChangeParams(column="value"), a_table([100.0, 110.0])
        ).table
        corrupted = with_cell(table, 1, "value_pct_change", 9.5)

        check = verify_pct_change_recomputed(an_input(corrupted))

        self.assertIs(check.status, AssertionStatus.FAILED)

    def test_a_zero_base_month_left_empty_passes(self) -> None:
        table = apply_pct_change(
            PctChangeParams(column="value"), a_table([0.0, 50.0, 60.0])
        ).table

        self.assertIs(
            verify_pct_change_recomputed(an_input(table)).status,
            AssertionStatus.PASSED,
        )

    def test_a_zero_base_month_filled_in_fails(self) -> None:
        # Division by zero producing a number is the failure this catches; the
        # verifier reaches "undefined" on its own rather than by asking the
        # operator what it decided.
        table = apply_pct_change(
            PctChangeParams(column="value"), a_table([0.0, 50.0])
        ).table
        corrupted = with_cell(table, 1, "value_pct_change", 5000.0)

        check = verify_pct_change_recomputed(an_input(corrupted))

        self.assertIs(check.status, AssertionStatus.FAILED)


class RebaseIndexVerifierTests(unittest.TestCase):
    def setUp(self) -> None:
        self.table = apply_rebase_index(
            RebaseIndexParams(column="value", base_period="2021-01"),
            a_table([200.0, 250.0, 150.0]),
        ).table

    def test_a_correct_index_passes(self) -> None:
        self.assertIs(
            verify_rebase_index_recomputed(an_input(self.table)).status,
            AssertionStatus.PASSED,
        )

    def test_a_wrong_cell_fails(self) -> None:
        corrupted = with_cell(self.table, 2, "value_index_2021_01", 80.0)

        check = verify_rebase_index_recomputed(an_input(corrupted))

        self.assertIs(check.status, AssertionStatus.FAILED)
        self.assertEqual(check.failure_code, MISMATCH_CODE)

    def test_a_base_period_that_is_not_one_hundred_fails(self) -> None:
        # Checked separately from the row loop: the base being exactly 100 is
        # what makes the column an index rather than a ratio.
        rows = [dict(row) for row in self.table.rows]
        for row in rows:
            row["value_index_2021_01"] = float(row["value_index_2021_01"]) * 2
        corrupted = self.table.model_copy(update={"rows": tuple(rows)})

        check = verify_rebase_index_recomputed(an_input(corrupted))

        self.assertIs(check.status, AssertionStatus.FAILED)

    def test_the_base_period_is_read_from_the_columns_own_params(self) -> None:
        table = apply_rebase_index(
            RebaseIndexParams(column="value", base_period="2021-03"),
            a_table([200.0, 250.0, 400.0]),
        ).table

        check = verify_rebase_index_recomputed(an_input(table))

        self.assertIs(check.status, AssertionStatus.PASSED)


class LineageVerifierTests(unittest.TestCase):
    def setUp(self) -> None:
        once = apply_delta(DeltaParams(column="value"), a_table([100.0, 110.0])).table
        self.table = apply_pct_change(PctChangeParams(column="value"), once).table

    def test_an_intact_pipeline_passes(self) -> None:
        self.assertIs(
            verify_lineage_intact(an_input(self.table)).status, AssertionStatus.PASSED
        )

    def test_a_missing_lineage_step_fails(self) -> None:
        # A published number from an operator nobody recorded running.
        corrupted = self.table.model_copy(update={"lineage": self.table.lineage[:1]})

        check = verify_lineage_intact(an_input(corrupted))

        self.assertIs(check.status, AssertionStatus.FAILED)
        self.assertEqual(check.failure_code, LINEAGE_CODE)

    def test_steps_recorded_out_of_order_fail(self) -> None:
        corrupted = self.table.model_copy(
            update={"lineage": tuple(reversed(self.table.lineage))}
        )

        self.assertIs(
            verify_lineage_intact(an_input(corrupted)).status, AssertionStatus.FAILED
        )

    def test_a_dropped_source_column_fails(self) -> None:
        # The input gone leaves a delta column whose values nothing explains.
        rows = tuple(
            {key: value for key, value in row.items() if key != "value"}
            for row in self.table.rows
        )
        corrupted = self.table.model_copy(update={"rows": rows})

        check = verify_lineage_intact(an_input(corrupted))

        self.assertIs(check.status, AssertionStatus.FAILED)

    def test_published_rows_differing_from_the_table_fail(self) -> None:
        # If these ever differ, every other check verified something other
        # than what was published.
        data = VerificationInput(
            run_id="run_1",
            script_ref=REF,
            table_rows=({"period": "2021-01", "value": 1.0},),
            derived_table=self.table,
        )

        check = verify_lineage_intact(data)

        self.assertIs(check.status, AssertionStatus.FAILED)
        self.assertEqual(check.failure_code, LINEAGE_CODE)

    def test_a_table_with_no_operator_applied_is_not_applicable(self) -> None:
        self.assertIs(
            verify_lineage_intact(an_input(a_table([1.0, 2.0]))).status,
            AssertionStatus.NOT_APPLICABLE,
        )


def a_two_column_table(
    left: list[float | None],
    right: list[float | None],
    *,
    right_measure: MeasureType = MeasureType.STOCK,
    right_unit: str = "milyon TL",
) -> DerivedTable:
    periods = tuple(f"2021-{index + 1:02d}" for index in range(len(left)))

    def described(name: str, measure: MeasureType, unit: str) -> TableColumn:
        return TableColumn(
            name=name,
            series_id=f"test.{name}",
            source_column=name,
            dataset_id="test_dataset",
            snapshot_id="test_dataset@000000000000",
            unit=unit,
            measure_type=measure,
            frequency=Frequency.MONTHLY,
            aggregation_rule="as_is",
        )

    return DerivedTable(
        periods=periods,
        source_columns=(
            described("part", MeasureType.STOCK, "milyon TL"),
            described("whole", right_measure, right_unit),
        ),
        rows=tuple(
            {"period": period, "part": one, "whole": other}
            for period, one, other in zip(periods, left, right, strict=True)
        ),
        snapshot_ids=("test_dataset@000000000000",),
        series_ids=("test.part", "test.whole"),
    )


class RatioVerifierTests(unittest.TestCase):
    def setUp(self) -> None:
        self.table = apply_ratio(
            RatioParams(numerator="part", denominator="whole"),
            a_two_column_table([25.0, 30.0], [100.0, 120.0]),
        ).table

    def test_a_correct_share_passes(self) -> None:
        self.assertIs(
            verify_ratio_recomputed(an_input(self.table)).status,
            AssertionStatus.PASSED,
        )

    def test_a_wrong_cell_fails(self) -> None:
        corrupted = with_cell(self.table, 1, "part_share_of_whole", 26.0)

        check = verify_ratio_recomputed(an_input(corrupted))

        self.assertIs(check.status, AssertionStatus.FAILED)
        self.assertEqual(check.failure_code, MISMATCH_CODE)

    def test_a_zero_denominator_filled_in_fails(self) -> None:
        table = apply_ratio(
            RatioParams(numerator="part", denominator="whole"),
            a_two_column_table([25.0], [0.0]),
        ).table
        corrupted = with_cell(table, 0, "part_share_of_whole", 999.0)

        self.assertIs(
            verify_ratio_recomputed(an_input(corrupted)).status,
            AssertionStatus.FAILED,
        )

    def test_a_table_with_no_share_is_not_applicable(self) -> None:
        self.assertIs(
            verify_ratio_recomputed(an_input(a_table([1.0, 2.0]))).status,
            AssertionStatus.NOT_APPLICABLE,
        )


class DeflateVerifierTests(unittest.TestCase):
    def setUp(self) -> None:
        self.table = apply_deflate(
            DeflateParams(
                column="part", price_column="whole", base_period="2021-01"
            ),
            a_two_column_table(
                [100.0, 200.0],
                [50.0, 100.0],
                right_measure=MeasureType.INDEX,
                right_unit="2025=100",
            ),
        ).table

    def test_a_correct_deflation_passes(self) -> None:
        self.assertIs(
            verify_deflate_recomputed(an_input(self.table)).status,
            AssertionStatus.PASSED,
        )

    def test_a_wrong_cell_fails(self) -> None:
        corrupted = with_cell(self.table, 1, "part_real_2021_01", 101.0)

        check = verify_deflate_recomputed(an_input(corrupted))

        self.assertIs(check.status, AssertionStatus.FAILED)
        self.assertEqual(check.failure_code, MISMATCH_CODE)

    def test_a_base_month_that_moved_off_its_nominal_value_fails(self) -> None:
        # At t = base the factor is exactly one; this is where a rounding or
        # ordering mistake shows up before it shows up anywhere subtle.
        corrupted = with_cell(self.table, 0, "part_real_2021_01", 99.0)

        self.assertIs(
            verify_deflate_recomputed(an_input(corrupted)).status,
            AssertionStatus.FAILED,
        )

    def test_a_nominal_value_carried_into_an_empty_price_month_fails(self) -> None:
        table = apply_deflate(
            DeflateParams(
                column="part", price_column="whole", base_period="2021-01"
            ),
            a_two_column_table(
                [100.0, 200.0],
                [50.0, None],
                right_measure=MeasureType.INDEX,
                right_unit="2025=100",
            ),
        ).table
        corrupted = with_cell(table, 1, "part_real_2021_01", 200.0)

        self.assertIs(
            verify_deflate_recomputed(an_input(corrupted)).status,
            AssertionStatus.FAILED,
        )


class FilterMonthsVerifierTests(unittest.TestCase):
    def setUp(self) -> None:
        self.parent = a_table([10.0, 40.0, 25.0, 5.0])
        self.table = apply_filter_months(
            FilterMonthsParams(column="value", predicate_id="above", threshold=20.0),
            self.parent,
        ).table

    def test_a_correct_filter_passes(self) -> None:
        self.assertIs(
            verify_filter_months_applied(an_input(self.table)).status,
            AssertionStatus.PASSED,
        )

    def test_a_surviving_period_that_fails_the_condition_is_caught(self) -> None:
        rows = (*self.table.rows, {"period": "2021-04", "value": 5.0})
        corrupted = self.table.model_copy(update={"rows": rows})

        check = verify_filter_months_applied(an_input(corrupted))

        self.assertIs(check.status, AssertionStatus.FAILED)
        self.assertEqual(check.failure_code, FILTER_CODE)

    def test_a_wrongly_dropped_period_is_caught_only_with_the_parent(self) -> None:
        # Kept rows alone prove nothing wrong survived; whether something right
        # was dropped needs the table before the filter.
        short = self.table.model_copy(update={"rows": self.table.rows[:1]})

        without_parent = verify_filter_months_applied(an_input(short))
        with_parent = verify_filter_months_applied(
            VerificationInput(
                run_id="run_1",
                script_ref=REF,
                table_rows=tuple(dict(row) for row in short.rows),
                derived_table=short,
                parent_rows=tuple(dict(row) for row in self.parent.rows),
            )
        )

        self.assertIs(without_parent.status, AssertionStatus.PASSED)
        self.assertIs(with_parent.status, AssertionStatus.FAILED)

    def test_the_verdict_says_which_half_it_established(self) -> None:
        self.assertIn(
            "yalnız kalan",
            str(verify_filter_months_applied(an_input(self.table)).observed),
        )

    def test_a_table_with_no_filter_step_is_not_applicable(self) -> None:
        self.assertIs(
            verify_filter_months_applied(an_input(a_table([1.0, 2.0]))).status,
            AssertionStatus.NOT_APPLICABLE,
        )


class RegistrationTests(unittest.TestCase):
    def test_every_operator_verifier_is_registered(self) -> None:
        for verifier_id in (
            DELTA_ID,
            PCT_CHANGE_ID,
            REBASE_INDEX_ID,
            RATIO_ID,
            DEFLATE_ID,
            FILTER_MONTHS_ID,
            LINEAGE_ID,
        ):
            self.assertIn(verifier_id, VERIFIERS)

    def test_every_operator_check_but_the_filter_is_bound_to_a_template(self) -> None:
        # Two pipeline recipes compose operators, and Q02 reaches its numbers
        # through one. Being in both places would mean claiming a check is
        # unreachable while a template names it.
        declared = {
            verifier_id
            for template in PLAN_TEMPLATES.values()
            for verifier_id in template.verifier_ids
        }

        for verifier_id in (
            DELTA_ID,
            PCT_CHANGE_ID,
            REBASE_INDEX_ID,
            RATIO_ID,
            DEFLATE_ID,
            LINEAGE_ID,
        ):
            with self.subTest(verifier_id):
                self.assertIn(verifier_id, declared)
                self.assertNotIn(verifier_id, PENDING_VERIFIERS)

    def test_the_filter_check_is_pending_with_a_stated_reason(self) -> None:
        # A verifier nobody runs reads as coverage the plans do not have, so
        # being unreachable costs a written reason. This one's reason is about
        # its own rule: without `parent_rows` it could establish only half of it.
        self.assertIn(FILTER_MONTHS_ID, PENDING_VERIFIERS)
        self.assertGreater(len(PENDING_VERIFIERS[FILTER_MONTHS_ID]), 40)

    def test_the_verifiers_do_not_import_the_operators_they_check(self) -> None:
        # The independence rule, asserted rather than trusted to review: a check
        # that called the producer's helpers would agree with it when both are
        # wrong.
        source = (
            ROOT / "src" / "peanottsmor" / "verification" / "operators.py"
        ).read_text(encoding="utf-8")
        imports = [
            line
            for line in source.splitlines()
            if line.startswith(("import ", "from "))
        ]

        self.assertTrue(imports)
        for line in imports:
            self.assertNotIn("analytics", line, line)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
