from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from peanottsmor.analytics.recipes import ChangePointParams, detect_change_points
from peanottsmor.analytics.recipes.banking_ratios import (
    CREDIT_DEPOSIT_DELTA_COLUMN,
    CREDIT_DEPOSIT_RATIO_COLUMN,
    CREDIT_DEPOSIT_SCRIPT_REF,
    NPL_DENOMINATOR_CONTRIBUTION_COLUMN,
    NPL_NUMERATOR_CONTRIBUTION_COLUMN,
    NPL_RATIO_COLUMN,
    NPL_RATIO_DELTA_COLUMN,
    NPL_RATIO_SCRIPT_REF,
    CreditDepositRatioParams,
    NonperformingLoanRatioParams,
    analyze_credit_deposit_ratio,
    analyze_nonperforming_loan_ratio,
)
from peanottsmor.contracts import ActiveArtifactRef, AssertionStatus
from peanottsmor.evidence import add_required_caveats, render_verified_payload
from peanottsmor.orchestration.engine import PLAN_TEMPLATES, compile_plan
from peanottsmor.scripts.registry import build_registry
from peanottsmor.scripts.spec import ExecutionContext
from peanottsmor.verification import verify_recipe_payload
from peanottsmor.verification.base import VerificationInput
from peanottsmor.verification.registry import VERIFIERS


ROOT = Path(__file__).resolve().parents[1]
CONTEXT = ExecutionContext(repo_root=ROOT)
ARGUMENTS = {"start_month": "2021-01", "end_month": "2026-06"}


def q04_payload():
    return analyze_credit_deposit_ratio(
        CreditDepositRatioParams(**ARGUMENTS), CONTEXT
    )


def q09_payload():
    return analyze_nonperforming_loan_ratio(
        NonperformingLoanRatioParams(**ARGUMENTS), CONTEXT
    )


def verification_input(payload, rows=None, summary=None):
    published = rows if rows is not None else payload.table_rows
    table = payload.derived_table
    if rows is not None:
        table = table.model_copy(update={"rows": tuple(dict(row) for row in rows)})
    return VerificationInput(
        run_id="run_ratio",
        script_ref=payload.result.script_ref,
        arguments=ARGUMENTS,
        table_rows=tuple(dict(row) for row in published),
        summary=dict(summary if summary is not None else payload.result.summary),
        evidence=dict(payload.evidence),
        derived_table=table,
    )


def render(payload):
    payload = add_required_caveats(payload)
    template = PLAN_TEMPLATES[payload.result.script_ref.script_id]
    report = verify_recipe_payload(
        run_id="run_ratio",
        script_ref=payload.result.script_ref,
        arguments=ARGUMENTS,
        payload=payload,
        verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids,
    )
    return render_verified_payload(payload, report), report


def test_q04_real_data_has_ratio_delta_extremes_and_change_point_target() -> None:
    payload = q04_payload()

    assert len(payload.table_rows) == 66
    assert [step.producer.script_id for step in payload.derived_table.lineage] == [
        "ratio",
        "delta",
    ]
    assert payload.result.summary["fastest_increase_periods"] == "2023-05"
    assert payload.result.summary["fastest_increase_percentage_point"] == 3.1
    assert payload.result.summary["fastest_decrease_periods"] == "2022-07"
    assert payload.result.summary["fastest_decrease_percentage_point"] == -5.07
    assert payload.evidence["continuation"] == {
        "script_id": "change_point",
        "column": CREDIT_DEPOSIT_RATIO_COLUMN,
        "transform": "none",
    }


def test_q09_contributions_reconcile_every_displayed_month() -> None:
    payload = q09_payload()

    assert len(payload.table_rows) == 66
    for row in payload.table_rows:
        change = row[NPL_RATIO_DELTA_COLUMN]
        numerator = row[NPL_NUMERATOR_CONTRIBUTION_COLUMN]
        denominator = row[NPL_DENOMINATOR_CONTRIBUTION_COLUMN]
        if change is None:
            assert numerator is None and denominator is None
        else:
            assert Decimal(str(numerator)) + Decimal(str(denominator)) == Decimal(
                str(change)
            )
    assert payload.result.summary["decomposition_period"] == "2021-11"
    assert payload.result.summary[
        "decomposition_ratio_change_percentage_point"
    ] == -0.3
    assert payload.result.summary[
        "decomposition_numerator_contribution_percentage_point"
    ] == 0.17
    assert payload.result.summary[
        "decomposition_denominator_contribution_percentage_point"
    ] == -0.47


