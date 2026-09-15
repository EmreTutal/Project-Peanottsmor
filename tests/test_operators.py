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
    PREDICATES,
    DeflateParams,
    DeltaParams,
    FilterMonthsParams,
    OperatorError,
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


def a_two_column_table(
    left: list[float | None],
    right: list[float | None],
    *,
    left_measure: MeasureType = MeasureType.STOCK,
    right_measure: MeasureType = MeasureType.STOCK,
    left_unit: str = "milyon TL",
    right_unit: str = "milyon TL",
) -> DerivedTable:
    """Two stored columns over the same periods, for `ratio` and `deflate`."""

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
            described("part", left_measure, left_unit),
            described("whole", right_measure, right_unit),
        ),
        rows=tuple(
            {"period": period, "part": one, "whole": other}
            for period, one, other in zip(periods, left, right, strict=True)
        ),
        snapshot_ids=("test_dataset@000000000000",),
        series_ids=("test.part", "test.whole"),
    )


class RatioTests(unittest.TestCase):
    def test_the_share_is_published_as_a_percentage(self) -> None:
        # Not a 0-to-1 share: everything else here is in percent, and a 0.42
        # beside a 42.0 is read wrong more often than it is read carefully.
        table = a_two_column_table([25.0, 30.0], [100.0, 120.0])

        result = apply_ratio(
            RatioParams(numerator="part", denominator="whole"), table
        ).table

        self.assertEqual(
            [row["part_share_of_whole"] for row in result.rows], [25.0, 25.0]
        )
        self.assertEqual(result.derived_columns[0].unit, PERCENT)
        self.assertEqual(result.derived_columns[0].measure_type, MeasureType.RATIO)

    def test_both_inputs_are_recorded_in_order(self) -> None:
        table = a_two_column_table([25.0], [100.0])

        result = apply_ratio(
            RatioParams(numerator="part", denominator="whole"), table
        ).table

        self.assertEqual(result.derived_columns[0].inputs, ("part", "whole"))

    def test_a_zero_denominator_is_left_empty_and_reported(self) -> None:
        table = a_two_column_table([25.0, 30.0], [0.0, 120.0])

        outcome = apply_ratio(RatioParams(numerator="part", denominator="whole"), table)

        self.assertIsNone(outcome.table.rows[0]["part_share_of_whole"])
        self.assertEqual(len(outcome.warnings_tr), 1)

    def test_different_units_are_refused(self) -> None:
        # A division always produces a number, and "yüzde" is always a
        # plausible-looking label for it. TRY million over a branch count is
        # not a share of anything.
        table = a_two_column_table([25.0], [100.0], right_unit="adet")

        with self.assertRaises(OperatorError) as caught:
            apply_ratio(RatioParams(numerator="part", denominator="whole"), table)

        self.assertEqual(caught.exception.error_code, "unit_mismatch")

    def test_a_stock_over_a_flow_is_refused(self) -> None:
        # A legitimate economic ratio that needs an annualisation decision
        # nobody made; picking one silently would publish a number whose
        # meaning rests on an unrecorded assumption.
        table = a_two_column_table([25.0], [100.0], right_measure=MeasureType.FLOW)

        with self.assertRaises(OperatorError) as caught:
            apply_ratio(RatioParams(numerator="part", denominator="whole"), table)

        self.assertEqual(caught.exception.error_code, MEASURE_TYPE_UNSUPPORTED)

    def test_a_share_can_be_differenced_afterwards(self) -> None:
        # The pipeline section 5d used as its example.
        table = a_two_column_table([25.0, 36.0], [100.0, 120.0])

        share = apply_ratio(
            RatioParams(numerator="part", denominator="whole"), table
        ).table
        changed = apply_delta(DeltaParams(column="part_share_of_whole"), share).table

        self.assertEqual(
            [row["part_share_of_whole_delta"] for row in changed.rows], [None, 5.0]
        )
        # And the difference of two percentages is percentage points.
        self.assertEqual(changed.derived_columns[-1].unit, PERCENTAGE_POINT)


class DeltaOfAProportionTests(unittest.TestCase):
    def test_the_difference_of_two_relative_changes_is_percentage_points(self) -> None:
        # `pct_change` publishes a RATIO in percent. Before the measure table
        # treated RATIO as a proportion, this column came out labelled "yüzde"
        # -- the difference between two percentages wearing the unit of one.
        table = a_made_up_table([100.0, 110.0, 121.0])

        relative = apply_pct_change(PctChangeParams(column="value"), table).table
        changed = apply_delta(DeltaParams(column="value_pct_change"), relative).table

        self.assertEqual(changed.derived_columns[-1].unit, PERCENTAGE_POINT)
        self.assertEqual(changed.derived_columns[-1].measure_type, MeasureType.FLOW)


