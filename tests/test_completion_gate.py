import pytest
from peanottsmor.agent.completion import CompletionGate, CompletionGateOutcome
from peanottsmor.agent.contracts import (
    AgentBudget,
    AgentObservation,
    AnalysisPlan,
    DeliverableSpec,
    TableAcceptance,
    FlagAcceptance,
    PlannedStep,
    VerifiedClaimRef,
)
from peanottsmor.analytics.operators.conditional_flag import (
    ColumnOperand,
    ComparisonPredicate,
    LiteralOperand,
)
from peanottsmor.contracts import ArtifactRef, ExecutionStatus


def _sample_plan() -> AnalysisPlan:
    return AnalysisPlan(
        question_summary_tr="Test sorusu",
        deliverables=(
            DeliverableSpec(
                id="d1",
                description_tr="Tablo",
                required=True,
                acceptance=TableAcceptance(kind="table", required_columns=("col_a",)),
            ),
            DeliverableSpec(
                id="d2",
                description_tr="Bayrak",
                required=True,
                acceptance=FlagAcceptance(
                    kind="flag",
                    output_column="flag_col",
                    predicate=ComparisonPredicate(
                        kind="comparison",
                        op="gt",
                        left=ColumnOperand(kind="column", name="col_a"),
                        right=LiteralOperand(kind="literal", value=0.0),
                    ),
                ),
            ),
        ),
        steps=(
            PlannedStep(
                id="s1",
                tool="lakehouse",
                goal_tr="Tablo oluştur",
                satisfies=("d1",),
            ),
            PlannedStep(
                id="s2",
                tool="compute",
                goal_tr="Bayrak hesapla",
                satisfies=("d2",),
                depends_on=("s1",),
            ),
        ),
    )


def _make_art_ref(artifact_id: str, version: int = 1) -> ArtifactRef:
    return ArtifactRef(
        artifact_id=artifact_id,
        version=version,
        kind="table",
        relative_path=f"data/artifacts/{artifact_id}/v{version:04d}/table.parquet",
        media_type="application/vnd.apache.parquet",
        sha256="0" * 64,
    )


def test_completion_gate_ok_when_all_required_verified() -> None:
    gate = CompletionGate()
    plan = _sample_plan()
    budget = AgentBudget()
    claims = [
        VerifiedClaimRef(
            claim_id="c1",
            deliverable_id="d1",
            observation_step=1,
            artifact_id="art_1",
            artifact_version=1,
            evidence_ids=("ev_1",),
            answer_tr="Tablo üretildi.",
        ),
        VerifiedClaimRef(
            claim_id="c2",
            deliverable_id="d2",
            observation_step=2,
            artifact_id="art_2",
            artifact_version=1,
            evidence_ids=("ev_2",),
            answer_tr="Bayrak eklendi.",
        ),
    ]
    obs = [
        AgentObservation(
            step_index=1,
            action="lakehouse",
            thought_tr="Veri çek",
            goal_tr="Tablo oluştur",
            planned_step_id="s1",
            status=ExecutionStatus.OK,
            warnings_tr=("Uyarı 1",),
        ),
        AgentObservation(
            step_index=2,
            action="compute",
            thought_tr="Hesapla",
            goal_tr="Bayrak hesapla",
            planned_step_id="s2",
            status=ExecutionStatus.OK,
            summary={"output_column": "flag_col"},
            warnings_tr=("Uyarı 2",),
        ),
    ]
    outcome = gate.evaluate(
        run_id="run_1",
        plan=plan,
        action="answer",
        observations=obs,
        claims=claims,
        published_tables={"tab": _make_art_ref("art_2")},
        documents=[],
        budget=budget,
    )

    assert outcome.status is ExecutionStatus.OK
    assert outcome.error_code is None
    assert "1. Tablo üretildi." in outcome.answer_tr
    assert "2. Bayrak eklendi." in outcome.answer_tr
    assert outcome.warnings_tr == ("Uyarı 1", "Uyarı 2")
    assert outcome.deliverable_statuses == {"d1": "verified", "d2": "verified"}


