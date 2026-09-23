"""Shared fixtures for the agentic loop's tests: a real tool runtime over a
temp artifact store, and the two real BDDK series the chain tests derive a
ratio from.
"""

from __future__ import annotations

from pathlib import Path

from peanottsmor.agent.contracts import (
    AgentAction,
    AnalysisPlan,
    DeliverableSpec,
    PlannedStep,
    PlanAgentAction,
    ToolAgentAction,
)
from peanottsmor.agent.runtime import ToolRuntime
from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import SeriesMeta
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
    catalog: tuple[SeriesMeta, ...] | None = None,
) -> ToolRuntime:
    store = ArtifactStore(ROOT, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp")
    return ToolRuntime(
        repo_root=ROOT,
        artifact_store=store,
        catalog=load_catalog(ROOT) if catalog is None else catalog,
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

    for act in tool_actions:
        step_id = act.planned_step_id
        for d_id in act.outputs_for:
            if d_id not in seen_delivs:
                seen_delivs.add(d_id)
                if act.action in ("lakehouse", "compute"):
                    kind = "table"
                elif act.action in ("causality", "anomaly", "change_detection", "correlation"):
                    kind = "analysis"
                elif act.action in ("catalog", "web_search", "web_url", "ingest_series"):
                    kind = "evidence"
                elif act.action == "visualize":
                    kind = "chart"
                elif act.action == "sql" and not act.arguments.get("preserve_current_table"):
                    # A plain `sql` returns a verified sentence, never a table
                    # (`plan_validation.validate_plan_step` rule 5).
                    kind = "summary"
                else:
                    kind = "table"
                deliverables.append(
                    DeliverableSpec(id=d_id, description_tr=f"{d_id} ciktisi", required=True, kind=kind)
                )

        steps.append(
            PlannedStep(
                id=step_id,
                tool=act.action,
                purpose_tr=act.goal_tr,
                outputs_for=act.outputs_for,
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
