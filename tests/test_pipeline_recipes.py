"""The two recipes whose bodies are operator compositions.

Section 5d traded a query language for named, versioned operators on the promise
that every derived value stays recomputable. Until these landed the promise had
no payer: six operators existed, and no plan ran one, so every `operator.*`
check reported NOT_APPLICABLE and the registry read as coverage the plans did
not have.

So the tests that matter here are not that the arithmetic is right -- the
operator tests hold that, twice, from two files. They are:

* the bound verifiers **run** on a real payload rather than standing down, and
* each of them **fails** when the published table is corrupted.

A verifier that passes on correct output proves nothing; a function returning
PASSED unconditionally does that too.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from peanottsmor.analytics.recipes.housing_credit_share import (
    HOUSING_COLUMN as SHARE_HOUSING_COLUMN,
    SCRIPT_REF as SHARE_REF,
    SHARE_COLUMN,
    SHARE_DELTA_COLUMN,
    HousingCreditShareParams,
    analyze_housing_credit_share,
)
from peanottsmor.analytics.recipes.real_housing_credit_index import (
    HOUSING_COLUMN,
    SCRIPT_REF as INDEX_REF,
    RealHousingCreditIndexParams,
    analyze_real_housing_credit_index,
)
from peanottsmor.contracts import AssertionStatus, RecipePayload
from peanottsmor.orchestration.engine import PLAN_TEMPLATES, compile_plan
from peanottsmor.scripts.registry import build_registry
from peanottsmor.scripts.spec import ExecutionContext, ScriptExecutionError
from peanottsmor.verification.base import VerificationInput
from peanottsmor.verification.registry import PENDING_VERIFIERS, VERIFIERS

ROOT = Path(__file__).resolve().parents[1]
CONTEXT = ExecutionContext(repo_root=ROOT)

BASE = "2025-01"
REAL_COLUMN = f"{HOUSING_COLUMN}_real_2025_01"
INDEX_COLUMN = f"{REAL_COLUMN}_index_2025_01"
PCT_COLUMN = f"{REAL_COLUMN}_pct_change"


def share_payload(start: str = "2025-01", end: str = "2025-06") -> RecipePayload:
    return analyze_housing_credit_share(
        HousingCreditShareParams(start_month=start, end_month=end), CONTEXT
    )


def index_payload() -> RecipePayload:
    return analyze_real_housing_credit_index(
        RealHousingCreditIndexParams(
            start_month="2025-01", end_month="2025-12", base_month=BASE
        ),
        CONTEXT,
    )


def an_input(payload: RecipePayload, rows=None) -> VerificationInput:
    published = rows if rows is not None else payload.table_rows
    table = payload.derived_table
    if rows is not None:
        table = table.model_copy(update={"rows": tuple(dict(row) for row in rows)})
    return VerificationInput(
        run_id="run_1",
        script_ref=payload.result.script_ref,
        table_rows=tuple(dict(row) for row in published),
        summary=dict(payload.result.summary),
        evidence=dict(payload.evidence),
        sources=tuple(payload.result.sources),
        derived_table=table,
    )


def corrupt(payload: RecipePayload, index: int, column: str, value):
    rows = [dict(row) for row in payload.table_rows]
    rows[index][column] = value
    return rows


class TheShareePipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.payload = share_payload()

    def test_it_runs_the_two_operators_section_5d_named(self) -> None:
        self.assertEqual(
            [
                (step.producer.script_id, step.produced_column)
                for step in self.payload.derived_table.lineage
            ],
            [("ratio", SHARE_COLUMN), ("delta", SHARE_DELTA_COLUMN)],
        )

    def test_the_published_rows_are_the_composed_tables_own(self) -> None:
        # The condition that makes every operator check able to see what was
        # published. Q02 cannot meet it, which is why it is not extended this way.
        self.assertEqual(
            [dict(row) for row in self.payload.derived_table.rows],
            self.payload.table_rows,
        )

    def test_numerator_and_denominator_share_one_snapshot(self) -> None:
        # Until 2026-09-19 this recipe used bddk.housing_loans.total (day1's
        # weekly-aggregated series) as the numerator against the monthly
        # bulletin's total_credit.month_end -- two different files, disclosed
        # as a risk rather than avoided. Both sides are now the Monthly
        # Bulletin's own month-end stock, so they come from the same file and
        # the same snapshot; there is no cross-file dating risk left to name.
        self.assertEqual(len(self.payload.derived_table.snapshot_ids), 1)
        self.assertEqual(
            self.payload.evidence["snapshot_ids"],
            list(self.payload.derived_table.snapshot_ids),
        )

    def test_the_answer_is_written_from_the_numbers_that_came_back(self) -> None:
        # The reason the composition lives in a recipe: a template-driven
        # pipeline would have to write its answer before computing it.
        self.assertIn("yüzde puan", self.payload.answer_tr)
        self.assertIn("%", self.payload.answer_tr)

    def test_no_mixed_source_caveat_is_needed_now(self) -> None:
        # A mixed-source warning was previously mandatory here because the two
        # series genuinely came from different files. Now that both are the
        # same month-end bulletin, asserting the warning's absence pins that
        # the fix actually removed the risk rather than just quieting it.
        self.assertFalse(
            any("bülten" in warning for warning in self.payload.result.warnings_tr)
        )

    def test_the_share_delta_is_in_percentage_points(self) -> None:
        delta = self.payload.derived_table.derived_columns[-1]

        self.assertEqual(delta.unit, "yüzde puan")


class TheIndexPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.payload = index_payload()

    def test_it_runs_three_operators_in_order(self) -> None:
        self.assertEqual(
            [step.producer.script_id for step in self.payload.derived_table.lineage],
            ["deflate", "rebase_index", "pct_change"],
        )

    def test_the_base_month_indexes_to_one_hundred(self) -> None:
        base_row = next(
            row for row in self.payload.table_rows if row["period"] == BASE
        )

        self.assertEqual(base_row[INDEX_COLUMN], 100.0)

    def test_the_relative_change_reads_the_real_column_not_the_index(self) -> None:
        # Both give the same percentage; the real column is the one whose unit
        # says what the number is about.
        pct = next(
            column
            for column in self.payload.derived_table.derived_columns
            if column.producer.script_id == "pct_change"
        )

        self.assertEqual(pct.inputs, (REAL_COLUMN,))

    def test_a_base_month_outside_the_window_is_refused_before_any_operator(
        self,
    ) -> None:
        with self.assertRaises(ScriptExecutionError) as caught:
            analyze_real_housing_credit_index(
                RealHousingCreditIndexParams(
                    start_month="2025-01", end_month="2025-06", base_month="2024-01"
                ),
                CONTEXT,
            )

        self.assertEqual(caught.exception.error_code, "base_period_out_of_range")


class TheBoundVerifiersActuallyRunTests(unittest.TestCase):
    """Each check bound to a pipeline template, on that pipeline's real output."""

    def test_every_share_verifier_passes_on_a_real_run(self) -> None:
        data = an_input(share_payload())
        for verifier_id in PLAN_TEMPLATES["housing_credit_share"].verifier_ids:
            if not verifier_id.startswith("operator."):
                continue
            with self.subTest(verifier_id):
                check = VERIFIERS[verifier_id](data)
                self.assertIs(check.status, AssertionStatus.PASSED, check.observed)

    def test_every_index_verifier_passes_on_a_real_run(self) -> None:
        data = an_input(index_payload())
        for verifier_id in PLAN_TEMPLATES["real_housing_credit_index"].verifier_ids:
            if not verifier_id.startswith("operator."):
                continue
            with self.subTest(verifier_id):
                check = VERIFIERS[verifier_id](data)
                self.assertIs(check.status, AssertionStatus.PASSED, check.observed)

    def test_every_share_and_index_common_verifier_passes_on_a_real_run(self) -> None:
        # The two tests above skip every non-"operator." verifier on purpose
        # (docstring: "each check bound to a pipeline template"), which meant
        # common.evidence_binding was never actually run against either
        # recipe's real evidence dict -- and it fails on both, live, because
        # neither includes dataset_sha256 (every other recipe in the codebase
        # does; grep `"dataset_sha256":` across analytics/recipes/*.py). This
        # closes that gap explicitly rather than widening the loop above,
        # since "no test skips this class of verifier" is the property worth
        # naming, not just "this one now happens to pass".
        for name, payload in (
            ("housing_credit_share", share_payload()),
            ("real_housing_credit_index", index_payload()),
        ):
            data = an_input(payload)
            for verifier_id in PLAN_TEMPLATES[name].verifier_ids:
                if not verifier_id.startswith("common."):
                    continue
                with self.subTest(recipe=name, verifier_id=verifier_id):
                    check = VERIFIERS[verifier_id](data)
                    self.assertIs(check.status, AssertionStatus.PASSED, check.observed)

    def test_none_of_them_stands_down_as_not_applicable(self) -> None:
        # The failure this whole slice exists to end: a registry full of checks
        # that report NOT_APPLICABLE on every run.
        for name, payload in (
            ("housing_credit_share", share_payload()),
            ("real_housing_credit_index", index_payload()),
        ):
            data = an_input(payload)
            for verifier_id in PLAN_TEMPLATES[name].verifier_ids:
                if not verifier_id.startswith("operator."):
                    continue
                with self.subTest(f"{name}:{verifier_id}"):
                    self.assertIsNot(
                        VERIFIERS[verifier_id](data).status,
                        AssertionStatus.NOT_APPLICABLE,
                    )


