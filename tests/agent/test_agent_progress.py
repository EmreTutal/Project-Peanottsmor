"""Progress events: full action coverage, and thought_tr riding along.

`render_progress_block` itself needs a real Streamlit container and is
exercised manually (see the plan's end-to-end section); what is tested here is
the part that can regress silently -- a new `AgentActionName` added without a
label, or a step's own reasoning failing to reach the line the user reads.
"""

from __future__ import annotations

from pathlib import Path
from typing import get_args

from peanottsmor.agent.contracts import (
    AgentBudget,
    AgentProgressEvent,
    ExecutionStatus,
    ObservationActionName,
    ToolAgentAction,
)
from peanottsmor.agent.loop import run_agent
from peanottsmor.ui.agent_progress import (
    ACTION_LABELS_TR,
    PLANNING_LABEL_TR,
    render_progress_block,
    status_label,
    step_line_tr,
)

from tests.support.agent import NPL, TOTAL_CREDIT, ScriptedPlanner, make_runtime


def test_every_action_name_has_a_label() -> None:
    # `ObservationActionName` is `AgentActionName | Literal["parse_error"]`;
    # `get_args` on that union returns the two `Literal` objects themselves,
    # not flattened strings, so the second side is unpacked by hand.
    expected = set(get_args(get_args(ObservationActionName)[0])) | set(
        get_args(get_args(ObservationActionName)[1])
    )
    assert set(ACTION_LABELS_TR) == expected
    assert "parse_error" in ACTION_LABELS_TR


def test_planning_stage_labels_as_thinking() -> None:
    # The turn number rides along so a run stuck on turn 5 reads differently
    # from one just starting -- measured live: several minutes on the same
    # unchanging "Düşünüyor..." label looked identical whether the run was on
    # its first turn or its last.
    event = AgentProgressEvent(step_index=1, stage="planning")
    assert status_label(event) == f"{PLANNING_LABEL_TR} (1. tur)"
    assert status_label(event).startswith(PLANNING_LABEL_TR)

    later = AgentProgressEvent(step_index=4, stage="planning")
    assert status_label(later) == f"{PLANNING_LABEL_TR} (4. tur)"


def test_step_line_is_none_until_the_action_has_a_status() -> None:
    in_flight = AgentProgressEvent(
        step_index=1, stage="acting", action="lakehouse", thought_tr="t", goal_tr="g"
    )
    assert step_line_tr(in_flight) is None

    finished = in_flight.model_copy(update={"status": ExecutionStatus.OK, "detail_tr": "2 seri"})
    line = step_line_tr(finished)
    assert line is not None
    assert line.startswith("1 ✅")
    assert "2 seri" in line


