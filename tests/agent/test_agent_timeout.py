import time
from dataclasses import replace
import pytest
from unittest.mock import patch

from peanottsmor.agent.completion import CompletionGate
from peanottsmor.agent.contracts import (
    AgentBudget,
    DeliverableSpec,
    AnalysisPlan,
    PlannedStep,
    ToolAgentAction,
)
from peanottsmor.agent.executor import execute_action
from peanottsmor.contracts import (
    ActiveArtifactRef,
    ExecutionStatus,
)
from peanottsmor.evidence.artifacts import LoadedArtifact
from peanottsmor.tools.registry import TOOL_REGISTRY
from tests.support.agent import make_runtime


def _hanging_runner(*args, **kwargs):
    time.sleep(5.0)


def test_child_worker_timeout_and_cleanup(tmp_path) -> None:
    rows = [{"period": "2024-01", "col_a": 100.0, "col_b": 200.0}]
    ref = ActiveArtifactRef(artifact_id="art_test", version=1)
    active = LoadedArtifact(
        ref=ref,
        producer=None,
        tool="table",
        columns=("period", "col_a", "col_b"),
        rows=tuple(rows),  # type: ignore[arg-type]
        evidence={"runtime_column_semantics": {}},
    )

    budget = AgentBudget(max_tool_runtime_seconds=0.2, max_runtime_seconds=1.0)
    runtime = make_runtime(tmp_path)

    action = ToolAgentAction(
        action="compute",
        thought_tr="Hesapla",
        goal_tr="Oran hesapla",
        planned_step_id="s1",
        outputs_for=("d1",),
        arguments={
            "operation": "ratio",
            "column": "col_a",
            "other_column": "col_b",
        },
    )

    hanging_compute = replace(TOOL_REGISTRY["compute"], handler=_hanging_runner)
    with patch.dict("peanottsmor.tools.registry.TOOL_REGISTRY", {"compute": hanging_compute}):
        t0 = time.time()
        outcome = execute_action(
            action,
            step_index=1,
            active=active,
            runtime=runtime,
            budget=budget,
            run_id="run_timeout_test",
        )
        elapsed = time.time() - t0

    # Ensure it aborted quickly around timeout threshold
    assert elapsed < 2.0
    assert outcome.observation.status is ExecutionStatus.ERROR
    assert outcome.observation.error_code == "timeout"
    assert "aştı ve sonlandırıldı" in outcome.observation.warnings_tr[0]

    # Active table was not mutated
    assert outcome.active == active

    # Artifact store has no new artifacts published
    assert outcome.published_table is None

    # Completion gate evaluation produces INCONCLUSIVE with timeout
    plan = AnalysisPlan(
        question_summary_tr="Timeout plan",
        deliverables=(
            DeliverableSpec(
                id="d1",
                description_tr="Tablo",
                required=True, kind="table"),
        ),
        steps=(
            PlannedStep(
                id="s1",
                tool="compute",
                purpose_tr="Hesapla",
                outputs_for=("d1",)),
        ),
    )
    gate = CompletionGate()
    gate_outcome = gate.evaluate(
        run_id="run_timeout_test",
        plan=plan,
        action="timeout",
        observations=[outcome.observation],
        claims=[],
        budget=budget,
    )
    assert gate_outcome.status is ExecutionStatus.INCONCLUSIVE
    assert gate_outcome.error_code == "timeout"