def test_both_recipes_verify_and_render_only_verified_numbers() -> None:
    q04, q04_report = render(q04_payload())
    q09, q09_report = render(q09_payload())

    assert q04_report.safe_to_synthesize is True
    assert q09_report.safe_to_synthesize is True
    assert "2023-05" in q04.answer_tr and "2022-07" in q04.answer_tr
    assert "2021-11" in q09.answer_tr
    assert "pay katkısı 0.17" in q09.answer_tr
    assert "payda katkısı -0.47" in q09.answer_tr
    assert q04.evidence["grade"] == "descriptive"
    assert q09.evidence["grade"] == "descriptive"


def test_corrupted_ratio_delta_and_contribution_fail_independent_checks() -> None:
    q04 = q04_payload()
    q04_rows = [dict(row) for row in q04.table_rows]
    q04_rows[3][CREDIT_DEPOSIT_DELTA_COLUMN] = 999.0
    assert VERIFIERS["operator.delta_recomputed"](
        verification_input(q04, q04_rows)
    ).status is AssertionStatus.FAILED

    q09 = q09_payload()
    q09_rows = [dict(row) for row in q09.table_rows]
    q09_rows[3][NPL_NUMERATOR_CONTRIBUTION_COLUMN] = 999.0
    assert VERIFIERS["banking_ratio.npl_decomposition"](
        verification_input(q09, q09_rows)
    ).status is AssertionStatus.FAILED


def test_tampered_extreme_summary_fails_and_cannot_be_rendered() -> None:
    payload = q04_payload()
    summary = {**payload.result.summary, "fastest_increase_periods": "2024-01"}

    check = VERIFIERS["banking_ratio.summary"](
        verification_input(payload, summary=summary)
    )

    assert check.status is AssertionStatus.FAILED


def test_recipes_are_registered_reachable_and_need_no_active_table() -> None:
    ids = {spec.script_ref.script_id for spec in build_registry().descriptors()}
    for ref in (CREDIT_DEPOSIT_SCRIPT_REF, NPL_RATIO_SCRIPT_REF):
        assert ref.script_id in ids
        template = PLAN_TEMPLATES[ref.script_id]
        assert template.requires_active_artifact is False
        plan = compile_plan(
            run_id="run_ratio",
            script_ref=ref,
            arguments=ARGUMENTS,
            has_active_artifact=False,
        )
        assert len(plan.steps) == 1


def test_change_point_accepts_each_ratio_as_the_next_turn() -> None:
    for payload, column in (
        (q04_payload(), CREDIT_DEPOSIT_RATIO_COLUMN),
        (q09_payload(), NPL_RATIO_COLUMN),
    ):
        active_rows = tuple(
            {
                key: "" if value is None else str(value)
                for key, value in row.items()
            }
            for row in payload.table_rows
        )
        continuation = detect_change_points(
            ChangePointParams(column=column, transform="none"),
            ExecutionContext(
                repo_root=ROOT,
                active_artifact=ActiveArtifactRef(artifact_id="artifact_ratio", version=1),
                active_rows=active_rows,
                active_producer=payload.result.script_ref,
            ),
        )

        assert continuation.result.summary["column"] == column
        assert continuation.result.summary["transform"] == "none"
        assert len(continuation.table_rows) == 66