def test_run_emits_planning_then_acting_for_every_step_and_a_final_done(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    actions = [
        ToolAgentAction(
            action="lakehouse",
            thought_tr="İki seriyi getiriyorum",
            goal_tr="Ham tablo",
            planned_step_id="step_lakehouse",
            outputs_for=("ham_tablo",),
            arguments={"series_ids": [NPL, TOTAL_CREDIT], "start_month": "2021-01", "end_month": "2021-06"},
        ),
    ]
    events: list[AgentProgressEvent] = []
    run_agent(
        "ilerleme testi",
        planner=ScriptedPlanner(actions),
        runtime=runtime,
        budget=AgentBudget(),
        on_progress=events.append,
    )

    stages = [(event.step_index, event.stage, event.action) for event in events]
    # Step 1: planning -> acting plan
    assert stages[0] == (1, "planning", None)
    assert stages[1] == (1, "acting", "plan")
    # Step 2: planning -> acting lakehouse (in-flight, then finished)
    assert stages[2] == (2, "planning", None)
    assert stages[3] == (2, "acting", "lakehouse")
    assert stages[4] == (2, "acting", "lakehouse")
    assert events[4].status is ExecutionStatus.OK
    # Step 3: planning -> acting answer -> closing done
    assert stages[5] == (3, "planning", None)
    assert stages[6] == (3, "acting", "answer")
    assert stages[-1][1] == "done"
    # The model's own reasoning for the step reached the progress stream.
    assert any(event.thought_tr == "İki seriyi getiriyorum" for event in events)


def test_a_rejected_turn_still_emits_a_status_filled_event(tmp_path: Path) -> None:
    """A turn that only `continue`s -- here, a tool call offered before any
    plan exists -- must still reach the live status block. Measured live on
    2026-09-20: turns like this one emitted nothing at all, so the UI showed
    only the planning label for several minutes while real (if rejected)
    turns were happening underneath it."""

    runtime = make_runtime(tmp_path)
    not_a_plan = ToolAgentAction(
        action="lakehouse",
        thought_tr="Plansız doğrudan veri çekmeyi deniyorum",
        goal_tr="Ham tablo",
        planned_step_id="s1",
        outputs_for=("d1",),
        arguments={"series_ids": [NPL], "start_month": "2021-01", "end_month": "2021-02"},
    )
    events: list[AgentProgressEvent] = []
    run_agent(
        "plansız test",
        planner=ScriptedPlanner([not_a_plan], auto_plan=False),
        runtime=runtime,
        budget=AgentBudget(),
        on_progress=events.append,
    )

    rejected = [e for e in events if e.stage == "acting" and e.status is not None][0]
    assert rejected.status is ExecutionStatus.INVALID
    assert rejected.detail_tr is not None and "plan" in rejected.detail_tr.lower()


def test_every_terminal_path_ends_on_a_done_event_with_a_status(tmp_path: Path) -> None:
    """`run_agent` has many return sites (`loop.py`'s `finish()` call sites);
    every one of them must close the live status block. Measured live: a run
    that ended on a budget/gate check rather than `answer`/`stop` left the
    block spinning forever even though `AnswerResponse` had already been
    produced. Here `max_agent_steps=1` ends the run on the budget check right
    after the first (plan) turn, never reaching a second planner call."""

    runtime = make_runtime(tmp_path)
    lakehouse = ToolAgentAction(
        action="lakehouse",
        thought_tr="Veri çekiyorum",
        goal_tr="Ham tablo",
        planned_step_id="s1",
        outputs_for=("d1",),
        arguments={"series_ids": [NPL], "start_month": "2021-01", "end_month": "2021-02"},
    )
    events: list[AgentProgressEvent] = []
    result = run_agent(
        "bütçe testi",
        planner=ScriptedPlanner([lakehouse]),
        runtime=runtime,
        budget=AgentBudget(max_agent_steps=1),
        on_progress=events.append,
    )

    assert result.answer.status is not ExecutionStatus.OK
    assert events[-1].stage == "done"
    assert events[-1].status == result.answer.status


def test_render_progress_block_marks_error_state_when_run_did_not_finish_ok() -> None:
    """The status block's own `state` -- not just its label -- must reflect a
    non-OK outcome, or a failed run still looks finished-and-fine in the UI."""

    class _FakeContainer:
        def __init__(self) -> None:
            self.states: list[str] = []
            self.labels: list[str] = []

        def update(self, *, label: str | None = None, state: str | None = None) -> None:
            if label is not None:
                self.labels.append(label)
            if state is not None:
                self.states.append(state)

        def write(self, *_args: object) -> None:
            pass

        def caption(self, *_args: object) -> None:
            pass

    container = _FakeContainer()
    render_progress_block(
        None,
        container,
        AgentProgressEvent(step_index=3, stage="done", status=ExecutionStatus.ERROR),
    )
    assert container.states[-1] == "error"


def test_inconclusive_run_closes_without_the_error_state_but_says_so() -> None:
    """Declining to report an unverifiable number is a deliberate outcome, not
    a fault: it must not paint the block red like a crash, yet its label must
    still say it was not a full answer."""

    class _FakeContainer:
        def __init__(self) -> None:
            self.states: list[str] = []
            self.labels: list[str] = []

        def update(self, *, label: str | None = None, state: str | None = None) -> None:
            if label is not None:
                self.labels.append(label)
            if state is not None:
                self.states.append(state)

        def write(self, *_args: object) -> None:
            pass

        def caption(self, *_args: object) -> None:
            pass

    container = _FakeContainer()
    render_progress_block(
        None,
        container,
        AgentProgressEvent(step_index=3, stage="done", status=ExecutionStatus.INCONCLUSIVE),
    )
    assert container.states[-1] == "complete"
    assert container.labels[-1] == "Tam cevap üretilemedi"


def test_waiting_run_closes_progress_as_an_approval_pause() -> None:
    class _FakeContainer:
        def __init__(self) -> None:
            self.states: list[str] = []
            self.labels: list[str] = []

        def update(self, *, label: str | None = None, state: str | None = None) -> None:
            if label is not None:
                self.labels.append(label)
            if state is not None:
                self.states.append(state)

        def write(self, *_args: object) -> None:
            pass

        def caption(self, *_args: object) -> None:
            pass

    container = _FakeContainer()
    event = AgentProgressEvent(
        step_index=2,
        stage="done",
        status=ExecutionStatus.WAITING,
    )
    render_progress_block(None, container, event)

    assert status_label(event) == "Onay bekliyor"
    assert container.states[-1] == "complete"

    container_ok = _FakeContainer()
    render_progress_block(
        None,
        container_ok,
        AgentProgressEvent(step_index=3, stage="done", status=ExecutionStatus.OK),
    )
    assert container_ok.states[-1] == "complete"
