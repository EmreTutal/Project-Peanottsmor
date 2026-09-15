"""The contract a derived column gets, and the one door into it.

Section 5d traded a query language for named, versioned operators, on the
grounds that every derived value stays recomputable. That trade only holds if
the record of *how* a value was derived survives into the published artifact, so
these tests are about what `DerivedColumn` and `DerivedTable` are obliged to
carry rather than about arithmetic -- no operator exists yet.

Two obligations get most of the attention:

* `lift_series_table` carries `snapshot_ids` and `series_ids` across. A pipeline
  adds no bytes from disk, so a table three operators deep must still name the
  exact files its numbers came from; losing them there would publish a number
  with no traceable source and nothing downstream would notice.
* A derived column cannot impersonate a stored one. `TableColumn` and
  `DerivedColumn` share no field set, which is the point of not having relaxed
  `TableColumn` into optionality.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from pydantic import ValidationError

from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import (
    DerivedColumn,
    DerivedTable,
    Frequency,
    MeasureType,
    OperatorStep,
    ScriptRef,
    TableColumn,
    lift_series_table,
)
from peanottsmor.lakehouse import build_series_table, column_name

ROOT = Path(__file__).resolve().parents[1]
CREDIT = "bddk.housing_loans.total"
RATE = "evds.housing_loan_rate"

DELTA_REF = ScriptRef(script_id="delta", version="1.0.0")


def a_series_table(start: str = "2021-02", end: str = "2021-06"):
    return build_series_table(
        (CREDIT, RATE),
        catalog=load_catalog(ROOT),
        repo_root=ROOT,
        start_period=start,
        end_period=end,
    )


def a_derived_column(name: str = "credit_delta") -> DerivedColumn:
    return DerivedColumn(
        name=name,
        producer=DELTA_REF,
        inputs=(column_name(CREDIT),),
        unit="milyon TL",
        measure_type=MeasureType.FLOW,
        frequency=Frequency.MONTHLY,
    )


class LiftingATableTests(unittest.TestCase):
    def test_lifting_carries_the_snapshots_the_numbers_came_from(self) -> None:
        table = a_series_table()
        lifted = lift_series_table(table)

        self.assertEqual(lifted.snapshot_ids, table.snapshot_ids)
        self.assertEqual(lifted.series_ids, table.series_ids)
        self.assertTrue(lifted.snapshot_ids, "a lifted table must name its bytes")

    def test_lifting_keeps_every_stored_column_and_row_untouched(self) -> None:
        table = a_series_table()
        lifted = lift_series_table(table)

        self.assertEqual(lifted.source_columns, table.columns)
        self.assertEqual(lifted.rows, table.rows)
        self.assertEqual(lifted.periods, table.periods)
        self.assertEqual(lifted.period_column, table.period_column)

    def test_a_freshly_lifted_table_claims_no_derivation(self) -> None:
        lifted = lift_series_table(a_series_table())

        self.assertEqual(lifted.derived_columns, ())
        self.assertEqual(lifted.lineage, ())


class ColumnOrderTests(unittest.TestCase):
    def test_write_order_is_period_then_stored_then_derived(self) -> None:
        lifted = lift_series_table(a_series_table())
        with_derived = lifted.model_copy(
            update={"derived_columns": (a_derived_column(),)}
        )

        self.assertEqual(
            with_derived.column_names,
            (
                "period",
                column_name(CREDIT),
                column_name(RATE),
                "credit_delta",
            ),
        )

    def test_derived_columns_append_in_the_order_they_were_produced(self) -> None:
        lifted = lift_series_table(a_series_table())
        with_two = lifted.model_copy(
            update={
                "derived_columns": (
                    a_derived_column("first"),
                    a_derived_column("second"),
                )
            }
        )

        self.assertEqual(with_two.column_names[-2:], ("first", "second"))

    def test_a_column_is_findable_whether_it_was_stored_or_derived(self) -> None:
        lifted = lift_series_table(a_series_table())
        with_derived = lifted.model_copy(
            update={"derived_columns": (a_derived_column(),)}
        )

        stored = with_derived.column(column_name(CREDIT))
        derived = with_derived.column("credit_delta")

        self.assertIsInstance(stored, TableColumn)
        self.assertIsInstance(derived, DerivedColumn)
        self.assertIsNone(with_derived.column("no_such_column"))


class WhatADerivedColumnMustCarryTests(unittest.TestCase):
    def test_a_derived_column_names_the_exact_operator_version(self) -> None:
        column = a_derived_column()

        self.assertEqual(column.producer.script_id, "delta")
        self.assertEqual(column.producer.version, "1.0.0")

    def test_a_derived_column_with_no_input_is_refused(self) -> None:
        # A column derived from nothing cannot be recomputed, which is the one
        # thing 5d bought by refusing a query language.
        with self.assertRaises(ValidationError):
            DerivedColumn(
                name="from_thin_air",
                producer=DELTA_REF,
                inputs=(),
                unit="milyon TL",
                measure_type=MeasureType.FLOW,
                frequency=Frequency.MONTHLY,
            )

    def test_params_refuse_nested_structure(self) -> None:
        # A nested object here is a small expression language growing back in
        # the place section 5d closed.
        with self.assertRaises(ValidationError):
            DerivedColumn(
                name="nested",
                producer=DELTA_REF,
                inputs=("a",),
                params={"window": {"start": "2021-01"}},
                unit="milyon TL",
                measure_type=MeasureType.FLOW,
                frequency=Frequency.MONTHLY,
            )

    def test_a_derived_column_cannot_claim_a_dataset_it_never_read(self) -> None:
        # The reason `TableColumn` was not relaxed into optionality: the two
        # types stay structurally distinguishable.
        with self.assertRaises(ValidationError):
            DerivedColumn(
                name="pretending",
                producer=DELTA_REF,
                inputs=("a",),
                unit="milyon TL",
                measure_type=MeasureType.FLOW,
                frequency=Frequency.MONTHLY,
                dataset_id="bddk_monthly",
            )


class LineageStepTests(unittest.TestCase):
    def test_a_step_may_produce_no_column(self) -> None:
        # A row filter changes rows and adds nothing; a lineage that only listed
        # columns would lose that step without a trace.
        step = OperatorStep(
            producer=ScriptRef(script_id="filter_months", version="1.0.0"),
            arguments={"predicate_id": "rate_decreased"},
        )

        self.assertEqual(step.produced_column, "")


class ImmutabilityTests(unittest.TestCase):
    def test_a_derived_table_cannot_be_mutated_in_place(self) -> None:
        lifted = lift_series_table(a_series_table())

        with self.assertRaises(ValidationError):
            lifted.periods = ()

    def test_a_derived_table_refuses_an_unknown_field(self) -> None:
        lifted = lift_series_table(a_series_table())

        with self.assertRaises(ValidationError):
            DerivedTable(
                **lifted.model_dump(),
                smuggled="value",
            )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
