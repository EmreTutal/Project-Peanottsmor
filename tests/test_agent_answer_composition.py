"""`compose_answer_tr`: the plan's own deliverable order plus a table-scope
fact, built only from what earlier steps already verified.

The function does no arithmetic of its own -- every string it emits is either
a fixed template filled from an `AgentObservation.summary` an `OK` tool step
already produced, or a `VerifiedClaimRef.answer_tr` some earlier claim
renderer already built from independently verified values. These tests pin
the two things that are actually this module's job: the order material
appears in, and that no verified sentence is ever dropped.
"""

from __future__ import annotations

from peanottsmor.agent.answer_composition import compose_answer_tr
from peanottsmor.agent.contracts import (
    AgentObservation,
    AnalysisPlan,
    ColumnAcceptance,
    DeliverableSpec,
    ExecutionStatus,
    FlagAcceptance,
    PlannedStep,
    TableAcceptance,
    VerifiedClaimRef,
)
from peanottsmor.analytics.operators.conditional_flag import (
    ColumnOperand,
    ComparisonPredicate,
    LiteralOperand,
)


def _lakehouse_obs(**overrides: object) -> AgentObservation:
    fields: dict[str, object] = dict(
        step_index=1,
        action="lakehouse",
        thought_tr="Veri çek",
        goal_tr="Tablo oluştur",
        planned_step_id="s1",
        status=ExecutionStatus.OK,
        summary={
            "row_count": 60,
            "series_count": 2,
            "start_period": "2021-01",
            "end_period": "2025-12",
        },
    )
    fields.update(overrides)
    return AgentObservation(**fields)


def _plan() -> AnalysisPlan:
    return AnalysisPlan(
        question_summary_tr="Test sorusu",
        deliverables=(
            DeliverableSpec(
                id="tablo", description_tr="Tablo", required=True,
                acceptance=TableAcceptance(min_row_count=1),
            ),
            DeliverableSpec(
                id="degisim", description_tr="Değişim", required=True,
                acceptance=ColumnAcceptance(output_column="x_delta"),
            ),
            DeliverableSpec(
                id="isaret", description_tr="İşaret", required=True,
                acceptance=FlagAcceptance(
                    kind="flag",
                    output_column="flag_col",
                    predicate=ComparisonPredicate(
                        kind="comparison", op="lt",
                        left=ColumnOperand(kind="column", name="x_delta"),
                        right=LiteralOperand(kind="literal", value=0.0),
                    ),
                ),
            ),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", goal_tr="g1", satisfies=("tablo",)),
            PlannedStep(id="s2", tool="compute", goal_tr="g2", satisfies=("degisim",), depends_on=("s1",)),
            PlannedStep(id="s3", tool="compute", goal_tr="g3", satisfies=("isaret",), depends_on=("s2",)),
        ),
    )


def _claim(deliverable_id: str, text: str, step: int) -> VerifiedClaimRef:
    return VerifiedClaimRef(
        claim_id=f"claim_{deliverable_id}",
        deliverable_id=deliverable_id,
        observation_step=step,
        artifact_id="art_1",
        artifact_version=1,
        evidence_ids=("ev_1",),
        answer_tr=text,
    )


def test_answer_opens_with_the_table_scope_sentence() -> None:
    text = compose_answer_tr(_plan(), [_lakehouse_obs()], ())

    assert text == "2021-01–2025-12 arası 60 aylık satır tek tabloda toplandı (2 seri)."


def test_answer_orders_claims_by_plan_declaration_not_arrival() -> None:
    """The flag deliverable's claim is recorded first (as if computed out of
    plan order by a revision) but must still read after the change claim,
    because the plan itself lists `degisim` before `isaret`."""

    claims = (
        _claim("isaret", "Koşul 4 ayda sağlandı.", step=2),
        _claim("degisim", "x_delta sütunu eklendi.", step=3),
    )
    text = compose_answer_tr(_plan(), [_lakehouse_obs()], claims)
    lines = text.splitlines()

    assert lines == [
        "2021-01–2025-12 arası 60 aylık satır tek tabloda toplandı (2 seri).",
        "x_delta sütunu eklendi.",
        "Koşul 4 ayda sağlandı.",
    ]


def test_answer_omits_table_scope_when_no_step_reports_it() -> None:
    obs = AgentObservation(
        step_index=1, action="compute", thought_tr="t", goal_tr="g",
        planned_step_id="s2", status=ExecutionStatus.OK,
    )
    claims = (_claim("degisim", "x_delta sütunu eklendi.", step=1),)

    text = compose_answer_tr(_plan(), [obs], claims)

    assert text == "x_delta sütunu eklendi."


def test_answer_never_drops_a_claim_for_a_deliverable_outside_the_plan() -> None:
    """Defensive: a claim referencing an id the current plan does not list
    (should not happen, but never silently discard verified material)."""

    claims = (_claim("orphan", "Yetim ama doğrulanmış cümle.", step=1),)

    text = compose_answer_tr(_plan(), [], claims)

    assert text == "Yetim ama doğrulanmış cümle."


def test_answer_deduplicates_identical_claim_text() -> None:
    claims = (
        _claim("degisim", "Aynı cümle.", step=1),
        _claim("isaret", "Aynı cümle.", step=2),
    )

    text = compose_answer_tr(_plan(), [], claims)

    assert text == "Aynı cümle."


def test_answer_with_no_plan_falls_back_to_claim_order() -> None:
    claims = (
        _claim("d1", "Birinci.", step=1),
        _claim("d2", "İkinci.", step=2),
    )

    text = compose_answer_tr(None, [], claims)

    assert text == "Birinci.\nİkinci."


def test_answer_with_nothing_verified_is_empty() -> None:
    assert compose_answer_tr(_plan(), [], ()) == ""
