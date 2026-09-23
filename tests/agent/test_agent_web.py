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


LANDING = "https://www.bddk.org.tr/veriler/sayfa.html"


def test_an_unplanned_inspect_of_a_landing_page_runs_as_a_detour(tmp_path: Path) -> None:
    """G14 live: the plan went web_url(landing) -> web_url(report) with no step
    to read the landing page's links; `document inspect` then failed with
    `plan_step_mismatch` until the run ended. A read-only look now runs under
    the open step it names, verifies nothing and closes nothing."""

    from peanottsmor.agent.contracts import StopAgentAction

    fetcher = SafeFetcher(
        transport=FakeTransport(
            b'<html><body><a href="https://www.bddk.org.tr/rapor.pdf">Altin Islemleri</a>'
            b"</body></html>"
        ),
        test_allowed_urls=frozenset({LANDING}),
    )
    runtime = make_runtime(tmp_path, fetcher=fetcher)
    plan = AnalysisPlan(
        question_summary_tr="Sayfadaki rapor linkini bul ve raporu aç",
        deliverables=(
            DeliverableSpec(id="sayfa", description_tr="Açılış sayfası", required=True, kind="evidence"),
            DeliverableSpec(id="rapor", description_tr="Rapor belgesi", required=True, kind="evidence"),
        ),
        steps=(
            PlannedStep(id="s1", tool="web_url", purpose_tr="Sayfayı aç", outputs_for=("sayfa",)),
            PlannedStep(id="s2", tool="web_url", purpose_tr="Raporu aç", outputs_for=("rapor",)),
        ),
    )
    actions = [
        PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan),
        ToolAgentAction(
            action="web_url",
            thought_tr="Sayfayı açıyorum",
            goal_tr="Sayfa",
            planned_step_id="s1",
            outputs_for=("sayfa",),
            arguments={"url": LANDING},
        ),
        ToolAgentAction(
            action="document",
            thought_tr="Rapor linkini bulmak için sayfanın linklerine bakıyorum",
            goal_tr="Link",
            planned_step_id="s2",
            outputs_for=("rapor",),
            arguments={"operation": "inspect", "input_ref": "doc1", "section": "links"},
        ),
    ]

    class DetourPlanner:
        def plan(self, **_kwargs: object):
            if actions:
                return actions.pop(0)
            return StopAgentAction(thought_tr="Test bitti", goal_tr="Dur", reason_code="missing_context")

    result = run_agent("rapor linkini bul", planner=DetourPlanner(), runtime=runtime, budget=AgentBudget())

    inspect = next(obs for obs in result.transcript if obs.action == "document")
    assert inspect.status is ExecutionStatus.OK, (inspect.error_code, inspect.warnings_tr)
    assert inspect.summary["plan_disi_kesif"] is True
    assert inspect.planned_step_id is None and inspect.outputs_for == ()
    assert all(obs.error_code != "plan_step_mismatch" for obs in result.transcript)


def test_a_producing_call_under_the_wrong_step_is_still_refused(tmp_path: Path) -> None:
    from peanottsmor.agent.contracts import StopAgentAction

    fetcher = SafeFetcher(
        transport=FakeTransport(b"<html><body><table><tr><td>1</td></tr></table></body></html>"),
        test_allowed_urls=frozenset({LANDING}),
    )
    runtime = make_runtime(tmp_path, fetcher=fetcher)
    plan = AnalysisPlan(
        question_summary_tr="Sayfa",
        deliverables=(
            DeliverableSpec(id="sayfa", description_tr="Sayfa", required=True, kind="evidence"),
            DeliverableSpec(id="tablo", description_tr="Rapor", required=True, kind="evidence"),
        ),
        steps=(
            PlannedStep(id="s1", tool="web_url", purpose_tr="Aç", outputs_for=("sayfa",)),
            PlannedStep(id="s2", tool="web_url", purpose_tr="Aç", outputs_for=("tablo",)),
        ),
    )
    actions = [
        PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan),
        ToolAgentAction(
            action="web_url", thought_tr="Aç", goal_tr="Sayfa", planned_step_id="s1",
            outputs_for=("sayfa",), arguments={"url": LANDING},
        ),
        ToolAgentAction(
            action="document", thought_tr="Tabloyu çıkar", goal_tr="Tablo", planned_step_id="s2",
            outputs_for=("tablo",), arguments={"operation": "extract", "input_ref": "doc1"},
        ),
    ]

    class Planner:
        def plan(self, **_kwargs: object):
            if actions:
                return actions.pop(0)
            return StopAgentAction(thought_tr="Bitti", goal_tr="Dur", reason_code="missing_context")

    result = run_agent("tablo", planner=Planner(), runtime=runtime, budget=AgentBudget())

    extract = next(obs for obs in result.transcript if obs.action == "document")
    assert extract.error_code == "plan_step_mismatch"


REPORT = "https://www.bddk.org.tr/dosyalar/rapor.csv"


class _RoutedTransport:
    def __init__(self, routes: dict[str, tuple[str, bytes]]) -> None:
        self.routes = routes

    def get(self, url: str, **kwargs: object) -> TransportResponse:
        del kwargs
        media_type, body = self.routes[url]
        return TransportResponse(status=200, headers={"content-type": media_type}, body=body)


