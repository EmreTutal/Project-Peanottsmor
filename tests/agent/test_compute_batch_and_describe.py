"""`compute` with an `operations` list, and the read-only `describe` tool.

Nothing below the planner is mocked: the real lakehouse, the real operator
verifiers and a real temporary `ArtifactStore` run every step.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from peanottsmor.agent.catalogue import ACTIONS_TR
from peanottsmor.agent.contracts import (
    AgentBudget,
    AnalysisPlan,
    AnswerAgentAction,
    DeliverableSpec,
    ExecutionStatus,
    PlanAgentAction,
    PlannedStep,
    ToolAgentAction,
)
from peanottsmor.agent.loop import run_agent
from peanottsmor.contracts import ActiveArtifactRef
from peanottsmor.evidence.artifacts import LoadedArtifact
from peanottsmor.tools import MAX_BATCH_OPERATIONS, split_compute_operations
from peanottsmor.tools.describe import run_describe
from peanottsmor.tools.registry import TOOL_REGISTRY

from tests.support.agent import (
    NPL,
    NPL_COL,
    RATIO_COL,
    TOTAL_CREDIT,
    TOTAL_CREDIT_COL,
    ScriptedPlanner,
    make_runtime,
)

LAKEHOUSE = ToolAgentAction(
    action="lakehouse",
    thought_tr="Veri getir",
    goal_tr="Ham tablo",
    planned_step_id="step_lakehouse",
    outputs_for=("raw_table",),
    arguments={"series_ids": [NPL, TOTAL_CREDIT], "start_month": "2022-01", "end_month": "2022-06"},
)


def _batch(operations: list[dict[str, object]]) -> ToolAgentAction:
    return ToolAgentAction(
        action="compute",
        thought_tr="Oran ve aylık farkı tek adımda türet",
        goal_tr="Oran ve fark sütunları",
        planned_step_id="step_batch",
        outputs_for=("derived_table",),
        arguments={"operations": operations},
    )


# ----------------------------------------------------------------- compute list


def test_operations_list_costs_one_step_and_publishes_one_verified_version_each(
    tmp_path: Path,
) -> None:
    runtime = make_runtime(tmp_path)
    actions = [
        LAKEHOUSE,
        _batch(
            [
                {"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL},
                {"operation": "delta", "column": RATIO_COL},
            ]
        ),
    ]
    result = run_agent(
        "Takipteki kredilerin toplam kredilere oranının aylık değişimi nedir?",
        planner=ScriptedPlanner(actions),
        runtime=runtime,
        budget=AgentBudget(),
    )

    assert result.answer.status is ExecutionStatus.OK, result.answer.answer_tr
    assert [obs.action for obs in result.transcript] == ["plan", "lakehouse", "compute", "answer"]

    batch = result.transcript[2]
    assert batch.summary["columns_added"] == [RATIO_COL, f"{RATIO_COL}_delta"]
    assert batch.summary["versions_published"] == 2
    # Both operators' verified sentences reach the answer.
    assert RATIO_COL in batch.verified_answer_tr
    assert f"{RATIO_COL}_delta" in batch.verified_answer_tr

    tables = [a for a in result.answer.artifacts if a.kind == "table"]
    assert len(tables) == 1 and tables[0].version == 3

    # Lineage is exactly what two separate compute steps would have written:
    # v2 adds the ratio on v1, v3 adds the delta on v2, one column each.
    store = runtime.artifact_store
    artifact_id = tables[0].artifact_id
    v1, v2, v3 = (
        store.load(ActiveArtifactRef(artifact_id=artifact_id, version=n)) for n in (1, 2, 3)
    )
    assert set(v2.columns) - set(v1.columns) == {RATIO_COL}
    assert set(v3.columns) - set(v2.columns) == {f"{RATIO_COL}_delta"}
    assert v2.parent == v1.ref and v3.parent == v2.ref


def test_operations_list_matches_two_separate_compute_steps(tmp_path: Path) -> None:
    """Same table, byte for byte, whichever way the model asks for it."""

    ratio = {"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL}
    delta = {"operation": "delta", "column": RATIO_COL}

    def final_rows(root: Path, actions: list[ToolAgentAction]):
        runtime = make_runtime(root)
        result = run_agent("oran ve fark", planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget())
        assert result.answer.status is ExecutionStatus.OK, result.answer.answer_tr
        table = next(a for a in result.answer.artifacts if a.kind == "table")
        return runtime.artifact_store.load(
            ActiveArtifactRef(artifact_id=table.artifact_id, version=table.version)
        ).rows

    separate = [
        LAKEHOUSE,
        ToolAgentAction(action="compute", thought_tr="oran", goal_tr="oran", planned_step_id="s_ratio",
                        outputs_for=("ratio_col",), arguments=ratio),
        ToolAgentAction(action="compute", thought_tr="fark", goal_tr="fark", planned_step_id="s_delta",
                        outputs_for=("delta_col",), arguments=delta),
    ]
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    assert final_rows(tmp_path / "a", separate) == final_rows(tmp_path / "b", [LAKEHOUSE, _batch([ratio, delta])])


def test_a_refused_later_operation_applies_nothing(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    actions = [
        LAKEHOUSE,
        _batch(
            [
                {"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL},
                {"operation": "delta", "column": "boyle_bir_sutun_yok"},
            ]
        ),
    ]
    result = run_agent("oran ve fark", planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget())

    batch = next(obs for obs in result.transcript if obs.action == "compute")
    assert batch.status is not ExecutionStatus.OK
    assert batch.summary["failed_operation_index"] == 2
    assert batch.summary["failed_operation"] == "delta"
    assert batch.summary["applied"] is False
    assert batch.verified_answer_tr is None
    # The step is not completed and the run never claims the derived table.
    assert result.answer.status is not ExecutionStatus.OK
    assert RATIO_COL not in (result.answer.answer_tr or "")


def test_operations_envelope_is_refused_before_anything_runs() -> None:
    ratio = {"operation": "ratio", "column": "a", "other_column": "b"}
    assert split_compute_operations(ratio) == (ratio,)
    assert split_compute_operations({"operations": [ratio, {"operation": "delta", "column": "x"}]}) == (
        ratio,
        {"operation": "delta", "column": "x"},
    )
    for bad in (
        {},
        {"operations": []},
        {"operations": [{"operation": "ratio", "column": "a"}]},  # ratio needs other_column
        {"operation": "delta", "column": "a", "operations": [ratio]},  # both forms at once
        {"operations": [ratio] * (MAX_BATCH_OPERATIONS + 1)},
        {"operations": [{"operation": "delta", "column": "a", "sql": "drop"}]},  # unknown field
    ):
        with pytest.raises(ValidationError):
            split_compute_operations(bad)


def test_the_menu_shows_the_list_and_keeps_the_flat_form() -> None:
    fields = ACTIONS_TR["compute"]["alanlar"]
    assert "operations" in fields and "operation" in fields and "column" in fields
    assert "operasyon_argumanlari" in ACTIONS_TR["compute"]


# --------------------------------------------------------------------- describe


def _table(rows: tuple[dict[str, str], ...]) -> LoadedArtifact:
    return LoadedArtifact(
        ref=ActiveArtifactRef(artifact_id="artifact_source", version=1),
        producer=None,
        rows=rows,
        columns=tuple(rows[0]),
        tool="lakehouse",
        evidence={},
    )


SERIES = _table(
    (
        {"period": "2024-01", "kredi": "100"},
        {"period": "2024-02", "kredi": "140.5"},
        {"period": "2024-03", "kredi": ""},
        {"period": "2024-04", "kredi": "90"},
        {"period": "2024-05", "kredi": "125"},
    )
)


def test_describe_reports_extremes_with_their_periods_and_the_change() -> None:
    call = run_describe({"input_ref": "t1", "column": "kredi"}, active=SERIES)

    assert call.result.status is ExecutionStatus.OK
    summary = call.result.summary
    assert (summary["max"], summary["max_label"]) == (140.5, "2024-02")
    assert (summary["min"], summary["min_label"]) == (90.0, "2024-04")
    assert (summary["first"], summary["last"]) == (100.0, 125.0)
    assert summary["change"] == 25.0 and summary["change_pct"] == 25.0
    assert summary["mean"] == 113.875 and summary["median"] == 112.5
    assert summary["n"] == 4 and summary["excluded_n"] == 1
    for fragment in ("140.5", "2024-02", "90", "2024-04", "yüzde 25", "1 gözlem"):
        assert fragment in call.answer_tr


def test_describe_window_limits_the_rows_it_reads() -> None:
    call = run_describe(
        {"input_ref": "t1", "column": "kredi", "start_month": "2024-04", "end_month": "2024-05"},
        active=SERIES,
    )
    assert call.result.summary["n"] == 2
    assert call.result.summary["max_label"] == "2024-05"
    assert call.result.summary["first_label"] == "2024-04"


def test_describe_on_a_table_without_periods_reports_no_first_last_or_change() -> None:
    panel = _table(
        (
            {"il": "Ankara", "kredi": "50"},
            {"il": "İzmir", "kredi": "70"},
            {"il": "Van", "kredi": "20"},
        )
    )
    call = run_describe({"input_ref": "t1", "column": "kredi"}, active=panel)

    assert call.result.status is ExecutionStatus.OK
    assert call.result.summary["max_label"] == "İzmir"
    assert call.result.summary["min_label"] == "Van"
    assert "first" not in call.result.summary and "change" not in call.result.summary
    assert "değişim" not in call.answer_tr

    windowed = run_describe({"input_ref": "t1", "column": "kredi", "start_month": "2024-01"}, active=panel)
    assert windowed.result.status is ExecutionStatus.INVALID


def test_describe_repeated_periods_keep_extremes_but_drop_the_change() -> None:
    panel = _table(
        (
            {"period": "2024-01", "il": "Ankara", "kredi": "50"},
            {"period": "2024-01", "il": "Van", "kredi": "20"},
            {"period": "2024-02", "il": "Ankara", "kredi": "55"},
        )
    )
    call = run_describe({"input_ref": "t1", "column": "kredi"}, active=panel)
    assert call.result.status is ExecutionStatus.OK
    assert "change" not in call.result.summary
    assert call.result.warnings_tr
    # The period alone is ambiguous here, so the label names the row.
    assert call.result.summary["min_label"] == "2024-01 / Van"
    assert call.result.summary["max_label"] == "2024-02 / Ankara"


@pytest.mark.parametrize(
    ("arguments", "status", "error_code"),
    [
        ({"input_ref": "t1", "column": "yok"}, ExecutionStatus.INVALID, "column_not_found"),
        ({"input_ref": "t1", "column": "period"}, ExecutionStatus.INVALID, "arguments_invalid"),
        ({"input_ref": "tablo", "column": "kredi"}, ExecutionStatus.INVALID, "arguments_invalid"),
        (
            {"input_ref": "t1", "column": "kredi", "start_month": "2024-05", "end_month": "2024-01"},
            ExecutionStatus.INVALID,
            "arguments_invalid",
        ),
        (
            {"input_ref": "t1", "column": "kredi", "start_month": "2024-03", "end_month": "2024-04"},
            ExecutionStatus.INCONCLUSIVE,
            "describe_insufficient_data",
        ),
    ],
)
def test_describe_refuses_inside_the_envelope(arguments, status, error_code) -> None:
    call = run_describe(arguments, active=SERIES)
    assert call.result.status is status
    assert call.result.error_code == error_code
    assert call.answer_tr is None


def test_describe_blocks_its_sentence_when_the_recheck_disagrees(monkeypatch) -> None:
    import peanottsmor.tools.describe as module

    monkeypatch.setattr(module, "_recheck", lambda labels, values, summary: ["max"])
    call = run_describe({"input_ref": "t1", "column": "kredi"}, active=SERIES)
    assert call.result.status is ExecutionStatus.ERROR
    assert call.result.error_code == "verification_failed"
    assert call.answer_tr is None


def test_describe_is_registered_as_a_read_only_summary_tool() -> None:
    spec = TOOL_REGISTRY["describe"]
    assert spec.mutates_table is False and spec.requires_active_table is False
    # "analysis" would make plan validation refuse it in a summary-only plan.
    assert spec.produces == frozenset({"summary", "evidence"})
    assert "describe" in ACTIONS_TR


def test_describe_answers_a_summary_question_through_the_agent_loop(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    plan = PlanAgentAction(
        thought_tr="Tabloyu getirip sütunu özetleyeceğim",
        goal_tr="Plan",
        plan=AnalysisPlan(
            question_summary_tr="Takipteki krediler en yüksek ne zamandı",
            deliverables=(
                DeliverableSpec(id="tablo", description_tr="Çalışma tablosu", kind="table"),
                DeliverableSpec(id="ozet", description_tr="En yüksek değer ve ayı", kind="summary"),
            ),
            steps=(
                PlannedStep(id="s1", tool="lakehouse", purpose_tr="Tabloyu getir", outputs_for=("tablo",)),
                PlannedStep(id="s2", tool="describe", purpose_tr="Sütunu özetle", outputs_for=("ozet",)),
            ),
        ),
    )
    actions = [
        plan,
        ToolAgentAction(
            action="lakehouse", thought_tr="Seriyi getir", goal_tr="Tablo", planned_step_id="s1",
            outputs_for=("tablo",),
            arguments={"series_ids": [NPL], "start_month": "2022-01", "end_month": "2022-12"},
        ),
        ToolAgentAction(
            action="describe", thought_tr="Tek çağrıda özetle", goal_tr="Özet", planned_step_id="s2",
            outputs_for=("ozet",), arguments={"input_ref": "t1", "column": NPL_COL},
        ),
        AnswerAgentAction(thought_tr="Teslimler tamam", goal_tr="Cevap"),
    ]
    result = run_agent(
        "Takipteki krediler 2022 içinde en yüksek hangi aydaydı?",
        planner=ScriptedPlanner(actions, auto_plan=False),
        runtime=runtime,
        budget=AgentBudget(),
    )

    assert result.answer.status is ExecutionStatus.OK, result.answer.answer_tr
    described = next(obs for obs in result.transcript if obs.action == "describe")
    assert described.verified_answer_tr in result.answer.answer_tr
    assert described.summary["max_label"].startswith("2022-")
    # Read-only: the only table is still the lakehouse version.
    tables = [a for a in result.answer.artifacts if a.kind == "table"]
    assert [t.version for t in tables] == [1]
