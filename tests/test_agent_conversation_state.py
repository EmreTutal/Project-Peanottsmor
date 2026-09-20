"""`advance_conversation_state`: two different claims, two different gates.

Handing a table to a follow-up question ("this table is intact") and
recording a plan's deliverables as done ("this question is fully answered")
are not the same claim, and used to share one gate (`status is OK`). A
budget-exhausted or partially-verified run could still have published a
table from its earlier, independently verified steps; `Acilis_Konusmasi.md`
wants a follow-up question able to keep working on that table regardless of
whether the prior turn's own question was left incomplete.
"""

from __future__ import annotations

from peanottsmor.agent.contracts import (
    AgentConversationState,
    AnalysisPlan,
    ColumnAcceptance,
    DeliverableSpec,
    PlannedStep,
    TableAcceptance,
)
from peanottsmor.agent.loop import AgentRunResult, advance_conversation_state
from peanottsmor.contracts import ActiveArtifactRef, AnswerResponse, ArtifactRef, ExecutionStatus


def _table_ref(artifact_id: str = "art_1", version: int = 1) -> ArtifactRef:
    return ArtifactRef(
        artifact_id=artifact_id,
        version=version,
        kind="table",
        relative_path=f"data/artifacts/{artifact_id}/v{version:04d}/table.parquet",
        media_type="application/vnd.apache.parquet",
        sha256="0" * 64,
    )


def _plan() -> AnalysisPlan:
    return AnalysisPlan(
        question_summary_tr="Test",
        deliverables=(
            DeliverableSpec(
                id="tablo", description_tr="Tablo", required=True,
                acceptance=TableAcceptance(min_row_count=1),
            ),
            DeliverableSpec(
                id="degisim", description_tr="Değişim", required=True,
                acceptance=ColumnAcceptance(output_column="x_delta"),
            ),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", goal_tr="g1", satisfies=("tablo",)),
            PlannedStep(id="s2", tool="compute", goal_tr="g2", satisfies=("degisim",), depends_on=("s1",)),
        ),
    )


def _state() -> AgentConversationState:
    return AgentConversationState(conversation_id="conv_1", revision=1)


def _result(status: ExecutionStatus, artifacts: list[ArtifactRef]) -> AgentRunResult:
    return AgentRunResult(
        answer=AnswerResponse(run_id="run_1", status=status, answer_tr="cevap", artifacts=artifacts),
        transcript=(),
    )


def test_ok_run_advances_the_table_and_records_deliverables() -> None:
    state = advance_conversation_state(_state(), _result(ExecutionStatus.OK, [_table_ref()]), _plan())

    assert state.active_artifact is not None
    assert state.active_artifact.artifact_id == "art_1"
    assert {d.deliverable_id for d in state.completed_deliverables} == {"tablo", "degisim"}
    assert state.last_successful_run_id == "run_1"
    assert state.revision == 2


def test_inconclusive_run_advances_the_table_but_not_the_deliverables() -> None:
    """The fix: a table published by earlier, successful steps is still
    handed off even though the run itself did not finish `OK`."""

    state = advance_conversation_state(
        _state(), _result(ExecutionStatus.INCONCLUSIVE, [_table_ref()]), _plan()
    )

    assert state.active_artifact is not None
    assert state.active_artifact.artifact_id == "art_1"
    assert state.completed_deliverables == ()
    # Not a genuine success -- the prior successful run id is preserved, not overwritten.
    assert state.last_successful_run_id is None
    assert state.revision == 2


def test_error_run_keeps_the_prior_table_and_run_id() -> None:
    """`ERROR` means a verification/lineage check failed -- nothing this run
    published is trustworthy, published or not."""

    prior = AgentConversationState(
        conversation_id="conv_1",
        revision=1,
        active_artifact=ActiveArtifactRef(artifact_id="art_old", version=3),
        last_successful_run_id="run_old",
    )

    state = advance_conversation_state(
        prior, _result(ExecutionStatus.ERROR, [_table_ref(artifact_id="art_new")]), _plan()
    )

    assert state is prior
