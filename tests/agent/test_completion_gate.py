import pytest
from peanottsmor.agent.completion import CompletionGate, CompletionGateOutcome
from peanottsmor.agent.refusal import EXPLANATIONS
from peanottsmor.agent.contracts import (
    AgentBudget,
    AgentObservation,
    AnalysisPlan,
    DeliverableSpec,
    PlannedStep,
    VerifiedClaimRef,
)
from peanottsmor.contracts import ExecutionStatus


def _sample_plan() -> AnalysisPlan:
    return AnalysisPlan(
        question_summary_tr="Test sorusu",
        deliverables=(
            DeliverableSpec(
                id="d1",
                description_tr="Tablo",
                required=True, kind="table"),
            DeliverableSpec(
                id="d2",
                description_tr="Bayrak",
                required=True, kind="table"),
        ),
        steps=(
            PlannedStep(
                id="s1",
                tool="lakehouse",
                purpose_tr="Tablo oluştur",
                outputs_for=("d1",)),
            PlannedStep(
                id="s2",
                tool="compute",
                purpose_tr="Bayrak hesapla",
                outputs_for=("d2",)),
        ),
    )


def test_verified_inconclusive_analysis_is_a_completed_null_finding() -> None:
    plan = AnalysisPlan(
        question_summary_tr="Aykırı değer var mı?",
        deliverables=(
            DeliverableSpec(
                id="analysis",
                description_tr="Aykırı değer taraması",
                required=True,
                kind="analysis",
            ),
        ),
        steps=(
            PlannedStep(
                id="s1",
                tool="anomaly",
                purpose_tr="Aykırı değer tara",
                outputs_for=("analysis",),
            ),
        ),
    )
    observation = AgentObservation(
        step_index=1,
        action="anomaly",
        thought_tr="Tarama yapıldı",
        goal_tr="Aykırı değerleri bul",
        status=ExecutionStatus.INCONCLUSIVE,
        artifact_ids=("artifact_analysis",),
        verified_answer_tr="103 gözlem incelendi; eşikte aykırı dönem bulunamadı.",
        planned_step_id="s1",
        outputs_for=("analysis",),
    )
    claim = VerifiedClaimRef(
        claim_id="claim_analysis",
        deliverable_id="analysis",
        observation_step=1,
        artifact_id="artifact_analysis",
        artifact_version=1,
        evidence_ids=("evidence_analysis",),
        answer_tr=observation.verified_answer_tr,
    )

    outcome = CompletionGate().evaluate(
        run_id="run_null_finding",
        plan=plan,
        action="answer",
        observations=[observation],
        claims=[claim],
        budget=AgentBudget(),
    )

    assert outcome.status is ExecutionStatus.OK
    assert outcome.deliverable_statuses == {"analysis": "verified"}
    assert "aykırı dönem bulunamadı" in outcome.answer_tr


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
            artifact_ids=("art_1",),
            warnings_tr=("Uyarı 1",),
        ),
        AgentObservation(
            step_index=2,
            action="compute",
            thought_tr="Hesapla",
            goal_tr="Bayrak hesapla",
            planned_step_id="s2",
            status=ExecutionStatus.OK,
            artifact_ids=("art_2",),
            warnings_tr=("Uyarı 2",),
        ),
    ]
    outcome = gate.evaluate(
        run_id="run_1",
        plan=plan,
        action="answer",
        observations=obs,
        claims=claims,
        budget=budget,
    )

    assert outcome.status is ExecutionStatus.OK
    assert outcome.error_code is None
    # Composed in the plan's own deliverable order (d1, d2), not numbered --
    # see `agent/answer_composition.py`.
    assert "Tablo üretildi." in outcome.answer_tr
    assert "Bayrak eklendi." in outcome.answer_tr
    assert outcome.answer_tr.index("Tablo üretildi.") < outcome.answer_tr.index("Bayrak eklendi.")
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
            artifact_ids=("art_1",),
        ),
    ]
    outcome = gate.evaluate(
        run_id="run_1",
        plan=plan,
        action="answer",
        observations=obs,
        claims=claims,
        budget=budget,
    )

    assert outcome.status is ExecutionStatus.INCONCLUSIVE
    # d2's step never ran -- the deliverable is not missing data, it is
    # simply not attempted yet, which `deliverable_pending` says and
    # `data_limitation` ("the data I'd need is missing") would misstate.
    assert outcome.error_code == "deliverable_pending"
    assert "Tablo üretildi." in outcome.answer_tr
    assert "Çalışma tamamlanamadı" in outcome.answer_tr
    assert outcome.deliverable_statuses["d1"] == "verified"
    assert outcome.deliverable_statuses["d2"] == "pending"