def test_a_document_reached_through_a_named_pages_link_counts_as_that_source(
    tmp_path: Path,
) -> None:
    """Live G14: the named landing page led to the gold PDF, the table was
    extracted and summed, and the answer was still refused with
    `requested_source_not_used` because the PDF was not the named URL itself."""

    from peanottsmor.agent.contracts import AnswerAgentAction

    fetcher = SafeFetcher(
        transport=_RoutedTransport(
            {
                LANDING: ("text/html", f'<html><body><a href="{REPORT}">Rapor</a></body></html>'.encode()),
                REPORT: ("text/csv", b"Ay,Miktar\nOcak,10\nSubat,12\n"),
            }
        ),
        test_allowed_urls=frozenset({LANDING, REPORT}),
    )
    runtime = make_runtime(tmp_path, fetcher=fetcher)
    plan = AnalysisPlan(
        question_summary_tr="Sayfadaki raporun tablosu",
        deliverables=(
            DeliverableSpec(id="tablo", description_tr="Rapor tablosu", required=True, kind="table"),
        ),
        steps=(
            PlannedStep(id="s1", tool="web_url", purpose_tr="Sayfa", outputs_for=()),
            PlannedStep(id="s2", tool="web_url", purpose_tr="Rapor", outputs_for=()),
            PlannedStep(id="s3", tool="document", purpose_tr="Tablo", outputs_for=("tablo",)),
        ),
    )

    def tool(action: str, step: str, outputs: tuple[str, ...], **arguments: object) -> ToolAgentAction:
        return ToolAgentAction(
            action=action, thought_tr="t", goal_tr="g", planned_step_id=step,
            outputs_for=outputs, arguments=arguments,
        )

    actions = [
        PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan),
        tool("web_url", "s1", (), url=LANDING),
        tool("document", "s1", (), operation="inspect", input_ref="doc1", section="links"),
        tool("web_url", "s2", (), url=REPORT),
        tool("document", "s3", ("tablo",), operation="extract", input_ref="doc2", table_id="table1",
             target="aylık miktar"),
        AnswerAgentAction(thought_tr="Tablo hazır", goal_tr="Cevap"),
    ]

    class Planner:
        def plan(self, **_kwargs: object):
            from peanottsmor.agent.contracts import StopAgentAction

            if actions:
                return actions.pop(0)
            return StopAgentAction(thought_tr="Bitti", goal_tr="Dur", reason_code="missing_context")

    result = run_agent(f"{LANDING} sayfasındaki raporun tablosunu çıkar", planner=Planner(),
                       runtime=runtime, budget=AgentBudget())

    assert all(obs.error_code != "requested_source_not_used" for obs in result.transcript)
    assert result.answer.status is ExecutionStatus.OK, result.answer.answer_tr


def test_a_named_page_opened_through_a_search_candidate_still_counts(tmp_path: Path) -> None:
    from peanottsmor.agent.contracts import AnswerAgentAction, StopAgentAction

    backend = FixtureSearchBackend({"altin raporu": [{"title": "Sayfa", "url": LANDING}]})
    fetcher = SafeFetcher(
        transport=_RoutedTransport(
            {
                LANDING: ("text/html", f'<html><body><a href="{REPORT}">Rapor</a></body></html>'.encode()),
                REPORT: ("text/csv", b"Ay,Miktar\nOcak,10\nSubat,12\n"),
            }
        ),
        test_allowed_urls=frozenset({LANDING, REPORT}),
    )
    runtime = make_runtime(tmp_path, fetcher=fetcher, search_backend=backend)
    plan = AnalysisPlan(
        question_summary_tr="Sayfadaki rapor",
        deliverables=(DeliverableSpec(id="tablo", description_tr="Tablo", required=True, kind="table"),),
        steps=(
            PlannedStep(id="s0", tool="web_search", purpose_tr="Ara", outputs_for=()),
            PlannedStep(id="s1", tool="web_url", purpose_tr="Sayfa", outputs_for=()),
            PlannedStep(id="s2", tool="web_url", purpose_tr="Rapor", outputs_for=()),
            PlannedStep(id="s3", tool="document", purpose_tr="Tablo", outputs_for=("tablo",)),
        ),
    )
    state: dict[str, object] = {"n": 0}

    class Planner:
        def plan(self, *, observations, **_kwargs: object):
            state["n"] = int(state["n"]) + 1
            n = state["n"]

            def tool(action: str, step: str, outputs: tuple[str, ...], **arguments: object):
                return ToolAgentAction(action=action, thought_tr="t", goal_tr="g",
                                       planned_step_id=step, outputs_for=outputs, arguments=arguments)

            if n == 1:
                return PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan)
            if n == 2:
                return tool("web_search", "s0", (), query="altin raporu")
            if n == 3:
                candidate = observations[-1].summary["candidates"][0]["candidate_id"]
                return tool("web_url", "s1", (), candidate_id=candidate)
            if n == 4:
                return tool("document", "s1", (), operation="inspect", input_ref="doc1", section="links")
            if n == 5:
                return tool("web_url", "s2", (), url=REPORT)
            if n == 6:
                return tool("document", "s3", ("tablo",), operation="extract", input_ref="doc2",
                            table_id="table1", target="miktar")
            if n == 7:
                return AnswerAgentAction(thought_tr="Hazır", goal_tr="Cevap")
            return StopAgentAction(thought_tr="Bitti", goal_tr="Dur", reason_code="missing_context")

    result = run_agent(f"{LANDING} sayfasındaki raporun tablosunu çıkar", planner=Planner(),
                       runtime=runtime, budget=AgentBudget())

    assert all(obs.error_code != "requested_source_not_used" for obs in result.transcript)
    assert result.answer.status is ExecutionStatus.OK, result.answer.answer_tr
