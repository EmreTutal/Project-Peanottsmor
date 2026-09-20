import pytest

from peanottsmor.agent.contracts import AgentBudget, ToolAgentAction
from peanottsmor.agent.executor import (
    _fingerprint,
    _normalise_optional_null_arguments,
    execute_action,
)
from peanottsmor.contracts import (
    ActiveArtifactRef,
    ExecutionStatus,
)
from peanottsmor.evidence.artifacts import LoadedArtifact
from peanottsmor.scripts.registry import build_registry
from support.agent import TOTAL_CREDIT, TOTAL_CREDIT_COL, make_runtime


def _make_loaded(version: int, rows: list[dict[str, object]]) -> LoadedArtifact:
    ref = ActiveArtifactRef(artifact_id="art_test", version=version)
    evidence = {
        "runtime_column_semantics": {
            "col_a": {
                "series_id": "s_a",
                "stock_or_flow": "stock",
                "unit": "TRY",
                "status": "ready",
                "source_url": "https://example.com/a",
            },
            "col_b": {
                "series_id": "s_b",
                "stock_or_flow": "stock",
                "unit": "TRY",
                "status": "ready",
                "source_url": "https://example.com/b",
            },
        }
    }
    columns = tuple(rows[0].keys()) if rows else ()
    return LoadedArtifact(
        ref=ref,
        producer=None,
        tool="table",
        columns=columns,
        rows=tuple(rows),  # type: ignore[arg-type]
        evidence=evidence,
    )


def test_semantic_fingerprint_identical_across_table_versions() -> None:
    rows = [
        {"period": "2024-01", "col_a": 100.0, "col_b": 200.0},
        {"period": "2024-02", "col_a": 110.0, "col_b": 210.0},
    ]
    v1 = _make_loaded(version=1, rows=rows)
    v2 = _make_loaded(version=2, rows=rows)

    action = ToolAgentAction(
        action="compute",
        thought_tr="Oran hesapla",
        goal_tr="Oran hesapla",
        planned_step_id="s1",
        satisfies=("d1",),
        arguments={
            "operation": "ratio",
            "column": "col_a",
            "other_column": "col_b",
        },
    )

    fp1 = _fingerprint(action, v1)
    fp2 = _fingerprint(action, v2)

    assert fp1 == fp2, "Fingerprint must be identical across artifact version bumps if content and lineage match"


def test_repeated_call_blocked_across_versions(tmp_path) -> None:
    rows = [
        {"period": "2024-01", "col_a": 100.0, "col_b": 200.0},
        {"period": "2024-02", "col_a": 110.0, "col_b": 210.0},
    ]
    v1 = _make_loaded(version=1, rows=rows)
    v2 = _make_loaded(version=2, rows=rows)

    budget = AgentBudget()
    runtime = make_runtime(tmp_path)

    action = ToolAgentAction(
        action="compute",
        thought_tr="Oran hesapla",
        goal_tr="Oran hesapla",
        planned_step_id="s1",
        satisfies=("d1",),
        arguments={
            "operation": "ratio",
            "column": "col_a",
            "other_column": "col_b",
        },
    )

    # Pre-populate budget as if step ran on v1
    fp1 = _fingerprint(action, v1)
    budget.spent_fingerprints = (fp1,)

    # Attempt to run on v2 with identical content
    outcome = execute_action(
        action,
        step_index=2,
        active=v2,
        runtime=runtime,
        budget=budget,
        run_id="run_test",
    )

    assert outcome.observation.status is ExecutionStatus.ERROR
    assert outcome.observation.error_code == "execution_failed"
    assert any("tekrar çalıştırılmadı" in w for w in outcome.observation.warnings_tr)