def test_execute_recipe_fills_in_none_transform_for_a_ratio_column_left_at_auto() -> None:
    """A continuation naming a ratio column but no transform (what a natural-
    language question produces when the model leaves the default) must not
    hit `arguments_invalid` -- the recipe layer already knows "none" is the
    only correct explicit value for these two computed columns, proven by
    `test_change_point_accepts_each_ratio_as_the_next_turn` above.
    """

    from peanottsmor.contracts import ExecuteSelection, QuestionRequest, ScriptRef
    from peanottsmor.evidence.artifacts import LoadedArtifact
    from peanottsmor.orchestration.execution import execute_recipe

    change_point_ref = ScriptRef(script_id="change_point", version="1.0.0")

    for payload, column in (
        (q04_payload(), CREDIT_DEPOSIT_RATIO_COLUMN),
        (q09_payload(), NPL_RATIO_COLUMN),
    ):
        active_rows = tuple(
            {key: "" if value is None else str(value) for key, value in row.items()}
            for row in payload.table_rows
        )
        active = LoadedArtifact(
            ref=ActiveArtifactRef(artifact_id="artifact_ratio", version=1),
            producer=payload.result.script_ref,
            columns=tuple(payload.table_rows[0].keys()),
            rows=active_rows,
        )
        selection = ExecuteSelection(
            decision="execute",
            script_ref=change_point_ref,
            # No "transform" key at all -- exactly what a natural-language
            # continuation question produces when it does not know one is
            # required; ChangePointParams defaults it to "auto".
            arguments={"column": column},
        )
        payload = execute_recipe(
            run_id="run_ratio_continuation",
            selection=selection,
            warnings_tr=(),
            request=QuestionRequest(
                question_tr="kırılma bul",
                active_artifact=ActiveArtifactRef(artifact_id="artifact_ratio", version=1),
            ),
            active=active,
            registry=build_registry(),
            repo_root=ROOT,
        )

        assert payload.result.summary["column"] == column
        assert payload.result.summary["transform"] == "none"


def test_execute_recipe_fills_in_none_transform_for_anomaly_on_a_ratio_column_too() -> None:
    """The same gap `test_execute_recipe_fills_in_none_transform_for_a_ratio_column_left_at_auto`
    fixed for `change_point` also applies to `anomaly` -- it resolves its
    "auto" transform the same way (`analytics/recipes/_common.py::choose_transform`),
    so it hits the identical wall on these two computed ratio columns. Found
    2026-09-18 while checking the anomaly-marker chart rendering: the live
    CLI could not even produce an anomaly table for a ratio column to render,
    failing with `arguments_invalid` before reaching the chart at all.
    `_apply_known_transform_default` in `orchestration/execution.py` was
    scoped to `change_point`'s script_id only; it must also cover `anomaly`.
    """

    from peanottsmor.contracts import ExecuteSelection, QuestionRequest, ScriptRef
    from peanottsmor.evidence.artifacts import LoadedArtifact
    from peanottsmor.orchestration.execution import execute_recipe

    anomaly_ref = ScriptRef(script_id="anomaly", version="1.0.0")

    for payload, column in (
        (q04_payload(), CREDIT_DEPOSIT_RATIO_COLUMN),
        (q09_payload(), NPL_RATIO_COLUMN),
    ):
        active_rows = tuple(
            {key: "" if value is None else str(value) for key, value in row.items()}
            for row in payload.table_rows
        )
        active = LoadedArtifact(
            ref=ActiveArtifactRef(artifact_id="artifact_ratio", version=1),
            producer=payload.result.script_ref,
            columns=tuple(payload.table_rows[0].keys()),
            rows=active_rows,
        )
        selection = ExecuteSelection(
            decision="execute",
            script_ref=anomaly_ref,
            # No "transform" key -- exactly what a natural-language question
            # produces when it does not know one is required; AnomalyParams
            # defaults it to "auto".
            arguments={"column": column},
        )
        result = execute_recipe(
            run_id="run_ratio_anomaly_continuation",
            selection=selection,
            warnings_tr=(),
            request=QuestionRequest(
                question_tr="olağandışı ay var mı",
                active_artifact=ActiveArtifactRef(artifact_id="artifact_ratio", version=1),
            ),
            active=active,
            registry=build_registry(),
            repo_root=ROOT,
        )

        assert result.result.summary["column"] == column
        assert result.result.summary["transform"] == "none"