class TheBoundVerifiersCanFailTests(unittest.TestCase):
    """One corruption per bound check. A check that cannot fail proves nothing."""

    def test_a_wrong_share_fails_the_ratio_check(self) -> None:
        payload = share_payload()
        rows = corrupt(payload, 2, SHARE_COLUMN, 99.0)

        check = VERIFIERS["operator.ratio_recomputed"](an_input(payload, rows))

        self.assertIs(check.status, AssertionStatus.FAILED)

    def test_a_wrong_share_delta_fails_the_delta_check(self) -> None:
        payload = share_payload()
        rows = corrupt(payload, 2, SHARE_DELTA_COLUMN, 5.0)

        check = VERIFIERS["operator.delta_recomputed"](an_input(payload, rows))

        self.assertIs(check.status, AssertionStatus.FAILED)

    def test_a_wrong_real_value_fails_the_deflate_check(self) -> None:
        payload = index_payload()
        rows = corrupt(payload, 3, REAL_COLUMN, 1.0)

        check = VERIFIERS["operator.deflate_recomputed"](an_input(payload, rows))

        self.assertIs(check.status, AssertionStatus.FAILED)

    def test_a_wrong_index_value_fails_the_rebase_check(self) -> None:
        payload = index_payload()
        rows = corrupt(payload, 3, INDEX_COLUMN, 1.0)

        check = VERIFIERS["operator.rebase_index_recomputed"](an_input(payload, rows))

        self.assertIs(check.status, AssertionStatus.FAILED)

    def test_a_wrong_relative_change_fails_the_pct_change_check(self) -> None:
        payload = index_payload()
        rows = corrupt(payload, 3, PCT_COLUMN, 1.0)

        check = VERIFIERS["operator.pct_change_recomputed"](an_input(payload, rows))

        self.assertIs(check.status, AssertionStatus.FAILED)

    def test_a_dropped_source_column_fails_the_lineage_check(self) -> None:
        payload = share_payload()
        rows = [
            {key: value for key, value in row.items() if key != SHARE_HOUSING_COLUMN}
            for row in payload.table_rows
        ]

        check = VERIFIERS["operator.lineage_intact"](an_input(payload, rows))

        self.assertIs(check.status, AssertionStatus.FAILED)


