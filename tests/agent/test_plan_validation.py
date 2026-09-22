"""Deterministic test suite for AnalysisPlan validation and step execution checks.

Verifies:
1. Unique IDs check (deliverable and step IDs).
2. Every required deliverable must be named by at least one step's `outputs_for`.
3. Active table requirement: plan must include a data-fetching step
   (lakehouse, web_url or ingest_series) if no active table exists; web_url
   itself publishes a document, not a table.
4. Analytical tools (causality, change_detection, anomaly) cannot be added
   without a matching `analysis` deliverable.
5. Runtime step validation: matching tool and exact `outputs_for` match.

Execution is strictly sequential and there is no `depends_on` graph
(Goal_Uygulama_Plani.md P01): a step's own tool refuses to run without an
active table at execution time (`executor.py`), so plan validation does not
duplicate that as a plan-time dependency check.
"""

from __future__ import annotations

import pytest

from peanottsmor.agent.contracts import (
    AnalysisPlan,
    DeliverableSpec,
    PlannedStep,
    ToolAgentAction,
)
from peanottsmor.agent.loop import _retroactive_deliverable_error
from peanottsmor.agent.plan_validation import (
    validate_analysis_plan,
    validate_plan_step,
)


def test_valid_plan_passes_validation() -> None:
    plan = AnalysisPlan(
        question_summary_tr="Kredi oran analizi",
        deliverables=(
            DeliverableSpec(
                id="raw_table",
                description_tr="Ham veri tablosu",
                required=True, kind="table"),
            DeliverableSpec(
                id="ratio_col",
                description_tr="Oran kolonu",
                required=True, kind="table"),
        ),
        steps=(
            PlannedStep(
                id="step_lakehouse",
                tool="lakehouse",
                purpose_tr="Veri getir",
                outputs_for=("raw_table",)),
            PlannedStep(
                id="step_compute",
                tool="compute",
                purpose_tr="Oran hesapla",
                outputs_for=("ratio_col",)),
        ),
    )
    valid, err = validate_analysis_plan(plan, has_active_table=False)
    assert valid is True
    assert err is None


def test_a_discovery_step_with_empty_outputs_for_is_valid() -> None:
    """A preparation step (here: a `web_search` that only narrows a later
    `web_url` call) does not have to invent a deliverable it does not
    produce -- empty `outputs_for` is valid (P01 item 3)."""

    plan = AnalysisPlan(
        question_summary_tr="Keşif adımı",
        deliverables=(DeliverableSpec(id="d1", description_tr="Sayfa", kind="evidence"),),
        steps=(
            PlannedStep(id="s1", tool="web_search", purpose_tr="Kaynak ara", outputs_for=()),
            PlannedStep(id="s2", tool="web_url", purpose_tr="Sayfayı getir", outputs_for=("d1",)),
        ),
    )
    valid, err = validate_analysis_plan(plan, has_active_table=False)
    assert valid is True
    assert err is None


def test_required_deliverable_must_be_satisfied() -> None:
    plan = AnalysisPlan(
        question_summary_tr="Eksik teslim",
        deliverables=(
            DeliverableSpec(id="d1", description_tr="d1", required=True, kind="table"),
            DeliverableSpec(id="d2", description_tr="d2", required=True, kind="table"),
        ),
        steps=(PlannedStep(id="s1", tool="lakehouse", purpose_tr="g", outputs_for=("d1",)),),
    )
    valid, err = validate_analysis_plan(plan)
    assert valid is False
    assert "Zorunlu teslim 'd2'" in (err or "")


def test_outputs_for_referencing_unknown_deliverable_is_rejected() -> None:
    plan = AnalysisPlan(
        question_summary_tr="Bilinmeyen teslim",
        deliverables=(DeliverableSpec(id="d1", description_tr="d1", kind="table"),),
        steps=(PlannedStep(id="s1", tool="lakehouse", purpose_tr="g", outputs_for=("d1", "ghost")),),
    )
    valid, err = validate_analysis_plan(plan)
    assert valid is False
    assert "tanımsız bir teslimi işaret ediyor" in (err or "")


def test_active_table_requiring_tool_needs_table_source_when_none_active() -> None:
    # No active table, compute is planned without lakehouse
    plan = AnalysisPlan(
        question_summary_tr="Tablosuz compute",
        deliverables=(DeliverableSpec(id="d1", description_tr="d1", kind="table"),),
        steps=(PlannedStep(id="s1", tool="compute", purpose_tr="g", outputs_for=("d1",)),),
    )
    valid, err = validate_analysis_plan(plan, has_active_table=False)
    assert valid is False
    assert "en az bir veri getirme adımı" in (err or "")