def test_completion_gate_does_not_return_ok_with_empty_evidence_only_answer() -> None:
    plan = AnalysisPlan(
        question_summary_tr="Belgedeki sayı nedir?",
        deliverables=(
            DeliverableSpec(
                id="source",
                description_tr="Kaynak belge",
                required=True,
                kind="evidence",
            ),
        ),
        steps=(
            PlannedStep(
                id="s1",
                tool="web_url",
                purpose_tr="Belgeyi aç",
                outputs_for=("source",),
            ),
        ),
    )
    observation = AgentObservation(
        step_index=1,
        action="web_url",
        thought_tr="Belge bulundu",
        goal_tr="Kaynağı doğrula",
        status=ExecutionStatus.OK,
        artifact_ids=("source_artifact",),
        planned_step_id="s1",
        outputs_for=("source",),
    )

    outcome = CompletionGate().evaluate(
        run_id="run_empty_evidence_answer",
        plan=plan,
        action="answer",
        observations=[observation],
        claims=[],
        budget=AgentBudget(),
    )

    assert outcome.status is ExecutionStatus.INCONCLUSIVE
    assert outcome.error_code == "deliverable_not_verified"
    assert outcome.answer_tr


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
            artifact_ids=("art_1",),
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
            artifact_ids=("art_1",),
            warnings_tr=("Uyarı A", "Uyarı B"),
        ),
        AgentObservation(
            step_index=2,
            action="compute",
            thought_tr="Hesapla",
            goal_tr="Bayrak hesapla",
            planned_step_id="s2",
            status=ExecutionStatus.OK,
            artifact_ids=("art_2",),
            warnings_tr=("Uyarı B", "Uyarı C"),  # "Uyarı B" is duplicate
        ),
    ]
    outcome = gate.evaluate(
        run_id="run_1",
        plan=plan,
        action="answer",
        observations=obs,
        claims=claims,
        budget=budget,
    )

    # Claims deduplicated: only 1 unique claim remained
    assert len(outcome.verified_claims) == 1
    # Warnings deduplicated in order
    assert outcome.warnings_tr == ("Uyarı A", "Uyarı B", "Uyarı C")


def test_completion_gate_never_forwards_a_raw_refusal_message_unrecovered() -> None:
    """`tools/boundary.py` writes a refused library's own exception text --
    internal operator and column names included -- into `warnings_tr` for the
    model to act on, not for the person asking. When that refusal is never
    retried, the final answer must show `explain_refusal`'s fixed sentence,
    never the raw message."""

    gate = CompletionGate()
    plan = _sample_plan()
    raw_message = (
        "'pct_change' operatörü 'rate' ölçü tipindeki 'evds_housing_loan_rate' "
        "kolonuna uygulanamaz; kabul edilen tipler: flow, index, stock"
    )
    observations = [
        AgentObservation(
            step_index=1,
            action="lakehouse",
            thought_tr="Veri çek",
            goal_tr="Tablo oluştur",
            planned_step_id="s1",
            outputs_for=("d1",),
            status=ExecutionStatus.OK,
            artifact_ids=("art_1",),
        ),
        AgentObservation(
            step_index=2,
            action="compute",
            thought_tr="Yüzde değişim dene",
            goal_tr="Bayrak hesapla",
            planned_step_id="s2",
            outputs_for=("d2",),
            status=ExecutionStatus.INVALID,
            error_code="measure_type_unsupported",
            warnings_tr=(raw_message,),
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
    ]

    outcome = gate.evaluate(
        run_id="run_leak",
        plan=plan,
        action="answer",
        observations=observations,
        claims=claims,
        budget=AgentBudget(),
    )

    assert raw_message not in outcome.warnings_tr
    assert "evds_housing_loan_rate" not in " ".join(outcome.warnings_tr)
    assert EXPLANATIONS["measure_type_unsupported"] in outcome.warnings_tr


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
            outputs_for=("d1",),
            status=ExecutionStatus.OK,
            artifact_ids=("art_1",),
        ),
        AgentObservation(
            step_index=2,
            action="compute",
            thought_tr="İlk işlemi dene",
            goal_tr="Bayrak hesapla",
            planned_step_id="s2",
            outputs_for=("d2",),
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
            outputs_for=("d2",),
            status=ExecutionStatus.OK,
            artifact_ids=("art_2",),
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
        budget=AgentBudget(),
    )

    assert outcome.status is ExecutionStatus.OK
    assert outcome.warnings_tr == ("Kalıcı analitik uyarı.",)
    assert observations[1].warnings_tr == (
        "Bu ölçü tipi bu işlemi desteklemiyor.",
    )