def test_arguments_invalid_call_does_not_spend_its_fingerprint(tmp_path) -> None:
    """A call refused purely on its own arguments never ran, so it must not
    block a later attempt with the same arguments from being reported the
    same way. Measured live on 2026-09-20: a `compute` call sent `delta` an
    invalid `null_policy` value, was refused with `arguments_invalid`
    (`compute parametreleri geçerli değil: 1 hata`), and the very next turn
    -- the model retrying, whether corrected or not -- was told only "aynı
    argümanlarla ... daha önce denendi", losing the field-level detail that
    would have let it actually fix the call."""

    rows = [
        {"period": "2024-01", "col_a": 100.0, "col_b": 200.0},
        {"period": "2024-02", "col_a": 110.0, "col_b": 210.0},
    ]
    active = _make_loaded(version=1, rows=rows)
    budget = AgentBudget()
    runtime = make_runtime(tmp_path)

    bad_action = ToolAgentAction(
        action="compute",
        thought_tr="Delta hesapla",
        goal_tr="Delta hesapla",
        planned_step_id="s1",
        satisfies=("d1",),
        arguments={"operation": "delta", "column": "col_a", "null_policy": "invalid_choice"},
    )

    first = execute_action(
        bad_action, step_index=1, active=active, runtime=runtime, budget=budget, run_id="run_test",
    )
    assert first.observation.error_code == "arguments_invalid"
    assert budget.spent_fingerprints == ()
    assert budget.tool_calls == 0

    # A second attempt with the exact same (still invalid) arguments must be
    # told the same concrete thing again -- not "already tried, didn't run".
    second = execute_action(
        bad_action, step_index=2, active=active, runtime=runtime, budget=budget, run_id="run_test",
    )
    assert second.observation.error_code == "arguments_invalid"
    assert budget.spent_fingerprints == ()
    assert budget.tool_calls == 0

    # The corrected call (no null_policy) is a different, valid action and
    # must actually run.
    fixed_action = ToolAgentAction(
        action="compute",
        thought_tr="Delta hesapla",
        goal_tr="Delta hesapla",
        planned_step_id="s1",
        satisfies=("d1",),
        arguments={"operation": "delta", "column": "col_a"},
    )
    third = execute_action(
        fixed_action, step_index=3, active=active, runtime=runtime, budget=budget, run_id="run_test",
    )
    assert third.observation.error_code != "arguments_invalid"
    assert len(budget.spent_fingerprints) == 1
    assert budget.tool_calls == 1


@pytest.mark.parametrize(
    ("action_name", "optional_field"),
    [
        ("lakehouse", "entity"),
        ("web_search", "max_results"),
        ("web_url", "expected_content_hint"),
        ("compute", "null_policy"),
        ("anomaly", "threshold"),
        ("change_detection", "penalty"),
        ("causality", "max_lag"),
    ],
)
def test_optional_null_placeholders_are_omitted_for_every_tool(
    action_name: str, optional_field: str
) -> None:
    """The normalisation is a tool-contract rule, not a Q1/compute special case."""

    action = ToolAgentAction(
        action=action_name,  # type: ignore[arg-type]
        thought_tr="Opsiyonel alanı kullanmıyorum",
        goal_tr="Araç çağrısı",
        planned_step_id="s1",
        satisfies=("d1",),
        arguments={optional_field: None, "unknown_field": None},
    )

    normalised = _normalise_optional_null_arguments(action)

    assert optional_field not in normalised.arguments
    # Unknown fields remain visible to the tool's extra="forbid" validation.
    assert normalised.arguments["unknown_field"] is None


def test_required_null_is_not_normalised_away() -> None:
    # `start_month` is required on the lakehouse tool, so its null must survive
    # and be rejected by validation. `series_ids` is not a required field here:
    # it alternates with `queries`, so a null there is a genuine omission.
    action = ToolAgentAction(
        action="lakehouse",
        thought_tr="Eksik zorunlu alan",
        goal_tr="Ret",
        planned_step_id="s1",
        satisfies=("d1",),
        arguments={"start_month": None},
    )

    assert _normalise_optional_null_arguments(action).arguments["start_month"] is None


