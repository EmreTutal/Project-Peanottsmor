"""The web tools: search discovers candidates, url fetches safe text.

Exercised against an in-memory search fixture and a fake HTTP transport, so the
agent's handling of web evidence can be tested deterministically without
touching external networks.
"""

from __future__ import annotations

from pathlib import Path

from peanottsmor.agent.contracts import (
    AgentBudget,
    AnalysisPlan,
    DeliverableSpec,
    ExecutionStatus,
    PlanAgentAction,
    PlannedStep,
    ToolAgentAction,
)
from peanottsmor.agent.loop import run_agent
from peanottsmor.web.fetch import SafeFetcher, TransportResponse
from peanottsmor.web.search import FixtureSearchBackend

from tests.support.agent import make_runtime

QUERY = "konut kredisi faiz oranı"
URL = "https://www.bddk.org.tr/bulten/faiz.html"


class FakeTransport:
    def __init__(self, body: bytes) -> None:
        self.body = body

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
        planned_step_id="step_search",
        outputs_for=("arama",),
        arguments={"query": QUERY},
    )

    class WebPlanner:
        def __init__(self) -> None:
            self.calls = 0

        def plan(self, *, observations, **kwargs: object):
            self.calls += 1
            if self.calls == 1:
                plan = AnalysisPlan(
                    question_summary_tr="Web faiz araştırması",
                    deliverables=(
                        DeliverableSpec(
                            id="arama",
                            description_tr="Kaynak arama",
                            required=False, kind="evidence"),
                        DeliverableSpec(
                            id="icerik",
                            description_tr="Sayfa içeriği",
                            required=False, kind="evidence"),
                        DeliverableSpec(
                            id="faiz_verisi",
                            description_tr="Faiz oranı yanıtı",
                            required=True, kind="summary"),
                    ),
                    steps=(
                        PlannedStep(
                            id="step_search",
                            tool="web_search",
                            purpose_tr="Kaynak adayları",
                            outputs_for=("arama",)),
                        PlannedStep(
                            id="step_url",
                            tool="web_url",
                            purpose_tr="Sayfa içeriği",
                            outputs_for=("icerik",)),
                        PlannedStep(
                            id="step_document",
                            tool="document",
                            purpose_tr="Belgeden faiz değerini çıkar",
                            outputs_for=("faiz_verisi",)),
                    ),
                )
                return PlanAgentAction(thought_tr="Plan", goal_tr="Web araştırma planı", plan=plan)

            if self.calls == 2:
                return search_step
            if self.calls == 3:
                candidates = observations[-1].summary["candidates"]
                assert candidates, "arama en az bir aday döndürmeli"
                candidate_id = candidates[0]["candidate_id"]
                return ToolAgentAction(
                    action="web_url",
                    thought_tr="En üstteki adayı okuyorum",
                    goal_tr="Sayfa içeriği",
                    planned_step_id="step_url",
                    outputs_for=("icerik",),
                    arguments={"candidate_id": candidate_id},
                )
            from peanottsmor.agent.contracts import AnswerAgentAction, StopAgentAction

            if self.calls == 4:
                # Premature: nothing rendered a verified sentence from the
                # fetched page text yet (there is no document-extraction
                # recipe in this slice), so `faiz_verisi` is not verified and
                # the loop refuses this `answer` and keeps running instead
                # of ending the run right here.
                return AnswerAgentAction(
                    thought_tr="Sayfayı okudum, cevap veriyorum", goal_tr="Cevap"
                )
            # The model now sees the refusal and gives up honestly rather than
            # repeating the same premature `answer`.
            return StopAgentAction(
                thought_tr="Sayfadaki sayıyı doğrulayacak bir araç yok",
                goal_tr="Dur",
                reason_code="unsupported_question",
            )

    result = run_agent(QUERY, planner=WebPlanner(), runtime=runtime, budget=AgentBudget())

    assert [obs.action for obs in result.transcript] == [
        "plan", "web_search", "web_url", "answer", "stop",
    ]
    assert [obs.status for obs in result.transcript[:3]] == [ExecutionStatus.OK] * 3
    assert result.transcript[3].status is ExecutionStatus.INVALID
    assert result.transcript[3].error_code == "deliverable_not_verified"
    # No recipe verified a number from the fetched page, so the run is honest
    # about not having a claim -- not a guess dressed as one.
    assert result.answer.status is ExecutionStatus.INCONCLUSIVE
    assert URL in result.answer.sources