def test_analytical_tools_require_a_matching_analysis_deliverable() -> None:
    # No `analysis`-kind deliverable anywhere in the plan: causality is
    # refused as unrequested enrichment.
    plan = AnalysisPlan(
        question_summary_tr="İlişki teslimi eksik",
        deliverables=(
            DeliverableSpec(id="d1", description_tr="d1", kind="table"),
            DeliverableSpec(id="d2", description_tr="d2", kind="table"),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", purpose_tr="g", outputs_for=("d1",)),
            PlannedStep(id="s2", tool="causality", purpose_tr="g", outputs_for=("d2",)),
        ),
    )
    valid, err = validate_analysis_plan(plan, has_active_table=False)
    assert valid is False
    assert "causality" in (err or "")

    # Same plan shape with `anomaly` instead of `causality`: also refused,
    # for the same reason -- no `analysis` deliverable declared at all.
    plan_anomaly = plan.model_copy(
        update={
            "steps": (
                plan.steps[0],
                PlannedStep(id="s2", tool="anomaly", purpose_tr="g", outputs_for=("d2",)),
            )
        }
    )
    valid, err = validate_analysis_plan(plan_anomaly, has_active_table=False)
    assert valid is False
    assert "anomaly" in (err or "")


def test_any_analysis_kind_deliverable_allows_any_analytical_tool() -> None:
    """Section 4.1/P01 drops the old per-sub-type acceptance
    (`AnalysisAcceptance.analysis_type`): a plan declaring one generic
    `analysis` deliverable may satisfy it with any of `causality`,
    `change_detection`, or `anomaly` -- the model no longer has to pick a
    matching sub-type label the schema no longer carries."""

    for tool_name in ("causality", "change_detection", "anomaly"):
        plan = AnalysisPlan(
            question_summary_tr=f"{tool_name} testi",
            deliverables=(
                DeliverableSpec(id="d1", description_tr="d1", kind="table"),
                DeliverableSpec(id="d2", description_tr="d2", kind="analysis"),
            ),
            steps=(
                PlannedStep(id="s1", tool="lakehouse", purpose_tr="g", outputs_for=("d1",)),
                PlannedStep(id="s2", tool=tool_name, purpose_tr="g", outputs_for=("d2",)),
            ),
        )
        valid, err = validate_analysis_plan(plan, has_active_table=False)
        assert valid is True, (tool_name, err)
        assert err is None


def test_runtime_step_validation_checks_id_tool_and_outputs_for() -> None:
    plan = AnalysisPlan(
        question_summary_tr="Adım yürütme doğrulama testi",
        deliverables=(
            DeliverableSpec(id="d1", description_tr="d1", kind="table"),
            DeliverableSpec(id="d2", description_tr="d2", kind="table"),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", purpose_tr="g1", outputs_for=("d1",)),
            PlannedStep(id="s2", tool="compute", purpose_tr="g2", outputs_for=("d2",)),
        ),
    )

    # 1. Unknown planned_step_id
    action_unknown = ToolAgentAction(
        action="lakehouse",
        thought_tr="t",
        goal_tr="g",
        planned_step_id="unknown_step",
        outputs_for=("d1",),
        arguments={},
    )
    valid, err = validate_plan_step(action_unknown, plan, closed_step_ids=set(), verified_deliverables=set())
    assert valid is False
    assert "bulunmuyor" in (err or "")

    # 2. Tool mismatch
    action_tool_mismatch = ToolAgentAction(
        action="compute",
        thought_tr="t",
        goal_tr="g",
        planned_step_id="s1",
        outputs_for=("d1",),
        arguments={},
    )
    valid, err = validate_plan_step(action_tool_mismatch, plan, closed_step_ids=set(), verified_deliverables=set())
    assert valid is False
    assert "Aksiyon adı" in (err or "")

    # 3. outputs_for mismatch (subset or different)
    action_outputs_for_mismatch = ToolAgentAction(
        action="lakehouse",
        thought_tr="t",
        goal_tr="g",
        planned_step_id="s1",
        outputs_for=("d2",),
        arguments={},
    )
    valid, err = validate_plan_step(
        action_outputs_for_mismatch, plan, closed_step_ids=set(), verified_deliverables=set()
    )
    assert valid is False
    assert "birebir eşleşmiyor" in (err or "")

    # 4. Valid step
    valid_step1 = ToolAgentAction(
        action="lakehouse",
        thought_tr="t",
        goal_tr="g",
        planned_step_id="s1",
        outputs_for=("d1",),
        arguments={},
    )
    valid, err = validate_plan_step(valid_step1, plan, closed_step_ids=set(), verified_deliverables=set())
    assert valid is True
    assert err is None

    # 5. Already-completed step is rejected
    valid, err = validate_plan_step(valid_step1, plan, closed_step_ids={"s1"}, verified_deliverables=set())
    assert valid is False
    assert "daha önce tamamlanmış" in (err or "")

    # 6. A second, independent step remains valid regardless of order
    valid_step2 = ToolAgentAction(
        action="compute",
        thought_tr="t",
        goal_tr="g",
        planned_step_id="s2",
        outputs_for=("d2",),
        arguments={},
    )
    valid, err = validate_plan_step(valid_step2, plan, closed_step_ids={"s1"}, verified_deliverables={"d1"})
    assert valid is True
    assert err is None


