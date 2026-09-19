"""The observe-and-repair loop: a wrong first attempt is not a dead run.

The planner is scripted to make the same mistake a small model plausibly
would -- naming a series by its catalog id instead of the table column that
id becomes -- see the resulting `invalid` observation, and retry with the
corrected argument on the next turn. Nothing in `loop.py`/`executor.py` is
retry-aware; the repair is entirely the planner reading its own transcript,
which is exactly the capability this whole package exists to prove.
"""

from __future__ import annotations

from pathlib import Path

from peanottsmor.agent.contracts import AgentAction, AgentBudget, ExecutionStatus, ToolAgentAction
from peanottsmor.agent.loop import run_agent

from support.agent import NPL, NPL_COL, TOTAL_CREDIT, TOTAL_CREDIT_COL, make_runtime


class RepairingPlanner:
    """Turn 1 names a series id that is not registered at all (a plausible
    small-model slip). Once it sees `series_not_registered` it retries with a
    real one, then derives a claim so the run has something to answer with.
    Asserts on its own transcript so a broken repair fails loudly here rather
    than surfacing only as a wrong final answer."""

    def __init__(self) -> None:
        self.calls = 0

    def plan(self, *, observations, **kwargs: object) -> AgentAction:
        self.calls += 1
        if self.calls == 1:
            return ToolAgentAction(
                action="lakehouse",
                thought_tr="Takipteki alacaklar serisini getiriyorum",
                goal_tr="Ham tablo",
                arguments={
                    "series_ids": ["takipteki_alacaklar"],  # not a registered id
                    "start_month": "2021-01",
                    "end_month": "2021-12",
                },
            )
        if self.calls == 2:
            assert observations[-1].status is ExecutionStatus.INVALID
            assert observations[-1].error_code == "series_not_registered"
            return ToolAgentAction(
                action="lakehouse",
                thought_tr="Kayıtlı gerçek seri id'siyle tekrar deniyorum",
                goal_tr="Ham tablo",
                arguments={
                    "series_ids": [NPL, TOTAL_CREDIT],
                    "start_month": "2021-01",
                    "end_month": "2021-12",
                },
            )
        if self.calls == 3:
            assert observations[-1].status is ExecutionStatus.OK
            return ToolAgentAction(
                action="compute",
                thought_tr="Oranı hesaplıyorum",
                goal_tr="Oran sütunu",
                arguments={"operation": "ratio", "column": NPL_COL, "other_column": TOTAL_CREDIT_COL},
            )
        assert observations[-1].status is ExecutionStatus.OK
        from peanottsmor.agent.contracts import AnswerAgentAction

        return AnswerAgentAction(thought_tr="Oran hesaplandı, cevap veriyorum", goal_tr="Cevap")


def test_a_repaired_series_id_completes_the_run(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path)
    planner = RepairingPlanner()

    result = run_agent(
        "Takipteki alacaklar hangi seride?", planner=planner, runtime=runtime, budget=AgentBudget()
    )

    assert [obs.status for obs in result.transcript] == [
        ExecutionStatus.INVALID,
        ExecutionStatus.OK,
        ExecutionStatus.OK,
    ]
    assert [obs.action for obs in result.transcript] == ["lakehouse", "lakehouse", "compute"]
    assert result.transcript[0].error_code == "series_not_registered"
    assert result.answer.status is ExecutionStatus.OK
    table_refs = [a for a in result.answer.artifacts if a.kind == "table"]
    assert len(table_refs) == 1
    assert NPL_COL in result.answer.answer_tr or TOTAL_CREDIT_COL in result.answer.answer_tr