def test_completion_gate_inconclusive_when_deliverable_missing() -> None:
    gate = CompletionGate()
    plan = _sample_plan()
    budget = AgentBudget()
    claims = [
        VerifiedClaimRef(
            claim_id="c1",
            deliverable_id="d1",
            observation_step=1,
            artifact_id="art_1",
            artifact_version=1,
            evidence_ids=("ev_1",),
            answer_tr="Tablo üretildi.",
        ),
    ]
    obs = [
        AgentObservation(
            step_index=1,
            action="lakehouse",
            thought_tr="Veri çek",
            goal_tr="Tablo oluştur",
            planned_step_id="s1",
            status=ExecutionStatus.OK,
        ),
    ]
    outcome = gate.evaluate(
        run_id="run_1",
        plan=plan,
        action="answer",
        observations=obs,
        claims=claims,
        published_tables={"tab": _make_art_ref("art_1")},
        documents=[],
        budget=budget,
    )

    assert outcome.status is ExecutionStatus.INCONCLUSIVE
    assert outcome.error_code == "data_limitation"
    assert "Tablo üretildi." in outcome.answer_tr
    assert "Çalışma tamamlanamadı" in outcome.answer_tr
    assert outcome.deliverable_statuses["d1"] == "verified"
    assert outcome.deliverable_statuses["d2"] == "pending"


def test_completion_gate_error_on_verification_failure() -> None:
    gate = CompletionGate()
    plan = _sample_plan()
    budget = AgentBudget()
    obs = [
        AgentObservation(
            step_index=1,
            action="lakehouse",
            thought_tr="Veri çek",
            goal_tr="Tablo oluştur",
            planned_step_id="s1",
            status=ExecutionStatus.OK,
        ),
        AgentObservation(
            step_index=2,
            action="compute",
            thought_tr="Hesapla",
            goal_tr="Bayrak hesapla",
            planned_step_id="s2",
            status=ExecutionStatus.ERROR,
            error_code="operator_value_mismatch",
        ),
    ]
    outcome = gate.evaluate(
        run_id="run_1",
        plan=plan,
        action="answer",
        observations=obs,
        claims=[],
        published_tables={},
        documents=[],
        budget=budget,
    )

    assert outcome.status is ExecutionStatus.ERROR
    assert outcome.error_code == "operator_value_mismatch"


def test_completion_gate_claim_and_warning_deduplication() -> None:
    gate = CompletionGate()
    plan = _sample_plan()
    budget = AgentBudget()
    claims = [
        VerifiedClaimRef(
            claim_id="c1",
            deliverable_id="d1",
            observation_step=1,
            artifact_id="art_1",
            artifact_version=1,
            evidence_ids=("ev_1",),
            answer_tr="Tablo üretildi.",
        ),
        VerifiedClaimRef(
            claim_id="c1",  # duplicate ID
            deliverable_id="d1",
            observation_step=1,
            artifact_id="art_1",
            artifact_version=1,
            evidence_ids=("ev_1",),
            answer_tr="Tablo üretildi.",
        ),
        VerifiedClaimRef(
            claim_id="c2",
            deliverable_id="d2",
            observation_step=2,
            artifact_id="art_2",
            artifact_version=1,
            evidence_ids=("ev_2",),
            answer_tr="Tablo üretildi.",  # duplicate text
        ),
    ]
    obs = [
        AgentObservation(
            step_index=1,
            action="lakehouse",
            thought_tr="Veri çek",
            goal_tr="Tablo oluştur",
            planned_step_id="s1",
            status=ExecutionStatus.OK,
            warnings_tr=("Uyarı A", "Uyarı B"),
        ),
        AgentObservation(
            step_index=2,
            action="compute",
            thought_tr="Hesapla",
            goal_tr="Bayrak hesapla",
            planned_step_id="s2",
            status=ExecutionStatus.OK,
            summary={"output_column": "flag_col"},
            warnings_tr=("Uyarı B", "Uyarı C"),  # "Uyarı B" is duplicate
        ),
    ]
    outcome = gate.evaluate(
        run_id="run_1",
        plan=plan,
        action="answer",
        observations=obs,
        claims=claims,
        published_tables={"tab": _make_art_ref("art_2")},
        documents=[],
        budget=budget,
    )

    # Claims deduplicated: only 1 unique claim remained
    assert len(outcome.verified_claims) == 1
    # Warnings deduplicated in order
    assert outcome.warnings_tr == ("Uyarı A", "Uyarı B", "Uyarı C")


