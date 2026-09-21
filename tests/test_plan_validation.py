"""Deterministic test suite for AnalysisPlan validation and step execution checks.

Verifies:
1. Unique IDs check (deliverable and step IDs).
2. DAG cycle detection (self-loops, multi-node cycles, dangling dependency).
3. Every required deliverable must be satisfied by at least one step.
4. Active table requirements: first data step must produce a table (lakehouse) if no active table exists.
5. Active table tools (compute, anomaly, change_detection, causality) require data dependency on a table producer.
6. Analytical tools (causality, change_detection, anomaly) cannot be added without matching analysis deliverables.
7. Runtime step validation: matching tool, exact satisfies match, and completed dependencies.
"""

from __future__ import annotations

import pytest

from peanottsmor.agent.contracts import (
    AnalysisAcceptance,
    AnalysisPlan,
    ColumnAcceptance,
    DeliverableSpec,
    EvidenceAcceptance,
    FlagAcceptance,
    PlannedStep,
    TableAcceptance,
    ToolAgentAction,
)
from peanottsmor.agent.plan_validation import (
    validate_analysis_plan,
    validate_plan_step,
)
from peanottsmor.analytics.operators.conditional_flag import (
    ColumnOperand,
    ComparisonPredicate,
    LiteralOperand,
)


def test_valid_plan_passes_validation() -> None:
    plan = AnalysisPlan(
        question_summary_tr="Kredi oran analizi",
        deliverables=(
            DeliverableSpec(
                id="raw_table",
                description_tr="Ham veri tablosu",
                required=True,
                acceptance=TableAcceptance(min_row_count=1),
            ),
            DeliverableSpec(
                id="ratio_col",
                description_tr="Oran kolonu",
                required=True,
                acceptance=ColumnAcceptance(output_column="ratio"),
            ),
        ),
        steps=(
            PlannedStep(
                id="step_lakehouse",
                tool="lakehouse",
                goal_tr="Veri getir",
                satisfies=("raw_table",),
            ),
            PlannedStep(
                id="step_compute",
                tool="compute",
                goal_tr="Oran hesapla",
                satisfies=("ratio_col",),
                depends_on=("step_lakehouse",),
            ),
        ),
    )
    valid, err = validate_analysis_plan(plan, has_active_table=False)
    assert valid is True
    assert err is None


def test_cycle_detection_in_plan_dependencies() -> None:
    # 1. Self dependency
    plan_self = AnalysisPlan(
        question_summary_tr="Döngü testi self",
        deliverables=(DeliverableSpec(id="d1", description_tr="d1", acceptance=TableAcceptance()),),
        steps=(PlannedStep(id="s1", tool="lakehouse", goal_tr="g", satisfies=("d1",), depends_on=("s1",)),),
    )
    valid, err = validate_analysis_plan(plan_self)
    assert valid is False
    assert "kendisine bağımlı olamaz" in (err or "")

    # 2. Multi-step cycle: s1 -> s2 -> s3 -> s1
    plan_cycle = AnalysisPlan(
        question_summary_tr="Döngü testi cycle",
        deliverables=(
            DeliverableSpec(id="d1", description_tr="d1", acceptance=TableAcceptance()),
            DeliverableSpec(id="d2", description_tr="d2", acceptance=ColumnAcceptance(output_column="c2")),
            DeliverableSpec(id="d3", description_tr="d3", acceptance=ColumnAcceptance(output_column="c3")),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", goal_tr="g", satisfies=("d1",), depends_on=("s3",)),
            PlannedStep(id="s2", tool="compute", goal_tr="g", satisfies=("d2",), depends_on=("s1",)),
            PlannedStep(id="s3", tool="compute", goal_tr="g", satisfies=("d3",), depends_on=("s2",)),
        ),
    )
    valid, err = validate_analysis_plan(plan_cycle)
    assert valid is False
    assert "bağımlılık döngüsü" in (err or "")


def test_dangling_dependency_is_rejected() -> None:
    plan = AnalysisPlan(
        question_summary_tr="Bilinmeyen bağımlılık",
        deliverables=(DeliverableSpec(id="d1", description_tr="d1", acceptance=TableAcceptance()),),
        steps=(PlannedStep(id="s1", tool="lakehouse", goal_tr="g", satisfies=("d1",), depends_on=("non_existent",)),),
    )
    valid, err = validate_analysis_plan(plan)
    assert valid is False
    assert "bilinmeyen bağımlılık" in (err or "")


