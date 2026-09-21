"""Shared fixtures for the agentic loop's tests: a real tool runtime over a
temp artifact store, and the two real BDDK series the chain tests derive a
ratio from.
"""

from __future__ import annotations

from pathlib import Path

from peanottsmor.agent.contracts import (
    AgentAction,
    AnalysisAcceptance,
    AnalysisPlan,
    ColumnAcceptance,
    DeliverableSpec,
    EvidenceAcceptance,
    PlannedStep,
    PlanAgentAction,
    TableAcceptance,
    ToolAgentAction,
)
from peanottsmor.agent.runtime import ToolRuntime
from peanottsmor.catalog import load_catalog
from peanottsmor.evidence import ArtifactStore
from peanottsmor.web.fetch import SafeFetcher
from peanottsmor.web.search import SearchBackend, UnavailableSearchBackend

ROOT = Path(__file__).resolve().parents[2]

NPL = "bddk.nonperforming_loans.month_end"
TOTAL_CREDIT = "bddk.total_credit.month_end"
NPL_COL = "bddk_nonperforming_loans_month_end"
TOTAL_CREDIT_COL = "bddk_total_credit_month_end"
RATIO_COL = f"{NPL_COL}_share_of_{TOTAL_CREDIT_COL}"


def make_runtime(
    tmp_path: Path,
    *,
    search_backend: SearchBackend | None = None,
    fetcher: SafeFetcher | None = None,
) -> ToolRuntime:
    store = ArtifactStore(ROOT, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp")
    return ToolRuntime(
        repo_root=ROOT,
        artifact_store=store,
        catalog=load_catalog(ROOT),
        fetcher=fetcher or SafeFetcher(enabled=False),
        search_backend=search_backend or UnavailableSearchBackend(),
        ocr_engine=None,
        candidate_store=None,
    )



def make_catalogue_free_runtime(tmp_path: Path) -> ToolRuntime:
    """A runtime whose catalogue is empty, for paths that never read a series
    (conversational replies, refusals) and so must not depend on lakehouse state."""

    store = ArtifactStore(ROOT, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp")
    return ToolRuntime(
        repo_root=ROOT,
        artifact_store=store,
        catalog=(),
        fetcher=SafeFetcher(enabled=False),
        search_backend=UnavailableSearchBackend(),
        ocr_engine=None,
        candidate_store=None,
    )

def synthesize_plan_for_actions(actions: list[AgentAction]) -> PlanAgentAction | None:
    tool_actions = [a for a in actions if isinstance(a, ToolAgentAction)]
    if not tool_actions:
        return None

    deliverables: list[DeliverableSpec] = []
    seen_delivs: set[str] = set()
    steps: list[PlannedStep] = []

    for i, act in enumerate(tool_actions):
        step_id = act.planned_step_id
        for d_id in act.satisfies:
            if d_id not in seen_delivs:
                seen_delivs.add(d_id)
                if act.action == "lakehouse":
                    acc = TableAcceptance(min_row_count=1)
                elif act.action == "ingest_series":
                    from peanottsmor.agent.contracts import SummaryAcceptance

                    acc = SummaryAcceptance(metrics=("series_id", "row_count"))
                elif act.action == "compute":
                    col = act.arguments.get("column")
                    other = act.arguments.get("other_column")
                    op = act.arguments.get("operation")
                    out_col = act.arguments.get("output_column")
                    if not out_col:
                        if op == "ratio" and col and other:
                            out_col = f"{col}_share_of_{other}"
                        elif op == "pct_change" and col:
                            out_col = f"{col}_pct_change"
                        elif op == "delta" and col:
                            out_col = f"{col}_delta"
                        elif op == "rebase_index" and col:
                            out_col = f"{col}_rebased"
                        elif op == "deflate" and col:
                            out_col = f"{col}_deflated"
                        else:
                            out_col = "result"
                    acc = ColumnAcceptance(output_column=str(out_col))
                elif act.action in ("causality", "anomaly", "change_detection"):
                    acc = AnalysisAcceptance(analysis_type=act.action)
                elif act.action in ("catalog_search", "web_search", "web_url"):
                    acc = EvidenceAcceptance()
                else:
                    acc = TableAcceptance()
                deliverables.append(
                    DeliverableSpec(id=d_id, description_tr=f"{d_id} ciktisi", required=True, acceptance=acc)
                )

        dep = (tool_actions[i - 1].planned_step_id,) if i > 0 else ()
        steps.append(
            PlannedStep(
                id=step_id,
                tool=act.action,
                goal_tr=act.goal_tr,
                satisfies=act.satisfies,
                depends_on=dep,
            )
        )

    plan = AnalysisPlan(
        question_summary_tr="Test icin otomatik analiz plani",
        deliverables=tuple(deliverables),
        steps=tuple(steps),
    )
    return PlanAgentAction(thought_tr="Otomatik plan", goal_tr="Analiz plani", plan=plan)


class ScriptedPlanner:
    """Replays a fixed action list, then answers. Records what it was shown."""

    def __init__(
        self,
        actions: list[AgentAction],
        *,
        final: AgentAction | None = None,
        auto_plan: bool = True,
    ) -> None:
        self._actions = list(actions)
        self._final = final
        self.calls: list[dict[str, object]] = []

        if auto_plan and self._actions and not isinstance(self._actions[0], PlanAgentAction):
            synth_plan = synthesize_plan_for_actions(self._actions)
            if synth_plan is not None:
                self._actions.insert(0, synth_plan)

    def plan(self, **kwargs: object) -> AgentAction:
        self.calls.append(kwargs)
        if self._actions:
            return self._actions.pop(0)
        if self._final is not None:
            return self._final
        from peanottsmor.agent.contracts import AnswerAgentAction

        return AnswerAgentAction(thought_tr="Yeterli veri toplandi", goal_tr="Cevabi ver")