def test_completion_gate_hides_an_unreadable_planner_reply_the_next_turn_repaired() -> None:
    """A parse failure followed by a valid, verified turn is not a live warning."""

    gate = CompletionGate()
    plan = _sample_plan()
    observations = [
        AgentObservation(
            step_index=1, action="lakehouse", thought_tr="Veri çek", goal_tr="Tablo",
            planned_step_id="s1", outputs_for=("d1",), status=ExecutionStatus.OK,
            artifact_ids=("art_1",),
        ),
        AgentObservation(
            step_index=2, action="compute", thought_tr="Hesapla", goal_tr="Bayrak",
            planned_step_id="s2", outputs_for=("d2",), status=ExecutionStatus.OK,
            artifact_ids=("art_2",),
        ),
        AgentObservation(
            step_index=3, action="parse_error", thought_tr="", goal_tr="",
            status=ExecutionStatus.INVALID, error_code="action_invalid",
            warnings_tr=("Agent action is not valid JSON",),
        ),
        AgentObservation(
            step_index=4, action="answer", thought_tr="Bitti", goal_tr="Cevapla",
            status=ExecutionStatus.OK,
        ),
    ]
    claims = [
        VerifiedClaimRef(
            claim_id="c2", deliverable_id="d2", observation_step=2, artifact_id="art_2",
            artifact_version=1, evidence_ids=("ev_2",), answer_tr="Bayrak eklendi.",
        ),
    ]

    outcome = gate.evaluate(
        run_id="run_parse_recovered", plan=plan, action="answer",
        observations=observations, claims=claims, budget=AgentBudget(),
    )

    assert outcome.status is ExecutionStatus.OK
    assert outcome.warnings_tr == ()
    assert "okunabilir" not in outcome.answer_tr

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
        budget=budget,
        reason_code="clarification_needed",
    )
    assert outcome.status is ExecutionStatus.INCONCLUSIVE
    assert outcome.error_code == "clarification_needed"


def test_completion_gate_fails_when_step_ran_ok_but_produced_no_artifact() -> None:
    """A `compute` step that reports `OK` but never actually publishes an
    artifact (no `artifact_ids`) must not verify the table deliverable bound
    to it -- there is no acceptance field left to check the column name
    against, so the real produced artifact is the only signal left
    (`deliverables.py`)."""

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
            artifact_ids=("art_1",),
        ),
        AgentObservation(
            step_index=2,
            action="compute",
            thought_tr="Hesapla",
            goal_tr="Bayrak hesapla",
            planned_step_id="s2",
            status=ExecutionStatus.OK,
            # No artifact_ids: nothing was actually published for d2.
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
    ]
    outcome = gate.evaluate(
        run_id="run_1",
        plan=plan,
        action="answer",
        observations=obs,
        claims=claims,
        budget=budget,
    )
    assert outcome.status is ExecutionStatus.INCONCLUSIVE
    assert outcome.deliverable_statuses["d2"] == "failed"


def test_completion_gate_other_deliverables_artifact_does_not_satisfy_this_one() -> None:
    """d1's own real table must not stand in for d2 just because a table
    exists somewhere in the run -- each deliverable is judged from its own
    bound step only (Goal_Uygulama_Plani.md P01 item 4)."""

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
            artifact_ids=("art_1",),
        ),
        AgentObservation(
            step_index=2,
            action="compute",
            thought_tr="Hesapla",
            goal_tr="Bayrak hesapla",
            planned_step_id="s2",
            status=ExecutionStatus.INVALID,
            error_code="arguments_invalid",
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
    ]
    outcome = gate.evaluate(
        run_id="run_1",
        plan=plan,
        action="answer",
        observations=obs,
        claims=claims,
        budget=budget,
    )
    assert outcome.deliverable_statuses["d1"] == "verified"
    assert outcome.deliverable_statuses["d2"] == "failed"
    assert outcome.status is ExecutionStatus.INCONCLUSIVE


def test_a_stop_after_a_replanned_run_explains_itself_once_and_truthfully() -> None:
    """Live run (2026-09-23, "benzin fiyatı"): the first plan was refused and
    replaced, search was unavailable, the model stopped with no_matching_data.
    The answer said "no data" twice and that no step had run because the plan
    failed its rules -- although the second plan passed and steps did run."""

    def obs(index: int, action: str, status: ExecutionStatus, code: str | None = None) -> AgentObservation:
        return AgentObservation(
            step_index=index,
            action=action,
            thought_tr="t",
            goal_tr="g",
            status=status,
            error_code=code,
            planned_step_id="s1" if action in ("catalog", "web_search") else None,
        )

    observations = [
        obs(1, "plan", ExecutionStatus.INVALID, "plan_invalid"),
        obs(2, "plan", ExecutionStatus.OK),
        obs(3, "catalog", ExecutionStatus.OK),
        obs(4, "revise_plan", ExecutionStatus.OK),
        obs(5, "web_search", ExecutionStatus.INVALID, "search_backend_unavailable"),
    ]

    outcome = CompletionGate().evaluate(
        run_id="run_1",
        plan=_sample_plan(),
        action="stop",
        observations=observations,
        claims=[],
        budget=AgentBudget(),
        reason_code="no_matching_data",
    )

    shown = [outcome.answer_tr, *outcome.warnings_tr]
    assert outcome.error_code == "no_matching_data"
    assert EXPLANATIONS["plan_invalid"] not in shown
    assert sum(EXPLANATIONS["no_matching_data"] in text for text in shown) == 1
    assert EXPLANATIONS["search_backend_unavailable"] in outcome.warnings_tr