class RegistrationAndReachabilityTests(unittest.TestCase):
    def test_both_pipelines_are_selectable_recipes(self) -> None:
        ids = [
            spec.script_ref.script_id for spec in build_registry().descriptors()
        ]

        self.assertIn("housing_credit_share", ids)
        self.assertIn("real_housing_credit_index", ids)

    def test_neither_pipeline_needs_an_active_table(self) -> None:
        # Both start from the lakehouse, so they answer a first question rather
        # than only continuing one.
        for name in ("housing_credit_share", "real_housing_credit_index"):
            with self.subTest(name):
                self.assertFalse(PLAN_TEMPLATES[name].requires_active_artifact)
                plan = compile_plan(
                    run_id="run_1",
                    script_ref=PLAN_TEMPLATES[name].script_ref,
                    arguments={},
                    has_active_artifact=False,
                )
                self.assertEqual(len(plan.steps), 1)

    def test_lineage_intact_is_checked_before_the_value_checks(self) -> None:
        # The value checks each assume the table kept its source columns and
        # recorded its steps; this is what establishes that.
        for name in ("housing_credit_share", "real_housing_credit_index"):
            with self.subTest(name):
                ids = PLAN_TEMPLATES[name].verifier_ids
                self.assertEqual(ids[0], "operator.lineage_intact")

    def test_only_the_filter_check_is_still_unreachable(self) -> None:
        # And it is pending for a reason about its own rule rather than about a
        # missing pipeline: it needs pre-filter rows nothing hands across.
        operator_pending = {
            key for key in PENDING_VERIFIERS if key.startswith("operator.")
        }

        self.assertEqual(operator_pending, {"operator.filter_months_applied"})
        self.assertIn("parent_rows", PENDING_VERIFIERS["operator.filter_months_applied"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
