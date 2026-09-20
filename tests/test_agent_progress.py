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
    AgentActionName,
    AgentBudget,
    AgentProgressEvent,
    ExecutionStatus,
    ToolAgentAction,
)
from peanottsmor.agent.loop import run_agent
from peanottsmor.ui.agent_progress import ACTION_LABELS_TR, PLANNING_LABEL_TR, status_label, step_line_tr

from support.agent import NPL, TOTAL_CREDIT, ScriptedPlanner, make_runtime


def test_every_action_name_has_a_label() -> None:
    assert set(ACTION_LABELS_TR) == set(get_args(AgentActionName))


def test_planning_stage_labels_as_thinking() -> None:
    event = AgentProgressEvent(step_index=1, stage="planning")
    assert status_label(event) == PLANNING_LABEL_TR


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
            satisfies=("ham_tablo",),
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