def test_completion_gate_hides_warning_from_a_recovered_planned_step() -> None:
    """A repaired refusal stays in the transcript, not the successful answer."""

    gate = CompletionGate()
    plan = _sample_plan()
    observations = [
        AgentObservation(
            step_index=1,
            action="lakehouse",
            thought_tr="Veri çek",
            goal_tr="Tablo oluştur",
            planned_step_id="s1",
            satisfies=("d1",),
            status=ExecutionStatus.OK,
        ),
        AgentObservation(
            step_index=2,
            action="compute",
            thought_tr="İlk işlemi dene",
            goal_tr="Bayrak hesapla",
            planned_step_id="s2",
            satisfies=("d2",),
            status=ExecutionStatus.INVALID,
            error_code="measure_type_unsupported",
            warnings_tr=("Bu ölçü tipi bu işlemi desteklemiyor.",),
        ),
        AgentObservation(
            step_index=3,
            action="compute",
            thought_tr="Düzeltilmiş işlemi çalıştır",
            goal_tr="Bayrak hesapla",
            planned_step_id="s2",
            satisfies=("d2",),
            status=ExecutionStatus.OK,
            summary={"output_column": "flag_col"},
            warnings_tr=("Kalıcı analitik uyarı.",),
        ),
    ]
    claims = [
        VerifiedClaimRef(
            claim_id="c2",
            deliverable_id="d2",
            observation_step=3,
            artifact_id="art_2",
            artifact_version=1,
            evidence_ids=("ev_2",),
            answer_tr="Bayrak eklendi.",
        ),
    ]

    outcome = gate.evaluate(
        run_id="run_recovered",
        plan=plan,
        action="answer",
        observations=observations,
        claims=claims,
        published_tables={"tab": _make_art_ref("art_2")},
        documents=[],
        budget=AgentBudget(),
    )

    assert outcome.status is ExecutionStatus.OK
    assert outcome.warnings_tr == ("Kalıcı analitik uyarı.",)
    assert observations[1].warnings_tr == (
        "Bu ölçü tipi bu işlemi desteklemiyor.",
    )


def test_completion_gate_timeout_and_budget_exhaustion() -> None:
    gate = CompletionGate()
    plan = _sample_plan()
    budget = AgentBudget()

    # Timeout
    outcome_timeout = gate.evaluate(
        run_id="run_1",
        plan=plan,
        action="timeout",
        observations=[],
        claims=[],
        published_tables={},
        documents=[],
        budget=budget,
    )
    assert outcome_timeout.status is ExecutionStatus.INCONCLUSIVE
    assert outcome_timeout.error_code == "timeout"

    # Budget exhausted
    outcome_budget = gate.evaluate(
        run_id="run_1",
        plan=plan,
        action="budget_exhausted",
        observations=[],
        claims=[],
        published_tables={},
        documents=[],
        budget=budget,
    )
    assert outcome_budget.status is ExecutionStatus.INCONCLUSIVE
    assert outcome_budget.error_code == "budget_exhausted"


def test_completion_gate_stop_action() -> None:
    gate = CompletionGate()
    plan = _sample_plan()
    budget = AgentBudget()

    outcome = gate.evaluate(
        run_id="run_1",
        plan=plan,
        action="stop",
        observations=[],
        claims=[],
        published_tables={},
        documents=[],
        budget=budget,
        reason_code="clarification_needed",
    )
    assert outcome.status is ExecutionStatus.INCONCLUSIVE
    assert outcome.error_code == "clarification_needed"


def test_completion_gate_fails_when_output_column_missing() -> None:
    gate = CompletionGate()
    plan = _sample_plan()
    budget = AgentBudget()
    obs = [
        AgentObservation(
            step_index=1,
            action="lakehouse",
            thought_tr="Veri çek",
            goal_tr="Tablo oluştur",
            planned_step_id="s1",
            status=ExecutionStatus.OK,
        ),
        AgentObservation(
            step_index=2,
            action="compute",
            thought_tr="Hesapla",
            goal_tr="Bayrak hesapla",
            planned_step_id="s2",
            status=ExecutionStatus.OK,
            summary={"output_column": "wrong_col_name"},  # Does not match flag_col
        ),
    ]
    claims = [
        VerifiedClaimRef(
            claim_id="c1",
            deliverable_id="d1",
            observation_step=1,
            artifact_id="art_1",
            artifact_version=1,
            evidence_ids=("ev_1",),
            answer_tr="Tablo üretildi.",
        ),
        VerifiedClaimRef(
            claim_id="c2",
            deliverable_id="d2",
            observation_step=2,
            artifact_id="art_2",
            artifact_version=1,
            evidence_ids=("ev_2",),
            answer_tr="Bayrak eklendi.",
        ),
    ]
    outcome = gate.evaluate(
        run_id="run_1",
        plan=plan,
        action="answer",
        observations=obs,
        claims=claims,
        published_tables={"tab": _make_art_ref("art_2")},
        documents=[],
        budget=budget,
    )
    assert outcome.status is ExecutionStatus.INCONCLUSIVE
    assert outcome.deliverable_statuses["d2"] == "failed"
