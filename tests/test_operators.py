"""The three operators, and the four ways each of them says no.

Section 5d's trade was: no query language, and in exchange every derived value
comes from a named, versioned operator that a verifier can recompute. These
tests hold the operator end of that -- the arithmetic, the units, and the
refusals -- against both synthetic tables, where a gap or a zero can be placed
deliberately, and the real reviewed files, where the measure types are whatever
the data team registered.

The unit rules get as much attention as the arithmetic. A delta of two rates in
"yüzde" rather than "yüzde puan" is a wrong number wearing a right-looking
label, and `contracts/common.py` names measure-type confusion the project's top
failure mode.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from peanottsmor.analytics.operators import (
    BASE_PERIOD_OUT_OF_RANGE,
    COLUMN_ALREADY_EXISTS,
    COLUMN_NOT_FOUND,
    MEASURE_TYPE_UNSUPPORTED,
    PERCENT,
    PERCENTAGE_POINT,
    DeltaParams,
    OperatorError,
    PctChangeParams,
    RebaseIndexParams,
    apply_delta,
    apply_pct_change,
    apply_rebase_index,
)
from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import (
    DerivedTable,
    Frequency,
    MeasureType,
    ScriptRef,
    TableColumn,
    lift_series_table,
)
from peanottsmor.lakehouse import build_series_table, column_name
from peanottsmor.scripts.registry import RegistryError, build_registry

ROOT = Path(__file__).resolve().parents[1]
CREDIT = "bddk.housing_loans.total"
RATE = "evds.housing_loan_rate"
CREDIT_COLUMN = column_name(CREDIT)
RATE_COLUMN = column_name(RATE)


def a_real_table(start: str = "2021-02", end: str = "2021-06") -> DerivedTable:
    return lift_series_table(
        build_series_table(
            (CREDIT, RATE),
            catalog=load_catalog(ROOT),
            repo_root=ROOT,
            start_period=start,
            end_period=end,
        )
    )


def a_made_up_table(
    values: list[float | None],
    *,
    measure_type: MeasureType = MeasureType.STOCK,
    unit: str = "milyon TL",
    name: str = "value",
) -> DerivedTable:
    """A table with values chosen to hit a case the reviewed files do not have.

    Gaps and zero bases are the interesting cases and the packaged data has
    neither, so they are constructed rather than hunted for.
    """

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
                unit=unit,
                measure_type=measure_type,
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


class DeltaTests(unittest.TestCase):
    def test_the_difference_is_taken_against_the_previous_period(self) -> None:
        table = a_made_up_table([100.0, 110.0, 105.0])

        result = apply_delta(DeltaParams(column="value"), table).table

        self.assertEqual(
            [row["value_delta"] for row in result.rows], [None, 10.0, -5.0]
        )

    def test_the_first_period_is_empty_rather_than_zero(self) -> None:
        # Zero there reads as "no change", which is a claim about a period that
        # does not exist.
        table = a_made_up_table([100.0, 110.0])

        result = apply_delta(DeltaParams(column="value"), table).table

        self.assertIsNone(result.rows[0]["value_delta"])

    def test_a_gap_stays_a_gap_on_both_sides_of_it(self) -> None:
        table = a_made_up_table([100.0, None, 130.0, 140.0])

        result = apply_delta(DeltaParams(column="value"), table).table

        # The missing month has no delta, and neither does the month after it:
        # there is nothing to have changed from.
        self.assertEqual(
            [row["value_delta"] for row in result.rows], [None, None, None, 10.0]
        )

    def test_a_difference_of_rates_is_in_percentage_points(self) -> None:
        table = a_made_up_table(
            [20.0, 21.5], measure_type=MeasureType.RATE, unit="yüzde"
        )

        result = apply_delta(DeltaParams(column="value"), table).table

        self.assertEqual(result.derived_columns[0].unit, PERCENTAGE_POINT)
        self.assertEqual(result.derived_columns[0].measure_type, MeasureType.FLOW)

    def test_a_difference_of_stocks_keeps_the_unit_and_becomes_a_flow(self) -> None:
        result = apply_delta(DeltaParams(column="value"), a_made_up_table([1.0, 2.0]))

        column = result.table.derived_columns[0]
        self.assertEqual(column.unit, "milyon TL")
        self.assertEqual(column.measure_type, MeasureType.FLOW)

    def test_it_runs_over_the_reviewed_files(self) -> None:
        table = a_real_table()

        result = apply_delta(DeltaParams(column=CREDIT_COLUMN), table).table

        self.assertEqual(len(result.rows), len(table.rows))
        self.assertIsNone(result.rows[0][f"{CREDIT_COLUMN}_delta"])
        self.assertIsNotNone(result.rows[1][f"{CREDIT_COLUMN}_delta"])


class PctChangeTests(unittest.TestCase):
    def test_the_relative_change_is_a_percentage_of_the_previous_period(self) -> None:
        table = a_made_up_table([100.0, 110.0, 99.0])

        result = apply_pct_change(PctChangeParams(column="value"), table).table

        self.assertEqual(
            [row["value_pct_change"] for row in result.rows], [None, 10.0, -10.0]
        )

    def test_a_zero_base_is_left_empty_and_reported(self) -> None:
        # Undefined, not large. Raising would throw away a table that is correct
        # everywhere else because one month happened to be zero.
        table = a_made_up_table([0.0, 50.0, 60.0])

        outcome = apply_pct_change(PctChangeParams(column="value"), table)

        self.assertIsNone(outcome.table.rows[1]["value_pct_change"])
        self.assertEqual(len(outcome.warnings_tr), 1)
        self.assertIn("sıfır", outcome.warnings_tr[0])

    def test_no_warning_when_no_month_had_a_zero_base(self) -> None:
        outcome = apply_pct_change(
            PctChangeParams(column="value"), a_made_up_table([1.0, 2.0])
        )

        self.assertEqual(outcome.warnings_tr, ())

    def test_the_output_is_a_ratio_in_percent(self) -> None:
        result = apply_pct_change(
            PctChangeParams(column="value"), a_made_up_table([1.0, 2.0])
        )

        column = result.table.derived_columns[0]
        self.assertEqual(column.unit, PERCENT)
        self.assertEqual(column.measure_type, MeasureType.RATIO)

    def test_the_relative_change_of_a_rate_is_refused(self) -> None:
        # 2% to 3% is "+1 yüzde puan" or "+50 yüzde", and readers read the
        # second as the first. `delta` gives the first in a unit that says so.
        table = a_made_up_table([2.0, 3.0], measure_type=MeasureType.RATE, unit="yüzde")

        with self.assertRaises(OperatorError) as caught:
            apply_pct_change(PctChangeParams(column="value"), table)

        self.assertEqual(caught.exception.error_code, MEASURE_TYPE_UNSUPPORTED)

    def test_the_relative_change_of_a_ratio_is_refused(self) -> None:
        table = a_made_up_table([0.4, 0.5], measure_type=MeasureType.RATIO, unit="oran")

        with self.assertRaises(OperatorError) as caught:
            apply_pct_change(PctChangeParams(column="value"), table)

        self.assertEqual(caught.exception.error_code, MEASURE_TYPE_UNSUPPORTED)

    def test_the_reviewed_rate_series_is_refused_too(self) -> None:
        # The rule holds against what the data team actually registered, not
        # only against a measure type this test chose.
        with self.assertRaises(OperatorError) as caught:
            apply_pct_change(PctChangeParams(column=RATE_COLUMN), a_real_table())

        self.assertEqual(caught.exception.error_code, MEASURE_TYPE_UNSUPPORTED)


class RebaseIndexTests(unittest.TestCase):
    def test_the_base_period_is_exactly_one_hundred(self) -> None:
        table = a_made_up_table([200.0, 250.0, 150.0])

        result = apply_rebase_index(
            RebaseIndexParams(column="value", base_period="2021-01"), table
        ).table

        values = [row["value_index_2021_01"] for row in result.rows]
        self.assertEqual(values, [100.0, 125.0, 75.0])

    def test_the_base_goes_into_both_the_name_and_the_unit(self) -> None:
        # An index without its base is a number nobody can compare, and two
        # rebasings of one column differ in nothing else.
        table = a_made_up_table([200.0, 250.0])

        result = apply_rebase_index(
            RebaseIndexParams(column="value", base_period="2021-02"), table
        ).table

        column = result.derived_columns[0]
        self.assertEqual(column.name, "value_index_2021_02")
        self.assertEqual(column.unit, "2021-02=100")
        self.assertEqual(column.measure_type, MeasureType.INDEX)
        self.assertEqual(column.params, {"base_period": "2021-02"})

    def test_two_rebasings_of_one_column_coexist(self) -> None:
        table = a_made_up_table([200.0, 250.0])

        once = apply_rebase_index(
            RebaseIndexParams(column="value", base_period="2021-01"), table
        ).table
        twice = apply_rebase_index(
            RebaseIndexParams(column="value", base_period="2021-02"), once
        ).table

        self.assertEqual(
            twice.column_names,
            ("period", "value", "value_index_2021_01", "value_index_2021_02"),
        )

    def test_a_base_outside_the_table_is_refused_not_defaulted(self) -> None:
        # Q02 records what a silently defaulted reference month costs: it
        # deflates against the wrong prices and the answer looks fine.
        table = a_made_up_table([200.0, 250.0])

        with self.assertRaises(OperatorError) as caught:
            apply_rebase_index(
                RebaseIndexParams(column="value", base_period="2019-07"), table
            )

        self.assertEqual(caught.exception.error_code, BASE_PERIOD_OUT_OF_RANGE)
        self.assertIn("2021-01..2021-02", str(caught.exception))

    def test_an_empty_base_cell_is_our_data_failing_not_a_bad_request(self) -> None:
        table = a_made_up_table([None, 250.0])

        with self.assertRaises(OperatorError) as caught:
            apply_rebase_index(
                RebaseIndexParams(column="value", base_period="2021-01"), table
            )

        self.assertEqual(caught.exception.error_code, "data_precondition_failed")

    def test_a_zero_base_cell_is_refused(self) -> None:
        table = a_made_up_table([0.0, 250.0])

        with self.assertRaises(OperatorError) as caught:
            apply_rebase_index(
                RebaseIndexParams(column="value", base_period="2021-01"), table
            )

        self.assertEqual(caught.exception.error_code, "data_precondition_failed")

    def test_gaps_after_the_base_stay_gaps(self) -> None:
        table = a_made_up_table([200.0, None, 300.0])

        result = apply_rebase_index(
            RebaseIndexParams(column="value", base_period="2021-01"), table
        ).table

        self.assertEqual(
            [row["value_index_2021_01"] for row in result.rows],
            [100.0, None, 150.0],
        )

    def test_rebasing_a_rate_is_refused(self) -> None:
        table = a_made_up_table(
            [20.0, 30.0], measure_type=MeasureType.RATE, unit="yüzde"
        )

        with self.assertRaises(OperatorError) as caught:
            apply_rebase_index(
                RebaseIndexParams(column="value", base_period="2021-01"), table
            )

        self.assertEqual(caught.exception.error_code, MEASURE_TYPE_UNSUPPORTED)


class RefusalsEveryOperatorSharesTests(unittest.TestCase):
    def test_an_unknown_column_names_the_ones_that_are_there(self) -> None:
        # The refusal a planner is most likely to hit and most able to repair:
        # it guessed a name instead of using the one `column_name()` produced.
        with self.assertRaises(OperatorError) as caught:
            apply_delta(DeltaParams(column="housing_loans"), a_real_table())

        self.assertEqual(caught.exception.error_code, COLUMN_NOT_FOUND)
        self.assertIn(CREDIT_COLUMN, str(caught.exception))

    def test_applying_the_same_operator_twice_refuses_rather_than_shadows(self) -> None:
        # Silently replacing the first result would make the published table
        # depend on which step ran last, with nothing in the lineage to show it.
        table = a_made_up_table([1.0, 2.0])
        once = apply_delta(DeltaParams(column="value"), table).table

        with self.assertRaises(OperatorError) as caught:
            apply_delta(DeltaParams(column="value"), once)

        self.assertEqual(caught.exception.error_code, COLUMN_ALREADY_EXISTS)

    def test_an_operator_may_consume_what_another_one_produced(self) -> None:
        table = a_made_up_table([100.0, 110.0, 105.0])

        once = apply_delta(DeltaParams(column="value"), table).table
        twice = apply_delta(DeltaParams(column="value_delta"), once).table

        self.assertEqual(twice.column_names[-1], "value_delta_delta")
        self.assertEqual(twice.derived_columns[-1].inputs, ("value_delta",))


class WhatEveryOperatorMustPreserveTests(unittest.TestCase):
    def test_the_input_column_survives(self) -> None:
        table = a_real_table()

        result = apply_delta(DeltaParams(column=CREDIT_COLUMN), table).table

        self.assertEqual(result.source_columns, table.source_columns)
        for produced, original in zip(result.rows, table.rows, strict=True):
            self.assertEqual(produced[CREDIT_COLUMN], original[CREDIT_COLUMN])

    def test_the_snapshots_the_numbers_came_from_are_carried_forward(self) -> None:
        # A pipeline reads no bytes from disk, so a table three operators deep
        # must still name the exact files behind it.
        table = a_real_table()

        once = apply_delta(DeltaParams(column=CREDIT_COLUMN), table).table
        twice = apply_pct_change(PctChangeParams(column=CREDIT_COLUMN), once).table

        self.assertEqual(twice.snapshot_ids, table.snapshot_ids)
        self.assertEqual(twice.series_ids, table.series_ids)
        self.assertTrue(twice.snapshot_ids)

    def test_every_step_is_recorded_in_order(self) -> None:
        table = a_made_up_table([100.0, 110.0])

        once = apply_delta(DeltaParams(column="value"), table).table
        twice = apply_pct_change(PctChangeParams(column="value"), once).table

        self.assertEqual(
            [step.producer.script_id for step in twice.lineage],
            ["delta", "pct_change"],
        )
        self.assertEqual(
            [step.produced_column for step in twice.lineage],
            ["value_delta", "value_pct_change"],
        )
        self.assertEqual(len(twice.lineage), len(twice.derived_columns))

    def test_a_step_records_the_arguments_it_was_given(self) -> None:
        table = a_made_up_table([200.0, 250.0])

        result = apply_rebase_index(
            RebaseIndexParams(column="value", base_period="2021-01"), table
        ).table

        self.assertEqual(
            result.lineage[0].arguments,
            {"column": "value", "base_period": "2021-01"},
        )

    def test_the_row_count_and_period_keys_never_change(self) -> None:
        table = a_real_table()

        result = apply_delta(DeltaParams(column=CREDIT_COLUMN), table).table

        self.assertEqual(len(result.rows), len(table.rows))
        self.assertEqual(
            [row["period"] for row in result.rows],
            [row["period"] for row in table.rows],
        )


class RegistrationTests(unittest.TestCase):
    def test_operators_stay_out_of_the_selector_list(self) -> None:
        # The selector must choose exactly one recipe for a question. An
        # operator appearing there is an option it would take and the run has
        # no way to execute.
        registry = build_registry()

        self.assertEqual(
            [spec.script_ref.script_id for spec in registry.descriptors()],
            ["analyze_housing_credit_rate", "deflate_housing_credit"],
        )
        self.assertEqual(
            [
                spec.script_ref.script_id
                for spec in registry.descriptors(kind="operator")
            ],
            ["delta", "pct_change", "rebase_index"],
        )

    def test_an_operator_cannot_be_looked_up_as_a_recipe(self) -> None:
        registry = build_registry()

        with self.assertRaises(RegistryError):
            registry.lookup(ScriptRef(script_id="delta", version="1.0.0"))

    def test_a_recipe_cannot_be_looked_up_as_an_operator(self) -> None:
        registry = build_registry()

        with self.assertRaises(RegistryError):
            registry.lookup_operator(
                ScriptRef(script_id="deflate_housing_credit", version="1.0.0")
            )

    def test_no_operator_asks_for_an_active_artifact(self) -> None:
        # An operator is handed its table by the step before it; one that
        # reached for the session's active artifact would read a table nobody
        # in this plan produced.
        for spec in build_registry().descriptors(kind="operator"):
            self.assertFalse(spec.requires_active_artifact, spec.script_ref.script_id)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
