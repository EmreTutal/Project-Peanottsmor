"""`web_search -> web_url -> answer` when the lakehouse has no such data.

Exercises the loop's other reachable path: a question the catalog cannot
answer, resolved through a live-shaped (fixture) search and fetch instead of
the lakehouse. No recipe backs freehand web text with a verified numeric
claim, so the honest outcome is `inconclusive` with the found sources
attached -- never a number quoted from unverified prose. That gate is exactly
`test_agent_answer_gate.py`'s subject; this file is about the tool chain
reaching that point at all.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from peanottsmor.agent.contracts import AgentBudget, ExecutionStatus, ToolAgentAction
from peanottsmor.agent.loop import run_agent
from peanottsmor.web.fetch import SafeFetcher, TransportResponse
from peanottsmor.web.search import FixtureSearchBackend

from support.agent import make_runtime

QUERY = "BDDK aylık bülten faiz oranı"
URL = "https://fixture.test/bulten"


@dataclass
class FakeTransport:
    body: bytes

    def get(self, url: str, **kwargs: object) -> TransportResponse:
        del url, kwargs
        return TransportResponse(status=200, headers={"content-type": "text/html"}, body=self.body)


def test_search_then_fetch_then_inconclusive_answer_with_sources(tmp_path: Path) -> None:
    backend = FixtureSearchBackend({QUERY: [{"title": "BDDK Aylık Bülten", "url": URL}]})
    fetcher = SafeFetcher(
        transport=FakeTransport(b"<html><body>Konut kredisi faizi %42.5</body></html>"),
        test_allowed_urls=frozenset({URL}),
    )
    runtime = make_runtime(tmp_path, search_backend=backend, fetcher=fetcher)

    search_step = ToolAgentAction(
        action="web_search",
        thought_tr="Lakehouse'ta faiz serisi olmadığı için web'de arıyorum",
        goal_tr="İlgili kaynak adayları",
        arguments={"query": QUERY},
    )

    class WebPlanner:
        def __init__(self) -> None:
            self.calls = 0

        def plan(self, *, observations, **kwargs: object):
            self.calls += 1
            if self.calls == 1:
                return search_step
            if self.calls == 2:
                candidates = observations[-1].summary["candidates"]
                assert candidates, "arama en az bir aday döndürmeli"
                candidate_id = candidates[0]["candidate_id"]
                return ToolAgentAction(
                    action="web_url",
                    thought_tr="En üstteki adayı okuyorum",
                    goal_tr="Sayfa içeriği",
                    arguments={"candidate_id": candidate_id},
                )
            from peanottsmor.agent.contracts import AnswerAgentAction

            return AnswerAgentAction(thought_tr="Sayfayı okudum, cevap veriyorum", goal_tr="Cevap")

    result = run_agent(QUERY, planner=WebPlanner(), runtime=runtime, budget=AgentBudget())

    assert [obs.action for obs in result.transcript] == ["web_search", "web_url"]
    assert all(obs.status is ExecutionStatus.OK for obs in result.transcript)
    # No recipe verified a number from the fetched page, so the run is honest
    # about not having a claim -- not a guess dressed as one.
    assert result.answer.status is ExecutionStatus.INCONCLUSIVE
    assert result.answer.sources, "the fetched page's source must still surface"
    assert any(source in result.answer.answer_tr for source in result.answer.sources)
    documents = [a for a in result.answer.artifacts if a.kind == "document"]
    assert len(documents) == 1