def test_tool_capability_produces_mismatch_rejected() -> None:
    # `lakehouse` cannot produce an `analysis` deliverable.
    plan = AnalysisPlan(
        question_summary_tr="Uygunsuz teslim türü",
        deliverables=(
            DeliverableSpec(id="d1", description_tr="d1", kind="analysis"),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", purpose_tr="g1", outputs_for=("d1",)),
        ),
    )
    valid, err = validate_analysis_plan(plan, has_active_table=False)
    assert valid is False
    assert "türünde teslim üretemez" in (err or "")

    # Runtime step validation rejects the same mismatch.
    action = ToolAgentAction(
        action="lakehouse",
        thought_tr="t",
        goal_tr="g",
        planned_step_id="s1",
        outputs_for=("d1",),
        arguments={},
    )
    valid_step, err_step = validate_plan_step(action, plan, closed_step_ids=set(), verified_deliverables=set())
    assert valid_step is False
    assert "türünde teslim üretemez" in (err_step or "")


def _image_plan(*, d1_kind: str = "table", s1_outputs: tuple[str, ...] = ()) -> AnalysisPlan:
    return AnalysisPlan(
        question_summary_tr="Görseldeki değeri çıkar",
        deliverables=(
            DeliverableSpec(id="d1", description_tr="Görsel tablosu", kind=d1_kind),
            DeliverableSpec(id="d2", description_tr="Karşılaştırma", kind="summary"),
        ),
        steps=(
            PlannedStep(id="s1", tool="web_url", purpose_tr="Görseli al", outputs_for=s1_outputs),
            PlannedStep(
                id="s2",
                tool="document",
                purpose_tr="Tabloyu çıkar",
                outputs_for=() if s1_outputs else ("d1",),
            ),
            PlannedStep(id="s3", tool="sql", purpose_tr="Karşılaştır", outputs_for=("d2",)),
        ),
    )


def test_revision_cannot_weaken_an_unverified_required_deliverable() -> None:
    error = _retroactive_deliverable_error(
        _image_plan(), _image_plan(d1_kind="evidence"), set(), {"s1"}
    )
    assert error is not None and "'d1'" in error


def test_revision_cannot_credit_an_already_completed_step() -> None:
    old = _image_plan(d1_kind="evidence")
    new = _image_plan(d1_kind="evidence", s1_outputs=("d1",))
    error = _retroactive_deliverable_error(old, new, set(), {"s1"})
    assert error is not None and "'s1'" in error


def test_revision_changing_only_future_steps_is_accepted() -> None:
    new = _image_plan().model_copy(
        update={
            "steps": (
                *_image_plan().steps[:2],
                PlannedStep(id="s4", tool="sql", purpose_tr="Yeniden karşılaştır", outputs_for=("d2",)),
            )
        }
    )
    assert _retroactive_deliverable_error(_image_plan(), new, set(), {"s1"}) is None


def test_step_mismatch_names_the_open_steps_for_the_tool() -> None:
    action = ToolAgentAction(
        action="document",
        thought_tr="Tabloyu çıkarıyorum",
        goal_tr="Tablo",
        planned_step_id="s1",
        outputs_for=(),
        arguments={},
    )
    valid, message = validate_plan_step(action, _image_plan(), set(), set())
    assert not valid
    assert "'document' için açık adım(lar): s2." in message
