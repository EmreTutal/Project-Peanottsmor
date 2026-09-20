import pytest
from peanottsmor.agent.contracts import AgentBudget, ToolAgentAction
from peanottsmor.agent.executor import execute_action, _fingerprint
from support.agent import make_runtime
from peanottsmor.contracts import (
    ActiveArtifactRef,
    ExecutionStatus,
)
from peanottsmor.evidence.artifacts import LoadedArtifact
from peanottsmor.scripts.registry import build_registry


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