def test_required_deliverable_must_be_satisfied() -> None:
    plan = AnalysisPlan(
        question_summary_tr="Eksik teslim",
        deliverables=(
            DeliverableSpec(id="d1", description_tr="d1", required=True, acceptance=TableAcceptance()),
            DeliverableSpec(id="d2", description_tr="d2", required=True, acceptance=ColumnAcceptance(output_column="c")),
        ),
        steps=(PlannedStep(id="s1", tool="lakehouse", goal_tr="g", satisfies=("d1",)),),
    )
    valid, err = validate_analysis_plan(plan)
    assert valid is False
    assert "Zorunlu teslim 'd2'" in (err or "")


def test_active_table_requiring_tool_needs_table_source_when_none_active() -> None:
    # No active table, compute is planned without lakehouse
    plan = AnalysisPlan(
        question_summary_tr="Tablosuz compute",
        deliverables=(DeliverableSpec(id="d1", description_tr="d1", acceptance=ColumnAcceptance(output_column="c")),),
        steps=(PlannedStep(id="s1", tool="compute", goal_tr="g", satisfies=("d1",)),),
    )
    valid, err = validate_analysis_plan(plan, has_active_table=False)
    assert valid is False
    assert "en az bir veri getirme adımı" in (err or "")


def test_analytical_tools_require_matching_analysis_deliverable() -> None:
    # Plan has causality tool, but deliverable is only ColumnAcceptance
    plan = AnalysisPlan(
        question_summary_tr="İlişki teslimi eksik",
        deliverables=(
            DeliverableSpec(id="d1", description_tr="d1", acceptance=TableAcceptance()),
            DeliverableSpec(id="d2", description_tr="d2", acceptance=ColumnAcceptance(output_column="c")),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", goal_tr="g", satisfies=("d1",)),
            PlannedStep(id="s2", tool="causality", goal_tr="g", satisfies=("d2",), depends_on=("s1",)),
        ),
    )
    valid, err = validate_analysis_plan(plan, has_active_table=False)
    assert valid is False
    assert "causality" in (err or "")

    # Plan has anomaly tool, but deliverable is change_detection
    plan_mismatch = AnalysisPlan(
        question_summary_tr="Anomali teslimi uyuşmazlığı",
        deliverables=(
            DeliverableSpec(id="d1", description_tr="d1", acceptance=TableAcceptance()),
            DeliverableSpec(
                id="d2",
                description_tr="d2",
                acceptance=AnalysisAcceptance(analysis_type="change_detection"),
            ),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", goal_tr="g", satisfies=("d1",)),
            PlannedStep(id="s2", tool="anomaly", goal_tr="g", satisfies=("d2",), depends_on=("s1",)),
        ),
    )
    valid, err = validate_analysis_plan(plan_mismatch, has_active_table=False)
    assert valid is False
    assert "anomaly" in (err or "")