class DeflateTests(unittest.TestCase):
    def _table(self, nominal: list[float | None], prices: list[float | None]):
        return a_two_column_table(
            nominal, prices, right_measure=MeasureType.INDEX, right_unit="2025=100"
        )

    def test_the_base_period_value_is_unchanged(self) -> None:
        table = self._table([100.0, 200.0], [50.0, 100.0])

        result = apply_deflate(
            DeflateParams(column="part", price_column="whole", base_period="2021-01"),
            table,
        ).table

        # 100 * 50/50 = 100 at the base; 200 * 50/100 = 100 in 2021-01 prices.
        self.assertEqual(
            [row["part_real_2021_01"] for row in result.rows], [100.0, 100.0]
        )

    def test_the_unit_says_which_prices_the_number_is_in(self) -> None:
        # Two columns in one table in different years' money, with only the
        # header to tell them apart.
        table = self._table([100.0], [50.0])

        result = apply_deflate(
            DeflateParams(column="part", price_column="whole", base_period="2021-01"),
            table,
        ).table

        column = result.derived_columns[0]
        self.assertEqual(column.unit, "milyon TL (2021-01 fiyatlarıyla)")
        self.assertEqual(column.measure_type, MeasureType.STOCK)

    def test_a_price_column_that_is_not_an_index_is_refused(self) -> None:
        table = a_two_column_table(
            [100.0], [50.0], right_measure=MeasureType.RATE, right_unit="yüzde"
        )

        with self.assertRaises(OperatorError) as caught:
            apply_deflate(
                DeflateParams(
                    column="part", price_column="whole", base_period="2021-01"
                ),
                table,
            )

        self.assertEqual(caught.exception.error_code, MEASURE_TYPE_UNSUPPORTED)

    def test_a_month_with_no_price_is_empty_rather_than_nominal(self) -> None:
        # Carrying the nominal value through would put a nominal number in a
        # column labelled real -- the one mistake this operator exists to avoid.
        table = self._table([100.0, 200.0], [50.0, None])

        result = apply_deflate(
            DeflateParams(column="part", price_column="whole", base_period="2021-01"),
            table,
        ).table

        self.assertIsNone(result.rows[1]["part_real_2021_01"])

    def test_a_base_period_outside_the_table_is_refused(self) -> None:
        # Unlike Q02, which may default and warn: a plan that did not decide
        # which prices to use has not decided what the number means.
        table = self._table([100.0], [50.0])

        with self.assertRaises(OperatorError) as caught:
            apply_deflate(
                DeflateParams(
                    column="part", price_column="whole", base_period="2030-01"
                ),
                table,
            )

        self.assertEqual(caught.exception.error_code, BASE_PERIOD_OUT_OF_RANGE)

    def test_it_reads_nothing_from_disk(self) -> None:
        # The invariant the whole package rests on: `snapshot_ids` is complete
        # when the lakehouse hands the table over. Q02 reads CPI itself; this
        # takes the price column as an argument precisely so it cannot.
        source = (
            ROOT / "src" / "peanottsmor" / "analytics" / "operators" / "deflate.py"
        ).read_text(encoding="utf-8")
        imports = [
            line
            for line in source.splitlines()
            if line.startswith(("import ", "from "))
        ]

        for line in imports:
            self.assertNotIn("validation", line, line)
            self.assertNotIn("lakehouse", line, line)
            self.assertNotIn("pathlib", line, line)