def test_null_placeholder_and_omitted_field_share_one_executed_call(tmp_path) -> None:
    """A harmless JSON null reaches the operator and deduplicates as omission."""

    budget = AgentBudget()
    runtime = make_runtime(tmp_path)
    fetched = execute_action(
        ToolAgentAction(
            action="lakehouse",
            thought_tr="Kayıtlı seriyi getir",
            goal_tr="Aktif tablo",
            planned_step_id="fetch",
            satisfies=("table",),
            arguments={
                "series_ids": [TOTAL_CREDIT],
                "start_month": "2021-01",
                "end_month": "2021-02",
            },
        ),
        step_index=1,
        active=None,
        runtime=runtime,
        budget=budget,
        run_id="run_test",
    )
    assert fetched.observation.status is ExecutionStatus.OK
    assert fetched.active is not None

    with_null = ToolAgentAction(
        action="compute",
        thought_tr="Delta hesapla",
        goal_tr="Delta sütunu",
        planned_step_id="s1",
        satisfies=("d1",),
        arguments={
            "operation": "delta",
            "column": TOTAL_CREDIT_COL,
            "null_policy": None,
        },
    )
    omitted = with_null.model_copy(
        update={"arguments": {"operation": "delta", "column": TOTAL_CREDIT_COL}}
    )

    first = execute_action(
        with_null,
        step_index=2,
        active=fetched.active,
        runtime=runtime,
        budget=budget,
        run_id="run_test",
    )
    assert first.observation.status is ExecutionStatus.OK, first.observation.model_dump()
    assert first.observation.error_code is None

    repeat = execute_action(
        omitted,
        step_index=3,
        active=fetched.active,
        runtime=runtime,
        budget=budget,
        run_id="run_test",
    )
    assert repeat.observation.error_code == "execution_failed"
    assert repeat.observation.summary["repeat_of_step"] == 2


def test_repeated_call_message_names_the_step_it_repeats(tmp_path) -> None:
    rows = [{"period": "2024-01", "col_a": 100.0, "col_b": 200.0}]
    active = _make_loaded(version=1, rows=rows)
    budget = AgentBudget()
    runtime = make_runtime(tmp_path)

    action = ToolAgentAction(
        action="compute",
        thought_tr="Delta hesapla",
        goal_tr="Delta hesapla",
        planned_step_id="s1",
        satisfies=("d1",),
        arguments={"operation": "delta", "column": "col_a"},
    )

    first = execute_action(
        action, step_index=1, active=active, runtime=runtime, budget=budget, run_id="run_test",
    )
    assert first.observation.error_code != "arguments_invalid"

    repeat = execute_action(
        action, step_index=2, active=active, runtime=runtime, budget=budget, run_id="run_test",
    )
    assert repeat.observation.error_code == "execution_failed"
    assert repeat.observation.summary.get("repeat_of_step") == 1
    assert any("1. adımda" in w for w in repeat.observation.warnings_tr)


def test_semantic_fingerprint_changes_when_data_changes() -> None:
    rows1 = [
        {"period": "2024-01", "col_a": 100.0, "col_b": 200.0},
    ]
    rows2 = [
        {"period": "2024-01", "col_a": 999.0, "col_b": 200.0},
    ]
    v1 = _make_loaded(version=1, rows=rows1)
    v2 = _make_loaded(version=2, rows=rows2)

    action = ToolAgentAction(
        action="compute",
        thought_tr="Oran hesapla",
        goal_tr="Oran hesapla",
        planned_step_id="s1",
        satisfies=("d1",),
        arguments={
            "operation": "ratio",
            "column": "col_a",
            "other_column": "col_b",
        },
    )

    fp1 = _fingerprint(action, v1)
    fp2 = _fingerprint(action, v2)

    assert fp1 != fp2, "Fingerprint must change when input column values differ"


def test_unrelated_column_lineage_does_not_affect_fingerprint() -> None:
    rows = [{"period": "2024-01", "col_a": 100.0, "col_b": 200.0, "col_c": 50.0}]
    v1 = _make_loaded(version=1, rows=rows)
    # v2 has altered semantics for unrelated column col_c
    v2_evidence = dict(v1.evidence)
    v2_evidence["runtime_column_semantics"] = dict(v1.evidence.get("runtime_column_semantics", {}))
    v2_evidence["runtime_column_semantics"]["col_c"] = {
        "series_id": "different_c",
        "stock_or_flow": "flow",
        "unit": "USD",
        "status": "ready",
        "source_url": "https://example.com/c",
    }
    v2 = LoadedArtifact(
        ref=v1.ref,
        producer=v1.producer,
        tool=v1.tool,
        columns=v1.columns,
        rows=v1.rows,
        evidence=v2_evidence,
    )

    action = ToolAgentAction(
        action="compute",
        thought_tr="Oran hesapla",
        goal_tr="Oran hesapla",
        planned_step_id="s1",
        satisfies=("d1",),
        arguments={
            "operation": "ratio",
            "column": "col_a",
            "other_column": "col_b",
        },
    )

    fp1 = _fingerprint(action, v1)
    fp2 = _fingerprint(action, v2)

    assert fp1 == fp2, "Fingerprint should ignore changes in unrelated columns' lineage semantics"