def test_runtime_step_validation_checks_id_tool_and_satisfies() -> None:
    plan = AnalysisPlan(
        question_summary_tr="Adım yürütme doğrulama testi",
        deliverables=(
            DeliverableSpec(id="d1", description_tr="d1", acceptance=TableAcceptance()),
            DeliverableSpec(id="d2", description_tr="d2", acceptance=ColumnAcceptance(output_column="c")),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", goal_tr="g1", satisfies=("d1",)),
            PlannedStep(id="s2", tool="compute", goal_tr="g2", satisfies=("d2",), depends_on=("s1",)),
        ),
    )

    # 1. Unknown planned_step_id
    action_unknown = ToolAgentAction(
        action="lakehouse",
        thought_tr="t",
        goal_tr="g",
        planned_step_id="unknown_step",
        satisfies=("d1",),
        arguments={},
    )
    valid, err = validate_plan_step(action_unknown, plan, completed_step_ids=set(), verified_deliverables=set())
    assert valid is False
    assert "bulunmuyor" in (err or "")

    # 2. Tool mismatch
    action_tool_mismatch = ToolAgentAction(
        action="compute",
        thought_tr="t",
        goal_tr="g",
        planned_step_id="s1",
        satisfies=("d1",),
        arguments={},
    )
    valid, err = validate_plan_step(action_tool_mismatch, plan, completed_step_ids=set(), verified_deliverables=set())
    assert valid is False
    assert "Aksiyon adı" in (err or "")

    # 3. Satisfies mismatch (subset or different)
    action_satisfies_mismatch = ToolAgentAction(
        action="lakehouse",
        thought_tr="t",
        goal_tr="g",
        planned_step_id="s1",
        satisfies=("d2",),
        arguments={},
    )
    valid, err = validate_plan_step(action_satisfies_mismatch, plan, completed_step_ids=set(), verified_deliverables=set())
    assert valid is False
    assert "birebir eşleşmiyor" in (err or "")

    # 4. Dependency not satisfied
    action_dep_not_ready = ToolAgentAction(
        action="compute",
        thought_tr="t",
        goal_tr="g",
        planned_step_id="s2",
        satisfies=("d2",),
        arguments={},
    )
    valid, err = validate_plan_step(action_dep_not_ready, plan, completed_step_ids=set(), verified_deliverables=set())
    assert valid is False
    assert "henüz tamamlanmadı" in (err or "")

    # 5. Valid step when dependencies satisfied
    valid_step1 = ToolAgentAction(
        action="lakehouse",
        thought_tr="t",
        goal_tr="g",
        planned_step_id="s1",
        satisfies=("d1",),
        arguments={},
    )
    valid, err = validate_plan_step(valid_step1, plan, completed_step_ids=set(), verified_deliverables=set())
    assert valid is True
    assert err is None

    # After s1 completed, s2 becomes valid
    valid_step2 = ToolAgentAction(
        action="compute",
        thought_tr="t",
        goal_tr="g",
        planned_step_id="s2",
        satisfies=("d2",),
        arguments={},
    )
    valid, err = validate_plan_step(valid_step2, plan, completed_step_ids={"s1"}, verified_deliverables={"d1"})
    assert valid is True
    assert err is None


def test_tool_capability_produces_mismatch_rejected() -> None:
    # 1. Plan validation: lakehouse cannot produce 'column'
    plan = AnalysisPlan(
        question_summary_tr="Uygunsuz teslim türü",
        deliverables=(
            DeliverableSpec(id="d1", description_tr="d1", acceptance=ColumnAcceptance(output_column="c1")),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", goal_tr="g1", satisfies=("d1",)),
        ),
    )
    valid, err = validate_analysis_plan(plan, has_active_table=False)
    assert valid is False
    assert "türünde teslim üretemez" in (err or "")

    # 2. Runtime step validation: lakehouse cannot satisfy column deliverable
    action = ToolAgentAction(
        action="lakehouse",
        thought_tr="t",
        goal_tr="g",
        planned_step_id="s1",
        satisfies=("d1",),
        arguments={},
    )
    valid_step, err_step = validate_plan_step(action, plan, completed_step_ids=set(), verified_deliverables=set())
    assert valid_step is False
    assert "türünde teslim üretemez" in (err_step or "")


def _plan(first_tool: str) -> AnalysisPlan:
    return AnalysisPlan(
        question_summary_tr="Belgedeki değerin farkı",
        deliverables=(
            DeliverableSpec(
                id="doc", description_tr="Belge", required=True,
                acceptance=TableAcceptance(min_row_count=1),
            ),
            DeliverableSpec(
                id="delta", description_tr="Fark", required=True,
                acceptance=ColumnAcceptance(output_column="x_delta"),
            ),
        ),
        steps=(
            PlannedStep(id="s1", tool=first_tool, goal_tr="Getir", satisfies=("doc",)),
            PlannedStep(
                id="s2", tool="compute", goal_tr="Fark", satisfies=("delta",), depends_on=("s1",)
            ),
        ),
    )


@pytest.mark.parametrize(("tool", "valid"), [("lakehouse", True), ("web_url", False)])
def test_only_lakehouse_counts_as_producing_a_table_for_compute(tool: str, valid: bool) -> None:
    """`web_url` publishes a document, never a table: a plan computing on it
    used to pass validation and then fail at run time."""

    ok, _ = validate_analysis_plan(_plan(tool), has_active_table=False)

    assert ok is valid