class FilterMonthsTests(unittest.TestCase):
    def test_only_the_periods_meeting_the_condition_survive(self) -> None:
        table = a_made_up_table([10.0, 40.0, 25.0, 5.0])

        result = apply_filter_months(
            FilterMonthsParams(column="value", predicate_id="above", threshold=20.0),
            table,
        ).table

        self.assertEqual([row["period"] for row in result.rows], ["2021-02", "2021-03"])

    def test_the_period_list_shrinks_with_the_rows(self) -> None:
        # A `periods` that still listed dropped months would make
        # `rebase_index` report a base period as covered after the filter
        # removed it.
        table = a_made_up_table([10.0, 40.0, 25.0])

        result = apply_filter_months(
            FilterMonthsParams(column="value", predicate_id="above", threshold=20.0),
            table,
        ).table

        self.assertEqual(result.periods, ("2021-02", "2021-03"))

    def test_it_records_a_step_that_produced_no_column(self) -> None:
        # The reason `OperatorStep` exists apart from `DerivedColumn`.
        table = a_made_up_table([10.0, 40.0])

        result = apply_filter_months(
            FilterMonthsParams(column="value", predicate_id="above", threshold=20.0),
            table,
        ).table

        self.assertEqual(result.lineage[-1].produced_column, "")
        self.assertEqual(result.lineage[-1].producer.script_id, "filter_months")
        self.assertEqual(result.derived_columns, ())

    def test_decreased_reads_a_delta_column(self) -> None:
        # How Q01's "faiz kaç ayda düştü" is expressed by composition.
        table = a_made_up_table([100.0, 90.0, 95.0, 80.0])

        changed = apply_delta(DeltaParams(column="value"), table).table
        fell = apply_filter_months(
            FilterMonthsParams(column="value_delta", predicate_id="decreased"),
            changed,
        ).table

        self.assertEqual([row["period"] for row in fell.rows], ["2021-02", "2021-04"])

    def test_a_period_with_no_value_is_dropped_and_counted(self) -> None:
        # It cannot satisfy the condition, and keeping it would put a row in a
        # "months where X" table that does not meet X.
        table = a_made_up_table([10.0, None, 40.0])

        outcome = apply_filter_months(
            FilterMonthsParams(column="value", predicate_id="above", threshold=5.0),
            table,
        )

        self.assertEqual(
            [row["period"] for row in outcome.table.rows], ["2021-01", "2021-03"]
        )
        self.assertEqual(len(outcome.warnings_tr), 1)

    def test_an_unknown_predicate_names_the_ones_that_exist(self) -> None:
        with self.assertRaises(OperatorError) as caught:
            apply_filter_months(
                FilterMonthsParams(column="value", predicate_id="between"),
                a_made_up_table([1.0]),
            )

        self.assertEqual(caught.exception.error_code, "predicate_unknown")
        self.assertIn("at_least", str(caught.exception))

    def test_a_predicate_needing_a_threshold_refuses_without_one(self) -> None:
        with self.assertRaises(OperatorError) as caught:
            apply_filter_months(
                FilterMonthsParams(column="value", predicate_id="above"),
                a_made_up_table([1.0]),
            )

        self.assertEqual(caught.exception.error_code, "arguments_invalid")

    def test_a_threshold_given_to_a_predicate_that_ignores_it_is_refused(self) -> None:
        # An ignored argument is how a planner comes to believe a threshold was
        # applied when it never was.
        with self.assertRaises(OperatorError) as caught:
            apply_filter_months(
                FilterMonthsParams(
                    column="value", predicate_id="decreased", threshold=3.0
                ),
                a_made_up_table([1.0]),
            )

        self.assertEqual(caught.exception.error_code, "arguments_invalid")

    def test_matching_nothing_is_a_named_refusal_carrying_the_count(self) -> None:
        # A zero-row table breaks every operator after this one and the store
        # cannot hold it, so "nowhere" is reported rather than returned.
        table = a_made_up_table([1.0, 2.0, 3.0])

        with self.assertRaises(OperatorError) as caught:
            apply_filter_months(
                FilterMonthsParams(
                    column="value", predicate_id="above", threshold=100.0
                ),
                table,
            )

        self.assertEqual(caught.exception.error_code, "filter_matched_no_period")
        self.assertIn("3 dönem", str(caught.exception))

    def test_every_predicate_is_reachable(self) -> None:
        table = a_made_up_table([-5.0, 0.0, 5.0])
        cases = {
            "above": 0.0,
            "below": 0.0,
            "at_least": 0.0,
            "at_most": 0.0,
            "increased": None,
            "decreased": None,
        }

        self.assertEqual(set(cases), set(PREDICATES))
        for predicate_id, threshold in cases.items():
            with self.subTest(predicate_id):
                outcome = apply_filter_months(
                    FilterMonthsParams(
                        column="value", predicate_id=predicate_id, threshold=threshold
                    ),
                    table,
                )
                self.assertTrue(outcome.table.rows)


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

        # The claim is about what is absent, not about how many recipes there
        # happen to be: a new recipe should not touch this test, and an
        # operator leaking into the menu must.
        selectable = {spec.script_ref.script_id for spec in registry.descriptors()}
        operators = {
            spec.script_ref.script_id
            for spec in registry.descriptors(kind="operator")
        }

        self.assertEqual(selectable & operators, set())
        self.assertEqual(
            [
                spec.script_ref.script_id
                for spec in registry.descriptors(kind="operator")
            ],
            [
                "deflate",
                "delta",
                "filter_months",
                "pct_change",
                "ratio",
                "rebase_index",
            ],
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
