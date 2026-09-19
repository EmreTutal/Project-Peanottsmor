"""Shared fixtures for the agentic loop's tests: a real tool runtime over a
temp artifact store, and the two real BDDK series the chain tests derive a
ratio from.
"""

from __future__ import annotations

from pathlib import Path

from peanottsmor.agent.contracts import AgentAction
from peanottsmor.agent.runtime import ToolRuntime
from peanottsmor.catalog import load_catalog
from peanottsmor.evidence import ArtifactStore
from peanottsmor.scripts.registry import build_registry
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
        registry=build_registry(),
        catalog=load_catalog(ROOT),
        fetcher=fetcher or SafeFetcher(enabled=False),
        search_backend=search_backend or UnavailableSearchBackend(),
        ocr_engine=None,
        candidate_store=None,
    )


class ScriptedPlanner:
    """Replays a fixed action list, then answers. Records what it was shown."""

    def __init__(self, actions: list[AgentAction], *, final: AgentAction | None = None) -> None:
        self._actions = list(actions)
        self._final = final
        self.calls: list[dict[str, object]] = []

    def plan(self, **kwargs: object) -> AgentAction:
        self.calls.append(kwargs)
        if self._actions:
            return self._actions.pop(0)
        if self._final is not None:
            return self._final
        from peanottsmor.agent.contracts import AnswerAgentAction

        return AnswerAgentAction(thought_tr="Yeterli veri toplandı", goal_tr="Cevabı ver")
