"""T02 (narrow): a registered operator applied to the active table as a new version.

What these tests pin, in the order the design depends on it:

* every operation runs on a recipe table, publishes the parent plus exactly one
  column, and passes the continuation checks plus its own recomputation;
* the three `continuation.*` checks each catch the seam they exist for, on a
  payload tampered in exactly that place;
* the new column's semantics travel with the table, so a later turn can analyse
  it with `transform=auto`, continue it with another operator, and still bind
  evidence to *both* series behind a ratio;
* the same works for a table no recipe made: the generic Lakehouse table and a
  confirmed external series -- the path that makes this not finance-specific;
* refusals keep their own codes instead of becoming a generic failure.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from peanottsmor.analytics.column_semantics import lineage
from peanottsmor.analytics.recipes.operator_continuation import (
    SCRIPT_REF,
    ApplyOperatorParams,
    apply_operator_to_active_table,
)
from peanottsmor.contracts import (
    ActiveArtifactRef,
    ExecuteSelection,
    ExecutionStatus,
    QuestionRequest,
)
from peanottsmor.evidence import ArtifactStore
from peanottsmor.evidence.artifacts import LoadedArtifact
from peanottsmor.evidence.claims import add_required_caveats, render_verified_payload
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.orchestration.execution import RunFailure, execute_recipe
from peanottsmor.scripts.registry import build_registry
from peanottsmor.scripts.spec import ExecutionContext, ScriptExecutionError
from peanottsmor.verification.registry import verify_recipe_payload

from test_banking_ratio_recipes import q09_payload
from test_flexible_series import _external_payload

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = build_registry()
TEMPLATE = PLAN_TEMPLATES[SCRIPT_REF.script_id]

NPL = "bddk_nonperforming_loans_month_end"
CREDIT = "bddk_total_credit_month_end"
NPL_RATIO = f"{NPL}_share_of_{CREDIT}"
CONTRIBUTION = "npl_ratio_numerator_contribution_percentage_point"


def _as_loaded(payload, artifact_id: str = "artifact_parent") -> LoadedArtifact:
    """A payload as the store would hand it back: CSV strings, evidence kept."""

    rows = tuple(
        {key: "" if value is None else str(value) for key, value in row.items()}
        for row in payload.table_rows
    )
    return LoadedArtifact(
        ref=ActiveArtifactRef(artifact_id=artifact_id, version=1),
        producer=payload.result.script_ref,
        columns=tuple(rows[0]),
        rows=rows,
        evidence=payload.evidence,
    )


def _execute(arguments: dict[str, object], active: LoadedArtifact):
    return execute_recipe(
        run_id="run_op",
        selection=ExecuteSelection(
            decision="execute", script_ref=SCRIPT_REF, arguments=arguments
        ),
        warnings_tr=(),
        request=QuestionRequest(question_tr="aktif tabloya sütun ekle", active_artifact=active.ref),
        active=active,
        registry=REGISTRY,
        repo_root=ROOT,
    )


def _verify(payload, active: LoadedArtifact, arguments: dict[str, object]):
    return verify_recipe_payload(
        run_id="run_op",
        script_ref=SCRIPT_REF,
        arguments=arguments,
        payload=payload,
        verifier_ids=TEMPLATE.verifier_ids,
        requirement_ids=TEMPLATE.satisfies_requirement_ids,
        parent_rows=tuple(dict(row) for row in active.rows),
    )


def _statuses(report) -> dict[str, str]:
    return {check.verifier_id: check.status.value for check in report.checks}


@pytest.fixture(scope="module")
def q09_active() -> LoadedArtifact:
    return _as_loaded(q09_payload())


OPERATIONS = [
    ({"operation": "pct_change", "column": CREDIT}, f"{CREDIT}_pct_change", "pct_change"),
    ({"operation": "delta", "column": CONTRIBUTION}, f"{CONTRIBUTION}_delta", "delta"),
    (
        {"operation": "rebase_index", "column": NPL, "base_period": "2022-01"},
        f"{NPL}_index_2022_01",
        "rebase_index",
    ),
    (
        {"operation": "ratio", "column": CREDIT, "other_column": NPL},
        f"{CREDIT}_share_of_{NPL}",
        "ratio",
    ),
]


@pytest.mark.parametrize(("arguments", "new_column", "operation"), OPERATIONS)
def test_each_operation_publishes_the_parent_plus_one_verified_column(
    q09_active, arguments, new_column, operation
) -> None:
    payload = add_required_caveats(_execute(arguments, q09_active))

    assert list(payload.table_rows[0]) == [*q09_active.columns, new_column]
    report = _verify(payload, q09_active, arguments)
    statuses = _statuses(report)
    for verifier_id in (
        "continuation.parent_preserved",
        "continuation.inputs_match_parent",
        "continuation.matches_operator",
        f"operator.{operation}_recomputed",
        "common.evidence_binding",
        "common.series_binding",
    ):
        assert statuses[verifier_id] == "passed", (verifier_id, report.checks)
    others = {
        f"operator.{name}_recomputed"
        for name in ("ratio", "pct_change", "delta", "rebase_index", "deflate")
    } - {f"operator.{operation}_recomputed"}
    assert {statuses[name] for name in others} == {"not_applicable"}

    rendered = render_verified_payload(payload, report)
    assert new_column in rendered.answer_tr
    assert "66 aylık satır ve önceki sütunlar korundu" in rendered.answer_tr


def test_a_ratio_of_two_series_binds_evidence_to_both(q09_active) -> None:
    payload = _execute({"operation": "ratio", "column": CREDIT, "other_column": NPL}, q09_active)
    assert payload.evidence["series_ids"] == [
        "bddk.total_credit.month_end",
        "bddk.nonperforming_loans.month_end",
    ]
    carried = payload.evidence["runtime_column_semantics"][f"{CREDIT}_share_of_{NPL}"]
    assert carried["stock_or_flow"] == "ratio"
    assert carried["inputs"] == [CREDIT, NPL]
    assert carried["operator"] == "ratio@1.0.0"


def test_a_defaulted_base_is_the_first_month_and_is_said_out_loud(q09_active) -> None:
    arguments = {"operation": "rebase_index", "column": NPL}
    payload = add_required_caveats(_execute(arguments, q09_active))
    assert payload.result.summary["base_period"] == "2021-01"
    assert payload.result.summary["base_period_defaulted"] is True
    rendered = render_verified_payload(payload, _verify(payload, q09_active, arguments))
    assert any("2021-01 baz alındı" in warning for warning in rendered.result.warnings_tr)


# --- The three continuation checks catch their own seam --------------------------


def _tampered_report(q09_active, mutate):
    arguments = {"operation": "pct_change", "column": CREDIT}
    payload = _execute(arguments, q09_active)
    payload = mutate(payload)
    return _statuses(_verify(payload, q09_active, arguments))


def test_parent_preserved_catches_a_changed_parent_cell(q09_active) -> None:
    def mutate(payload):
        rows = [dict(row) for row in payload.table_rows]
        rows[5][NPL] = "1"
        return payload.model_copy(update={"table_rows": rows})

    assert _tampered_report(q09_active, mutate)["continuation.parent_preserved"] == "failed"


def test_inputs_match_parent_catches_an_operator_fed_other_numbers(q09_active) -> None:
    def mutate(payload):
        table = payload.derived_table
        rows = [dict(row) for row in table.rows]
        rows[3][CREDIT] = "1"
        return payload.model_copy(
            update={"derived_table": table.model_copy(update={"rows": tuple(rows)})}
        )

    assert _tampered_report(q09_active, mutate)["continuation.inputs_match_parent"] == "failed"


def test_matches_operator_catches_a_value_not_carried_onto_its_month(q09_active) -> None:
    def mutate(payload):
        rows = [dict(row) for row in payload.table_rows]
        column = f"{CREDIT}_pct_change"
        rows[7][column], rows[8][column] = rows[8][column], rows[7][column]
        return payload.model_copy(update={"table_rows": rows})

    assert _tampered_report(q09_active, mutate)["continuation.matches_operator"] == "failed"


def test_matches_operator_catches_a_summary_that_is_not_the_table(q09_active) -> None:
    def mutate(payload):
        summary = {**payload.result.summary, "empty_cell_count": 0}
        return payload.model_copy(
            update={"result": payload.result.model_copy(update={"summary": summary})}
        )

    assert _tampered_report(q09_active, mutate)["continuation.matches_operator"] == "failed"


# --- Refusals keep their codes ---------------------------------------------------


@pytest.mark.parametrize(
    "arguments",
    [
        {"operation": "ratio", "column": CREDIT},
        {"operation": "delta", "column": CREDIT, "other_column": NPL},
        {"operation": "pct_change", "column": CREDIT, "base_period": "2022-01"},
        {"operation": "ratio", "column": CREDIT, "other_column": CREDIT},
        {"operation": "moving_average", "column": CREDIT},
    ],
)
def test_arguments_that_do_not_fit_the_operation_are_invalid(arguments) -> None:
    with pytest.raises(ValidationError):
        ApplyOperatorParams.model_validate(arguments)


@pytest.mark.parametrize(
    ("arguments", "code"),
    [
        ({"operation": "pct_change", "column": "no_such_column"}, "column_not_found"),
        # A ratio is not a level: its relative change is refused, not computed.
        ({"operation": "pct_change", "column": NPL_RATIO}, "measure_type_unsupported"),
        # The Q09 table already publishes this delta; it is not written twice.
        ({"operation": "delta", "column": NPL_RATIO}, "column_already_exists"),
        (
            {"operation": "rebase_index", "column": NPL, "base_period": "2019-01"},
            "base_period_out_of_range",
        ),
    ],
)
def test_refusals_keep_the_code_their_layer_chose(q09_active, arguments, code) -> None:
    with pytest.raises(RunFailure) as caught:
        _execute(arguments, q09_active)
    assert caught.value.error_code == code


def test_a_column_nobody_registered_is_refused_rather_than_guessed(q09_active) -> None:
    rows = tuple({**row, "mystery_level": "5"} for row in q09_active.rows)
    active = LoadedArtifact(
        ref=q09_active.ref, producer=q09_active.producer,
        columns=(*q09_active.columns, "mystery_level"), rows=rows,
        evidence=q09_active.evidence,
    )
    with pytest.raises(RunFailure) as caught:
        _execute({"operation": "pct_change", "column": "mystery_level"}, active)
    assert caught.value.error_code == "column_semantics_unknown"


def test_a_table_with_a_gap_in_its_months_is_refused(q09_active) -> None:
    rows = q09_active.rows[:10] + q09_active.rows[11:]
    params = ApplyOperatorParams(operation="delta", column=CREDIT)
    with pytest.raises(ScriptExecutionError) as caught:
        apply_operator_to_active_table(
            params,
            ExecutionContext(
                repo_root=ROOT, active_artifact=q09_active.ref, active_rows=rows,
                active_producer=q09_active.producer, active_evidence=q09_active.evidence,
            ),
        )
    assert "ardışık" in str(caught.value)


def test_no_active_table_is_missing_context() -> None:
    with pytest.raises(ScriptExecutionError) as caught:
        apply_operator_to_active_table(
            ApplyOperatorParams(operation="delta", column=CREDIT),
            ExecutionContext(repo_root=ROOT),
        )
    assert caught.value.error_code == "missing_context"


# --- Tables no recipe made: the part that is not finance-specific ----------------


def test_an_external_series_continues_with_runtime_semantics_and_binding(tmp_path) -> None:
    params, payload = _external_payload()
    store = ArtifactStore(ROOT, artifact_root=tmp_path / "a", temp_root=tmp_path / "t")
    published = store.publish(
        run_id="external",
        selection=ExecuteSelection(
            decision="execute",
            script_ref=payload.result.script_ref,
            arguments=params.model_dump(mode="json"),
        ),
        payload=payload,
    )
    active = store.load(
        ActiveArtifactRef(
            artifact_id=published.artifacts[0].artifact_id,
            version=published.artifacts[0].version,
        )
    )
    column = str(payload.result.summary["column"])
    arguments = {"operation": "delta", "column": column}
    result = add_required_caveats(_execute(arguments, active))

    new_column = f"{column}_delta"
    # A rate's difference is in percentage points, decided from the confirmed rate.
    assert result.result.summary["unit"] == "yüzde puan"
    assert result.evidence["runtime_series"] == payload.evidence["runtime_series"]
    assert column in result.evidence["runtime_column_semantics"]
    statuses = _statuses(_verify(result, active, arguments))
    assert statuses["common.series_binding"] == "passed"
    assert statuses["operator.delta_recomputed"] == "passed"
    assert lineage(
        new_column,
        repo_root=ROOT,
        runtime=result.evidence["runtime_column_semantics"],
    )[0].series_id == payload.evidence["runtime_series"][0]["series_id"]


def test_generic_table_then_ratio_then_analysis_then_delta_through_the_orchestrator(
    tmp_path,
) -> None:
    """Four turns, no question-specific recipe: the generic core end to end."""

    pytest.importorskip("langgraph.checkpoint.sqlite")
    from peanottsmor.analytics.recipes.registered_series_table import (
        SCRIPT_REF as TABLE_REF,
    )
    from peanottsmor.llm.selector import SelectorOutcome
    from peanottsmor.orchestration import answer_question
    from peanottsmor.scripts.spec import ScriptRef

    store = ArtifactStore(ROOT, artifact_root=tmp_path / "a", temp_root=tmp_path / "t")

    def ask(question: str, script_ref, arguments, active=None):
        class _Selector:
            def select(self, request, descriptors, active_metadata):
                return SelectorOutcome(
                    decision=ExecuteSelection(
                        decision="execute", script_ref=script_ref, arguments=arguments
                    )
                )

        answer = answer_question(
            QuestionRequest(question_tr=question, active_artifact=active),
            selector=_Selector(),
            registry=REGISTRY,
            artifact_store=store,
            repo_root=ROOT,
            database_path=tmp_path / "orchestrator.sqlite3",
        )
        assert answer.status is ExecutionStatus.OK, answer.answer_tr
        table = next(ref for ref in answer.artifacts if ref.kind == "table")
        return answer, ActiveArtifactRef(artifact_id=table.artifact_id, version=table.version)

    _, table = ask(
        "Toplam krediler ile toplam mevduatı 2022-2024 için tek tabloda göster.",
        TABLE_REF,
        {
            "series_queries": ["toplam krediler", "toplam mevduat"],
            "start_month": "2022-01",
            "end_month": "2024-12",
        },
    )
    columns = store.load(table).columns
    credit = next(name for name in columns if "credit" in name)
    deposits = next(name for name in columns if "deposit" in name)

    answer, with_ratio = ask(
        "Kredilerin mevduata oranını tabloya ekle.",
        SCRIPT_REF,
        {"operation": "ratio", "column": credit, "other_column": deposits},
        table,
    )
    ratio = f"{credit}_share_of_{deposits}"
    assert ratio in answer.answer_tr
    assert with_ratio.version == table.version + 1

    detected, _ = ask(
        "Bu oranın seviyesi ne zaman değişti?",
        ScriptRef(script_id="change_point", version="1.0.0"),
        {"column": ratio},
        with_ratio,
    )
    assert detected.status is ExecutionStatus.OK

    answer, with_delta = ask(
        "Oranın aylık farkını ekle.",
        SCRIPT_REF,
        {"operation": "delta", "column": ratio},
        with_ratio,
    )
    loaded = store.load(with_delta)
    assert f"{ratio}_delta" in loaded.columns
    semantics = loaded.evidence["runtime_column_semantics"][f"{ratio}_delta"]
    assert semantics["unit"] == "yüzde puan"
    assert {item.series_id for item in lineage(
        f"{ratio}_delta", repo_root=ROOT, runtime=loaded.evidence["runtime_column_semantics"]
    )} == {"bddk.total_credit.month_end", "bddk.total_deposits.month_end"}
