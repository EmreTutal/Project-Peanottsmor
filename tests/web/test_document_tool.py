from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from peanottsmor.agent.contracts import (
    AgentBudget,
    AnalysisPlan,
    DeliverableSpec,
    PlanAgentAction,
    PlannedStep,
    ToolAgentAction,
)
from peanottsmor.agent.loop import requested_source_urls, run_agent
from peanottsmor.contracts import ActiveArtifactRef, DocumentToolRequest, ExecutionStatus, WebUrlArgs
from peanottsmor.evidence.artifacts import ArtifactStore
from peanottsmor.tools.document import _normalise_value, run_document
from peanottsmor.tools.web_url import run_web_url
from peanottsmor.web.fetch import SafeFetcher, TransportResponse

from tests.support.agent import ScriptedPlanner, make_runtime


@dataclass
class _Transport:
    body: bytes

    def get(self, url: str, **kwargs: object) -> TransportResponse:
        del url, kwargs
        return TransportResponse(
            status=200, headers={"content-type": "text/html"}, body=self.body
        )


def _published_document(tmp_path: Path, html: bytes):
    url = "https://fixture.test/document"
    store = ArtifactStore(
        tmp_path, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp"
    )
    call = run_web_url(
        WebUrlArgs(url=url),
        fetcher=SafeFetcher(
            transport=_Transport(html), test_allowed_urls=frozenset({url})
        ),
        store=store,
        run_id="document-test",
    )
    assert call.artifact is not None
    return store, call.artifact.ref


def test_document_inspect_is_paged_and_table_extract_publishes_provenance(tmp_path: Path) -> None:
    paragraphs = "".join(f"<p>Satır {index}</p>" for index in range(25))
    html = (
        f"<html><body>{paragraphs}<table>"
        "<tr><th>Ay</th><th>Toplam</th></tr>"
        "<tr><td>2024-01</td><td>1.234,56</td></tr>"
        "</table></body></html>"
    ).encode()
    store, ref = _published_document(tmp_path, html)

    inspected = run_document(
        DocumentToolRequest(operation="inspect", input_ref="doc1", section="text"),
        document_ref=ref,
        store=store,
        run_id="document-test",
    )
    assert inspected.result.status is ExecutionStatus.OK
    assert len(inspected.result.summary["items"]) == 20
    assert inspected.result.summary["next_cursor"] == "doc1:text:20"

    extracted = run_document(
        DocumentToolRequest(
            operation="extract",
            input_ref="doc1",
            target="aylık toplamlar",
            table_id="table1",
            locale="tr_TR",
        ),
        document_ref=ref,
        store=store,
        run_id="document-test",
    )
    assert extracted.result.status is ExecutionStatus.OK
    assert extracted.table is not None
    loaded = store.load(
        ActiveArtifactRef(artifact_id=extracted.table.artifact_id, version=extracted.table.version)
    )
    assert loaded.columns == ("ay", "toplam")
    assert loaded.rows[0]["toplam"] == "1234.56"
    assert loaded.evidence is not None
    extraction = loaded.evidence["document_extraction"]
    assert extraction["cell_status_counts"]["parsed"] == 2
    assert extraction["cell_status_counts"]["model_extracted"] == 0


class _Extractor:
    def extract_fields(self, *, target: str, passages, locale):
        assert target == "toplam kredi"
        assert locale == "tr_TR"
        assert passages
        return (
            {
                "fields": {"toplam kredi": "1.234,56"},
                "source_ref": "html/p[1]",
                "source_text": "Toplam kredi 1.234,56 TL",
                "notes": "OCR metninden alan eşlemesi",
            },
        )


def test_model_extracted_cells_require_a_source_quote_and_keep_their_label(tmp_path: Path) -> None:
    store, ref = _published_document(
        tmp_path, b"<html><body><p>Toplam kredi 1.234,56 TL</p></body></html>"
    )

    call = run_document(
        DocumentToolRequest(
            operation="extract", input_ref="doc1", target="toplam kredi", locale="tr_TR"
        ),
        document_ref=ref,
        store=store,
        run_id="document-test",
        model_extractor=_Extractor(),
    )

    assert call.result.status is ExecutionStatus.OK
    assert call.table is not None
    loaded = store.load(
        ActiveArtifactRef(artifact_id=call.table.artifact_id, version=call.table.version)
    )
    assert loaded.rows[0]["toplam_kredi"] == "1234.56"
    assert loaded.evidence is not None
    extraction = loaded.evidence["document_extraction"]
    assert extraction["cell_status_counts"]["model_extracted"] == 1
    assert extraction["cells"][0]["toplam_kredi"]["source_text"] == "Toplam kredi 1.234,56 TL"


@pytest.mark.parametrize(
    ("raw", "locale", "expected"),
    [
        ("23.122.195", "tr_TR", 23122195.0),
        ("26.783.572", "tr_TR", 26783572.0),
        ("1.234,56", "tr_TR", 1234.56),
        ("12,5", "tr_TR", 12.5),
        ("%12,5", "tr_TR", 12.5),
        ("23,122,195", "en_US", 23122195.0),
        ("1,234.56", "en_US", 1234.56),
        ("12.5", "en_US", 12.5),
        ("23.122.195", None, 23122195.0),
        ("1.234,56", None, 1234.56),
        ("12,5", None, 12.5),
        ("0.125", None, 0.125),
        ("-4.500.000", "tr_TR", -4500000.0),
        # One separator without three digits after it cannot be a thousands
        # mark, whatever the locale: TCMB's Turkish rate table writes "38.00".
        ("38.00", "tr_TR", 38.0),
        ("12.5", "tr_TR", 12.5),
        ("12,5", "en_US", 12.5),
    ],
)
def test_numbers_parse_by_locale_and_digit_grouping(raw: str, locale, expected: float) -> None:
    assert _normalise_value(raw, locale) == (expected, "parsed")


@pytest.mark.parametrize(
    ("raw", "locale"),
    [
        ("1.234", None),  # thousands or three decimals
        ("1,234", None),
        ("1.234,56", "en_US"),  # contradicts the declared locale
        ("1.23.456", "tr_TR"),  # malformed grouping
        ("1,2,3", None),
    ],
)
def test_ambiguous_or_malformed_separators_are_not_guessed(raw: str, locale) -> None:
    assert _normalise_value(raw, locale) == (None, "ambiguous")


@pytest.mark.parametrize("locale", [None, "tr_TR", "en_US"])
def test_day_first_dates_are_read_as_iso_dates_not_numbers(locale) -> None:
    assert _normalise_value("20.05.2010", locale) == ("2010-05-20", "parsed")
    assert _normalise_value("12/12/2025", locale) == ("2025-12-12", "parsed")


def test_an_impossible_date_is_not_turned_into_one() -> None:
    assert _normalise_value("31.02.2025", None) == (None, "ambiguous")


def test_extract_with_unreadable_number_is_inconclusive_and_names_the_cell(tmp_path: Path) -> None:
    html = (
        "<html><body><table>"
        "<tr><th>Ay</th><th>Toplam</th></tr>"
        "<tr><td>2024-01</td><td>1.234</td></tr>"
        "<tr><td>2024-02</td><td>2.345.678</td></tr>"
        "</table></body></html>"
    ).encode()
    store, ref = _published_document(tmp_path, html)

    call = run_document(
        DocumentToolRequest(
            operation="extract", input_ref="doc1", target="aylık toplam", table_id="table1"
        ),
        document_ref=ref,
        store=store,
        run_id="document-test",
    )

    assert call.result.status is ExecutionStatus.INCONCLUSIVE
    assert call.result.error_code == "uncertain_source_cells"
    assert call.table is not None  # published for partial use, not verified
    cells = call.result.summary["ambiguous_cells"]
    assert [(cell["row"], cell["column"], cell["raw"]) for cell in cells] == [(1, "toplam", "1.234")]

    rerun = run_document(
        DocumentToolRequest(
            operation="extract",
            input_ref="doc1",
            target="aylık toplam",
            table_id="table1",
            locale="tr_TR",
        ),
        document_ref=ref,
        store=store,
        run_id="document-test",
    )
    assert rerun.result.status is ExecutionStatus.OK
    assert "ambiguous_cells" not in rerun.result.summary


def test_inspect_then_extract_under_one_plan_step_needs_no_revision(tmp_path: Path) -> None:
    url = "https://fixture.test/report"
    html = (
        b"<html><body><p>Rapor</p><table><tr><th>Ay</th><th>Hacim</th></tr>"
        b"<tr><td>2024-01</td><td>1.234,5</td></tr></table></body></html>"
    )
    runtime = make_runtime(
        tmp_path,
        fetcher=SafeFetcher(transport=_Transport(html), test_allowed_urls=frozenset({url})),
    )
    plan = AnalysisPlan(
        question_summary_tr="Rapordaki hacim tablosu",
        deliverables=(
            DeliverableSpec(id="kaynak", description_tr="Belge", kind="evidence"),
            DeliverableSpec(id="tablo", description_tr="Hacim tablosu", kind="table"),
        ),
        steps=(
            PlannedStep(id="s1", tool="web_url", purpose_tr="Belgeyi al", outputs_for=("kaynak",)),
            PlannedStep(id="s2", tool="document", purpose_tr="Tabloyu çıkar", outputs_for=("tablo",)),
        ),
    )

    def document(arguments: dict[str, object]) -> ToolAgentAction:
        return ToolAgentAction(
            action="document",
            thought_tr="Belgeyi okuyorum",
            goal_tr="Tablo",
            planned_step_id="s2",
            outputs_for=("tablo",),
            arguments={"input_ref": "doc1", **arguments},
        )

    actions = [
        PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan),
        ToolAgentAction(
            action="web_url",
            thought_tr="Sayfayı alıyorum",
            goal_tr="Belge",
            planned_step_id="s1",
            outputs_for=("kaynak",),
            arguments={"url": url},
        ),
        document({"operation": "inspect", "section": "tables"}),
        document({"operation": "extract", "target": "hacim", "table_id": "table1", "locale": "tr_TR"}),
    ]
    result = run_agent("rapordaki hacim", planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget())

    document_obs = [o for o in result.transcript if o.action == "document"]
    assert [o.status for o in document_obs] == [ExecutionStatus.OK, ExecutionStatus.OK]
    assert not any(o.error_code == "plan_step_mismatch" for o in result.transcript)
    assert result.answer.status is ExecutionStatus.OK


def test_inspect_that_matches_nothing_is_not_source_evidence(tmp_path: Path) -> None:
    store, ref = _published_document(tmp_path, b"<html><body><p>Rapor metni</p></body></html>")

    empty = run_document(
        DocumentToolRequest(operation="inspect", input_ref="doc1", section="text", query="bulunmayan"),
        document_ref=ref,
        store=store,
        run_id="document-test",
    )
    found = run_document(
        DocumentToolRequest(operation="inspect", input_ref="doc1", section="text", query="Rapor"),
        document_ref=ref,
        store=store,
        run_id="document-test",
    )

    assert empty.result.status is ExecutionStatus.OK
    assert empty.result.summary["items"] == []
    assert empty.result.sources == []
    assert found.result.sources == ["https://fixture.test/document"]


def test_link_inspect_shows_and_matches_the_visible_anchor_text(tmp_path: Path) -> None:
    html = (
        '<html><body><a href="/dosyalar/kmp_au.pdf"> Altın İşlemleri </a>'
        '<a href="/dosyalar/kmp_ag.pdf">Gümüş İşlemleri</a></body></html>'
    ).encode()
    store, ref = _published_document(tmp_path, html)

    call = run_document(
        DocumentToolRequest(operation="inspect", input_ref="doc1", section="links", query="altın"),
        document_ref=ref,
        store=store,
        run_id="document-test",
    )

    assert call.result.summary["items"] == [
        {
            "ref": "doc1:link:1",
            "url": "https://fixture.test/dosyalar/kmp_au.pdf",
            "text": "Altın İşlemleri",
        }
    ]


def test_natural_language_inspect_query_ranks_passages_by_matched_terms(tmp_path: Path) -> None:
    html = (
        "<html><body><p>Hesap aç ve işlem yap</p>"
        "<p>BIST 100 endeksi, piyasa değeri ve likiditeye göre seçilen 100 payı kapsar.</p>"
        "<p>Endeks günlük hesaplanır.</p></body></html>"
    ).encode()
    store, ref = _published_document(tmp_path, html)

    call = run_document(
        DocumentToolRequest(
            operation="inspect",
            input_ref="doc1",
            section="text",
            query="BIST 100 endeksinin kapsamı nedir ve nasıl hesaplanır",
        ),
        document_ref=ref,
        store=store,
        run_id="document-test",
    )

    texts = [item["text"] for item in call.result.summary["items"]]
    # The passage matching most terms comes first; stem matches trail it.
    assert texts[0] == "BIST 100 endeksi, piyasa değeri ve likiditeye göre seçilen 100 payı kapsar."
    assert texts.index("Endeks günlük hesaplanır.") < texts.index("Hesap aç ve işlem yap")


def test_excerpt_quotes_verify_a_qualitative_summary(tmp_path: Path) -> None:
    url = "https://fixture.test/index"
    html = "<html><body><p>BIST 100 endeksi 100 payı kapsar.</p></body></html>".encode()
    runtime = make_runtime(
        tmp_path,
        fetcher=SafeFetcher(transport=_Transport(html), test_allowed_urls=frozenset({url})),
    )
    plan = AnalysisPlan(
        question_summary_tr="BIST 100 neyi kapsar",
        deliverables=(DeliverableSpec(id="ozet", description_tr="Kaynaklı özet", kind="summary"),),
        steps=(
            PlannedStep(id="s1", tool="web_url", purpose_tr="Sayfayı al", outputs_for=()),
            PlannedStep(id="s2", tool="document", purpose_tr="Alıntıla", outputs_for=("ozet",)),
        ),
    )
    actions = [
        PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan),
        ToolAgentAction(
            action="web_url", thought_tr="Al", goal_tr="Sayfa", planned_step_id="s1",
            outputs_for=(), arguments={"url": url},
        ),
        ToolAgentAction(
            action="document", thought_tr="Alıntı", goal_tr="Özet", planned_step_id="s2",
            outputs_for=("ozet",),
            arguments={"operation": "excerpt", "input_ref": "doc1", "passage_refs": ["doc1:passage:1"]},
        ),
    ]
    result = run_agent("BIST 100 neyi kapsar", planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget())

    assert result.answer.status is ExecutionStatus.OK
    assert "«BIST 100 endeksi 100 payı kapsar.»" in result.answer.answer_tr
    assert url in result.answer.answer_tr


def test_question_urls_are_extracted_without_trailing_punctuation() -> None:
    assert requested_source_urls(
        "Şu dosyadan hesapla: https://Example.test/a.xlsx?y=2024&m=1. Sonra "
        "(https://example.test/b/) ile karşılaştır."
    ) == ("https://example.test/a.xlsx?y=2024&m=1", "https://example.test/b")


def test_answer_without_opening_the_source_named_in_the_question_is_refused(tmp_path: Path) -> None:
    named = "https://fixture.test/named.xlsx"
    other = "https://fixture.test/other"
    html = "<html><body><p>BIST 100 endeksi 100 payı kapsar.</p></body></html>".encode()
    runtime = make_runtime(
        tmp_path,
        fetcher=SafeFetcher(transport=_Transport(html), test_allowed_urls=frozenset({other})),
    )
    plan = AnalysisPlan(
        question_summary_tr="Kaynaktan özet",
        deliverables=(DeliverableSpec(id="kaynak", description_tr="Kaynak", kind="evidence"),),
        steps=(PlannedStep(id="s1", tool="web_url", purpose_tr="Sayfayı al", outputs_for=("kaynak",)),),
    )
    actions = [
        PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan),
        ToolAgentAction(
            action="web_url", thought_tr="Al", goal_tr="Sayfa", planned_step_id="s1",
            outputs_for=("kaynak",), arguments={"url": other},
        ),
    ]
    result = run_agent(
        f"{named} dosyasını özetle", planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget()
    )

    assert result.answer.status is not ExecutionStatus.OK
    assert any(o.error_code == "requested_source_not_used" for o in result.transcript)


def test_exploratory_step_without_deliverables_can_page_through_links(tmp_path: Path) -> None:
    url = "https://fixture.test/landing"
    links = "".join(f'<a href="/f{index}.pdf">Rapor {index}</a>' for index in range(30))
    runtime = make_runtime(
        tmp_path,
        fetcher=SafeFetcher(
            transport=_Transport(f"<html><body>{links}</body></html>".encode()),
            test_allowed_urls=frozenset({url}),
        ),
    )
    plan = AnalysisPlan(
        question_summary_tr="Rapor bağlantısını bul",
        deliverables=(DeliverableSpec(id="kaynak", description_tr="Sayfa", kind="evidence"),),
        steps=(
            PlannedStep(id="s1", tool="web_url", purpose_tr="Sayfayı al", outputs_for=("kaynak",)),
            PlannedStep(id="s2", tool="document", purpose_tr="Bağlantıları tara", outputs_for=()),
        ),
    )

    def links_page(cursor: str | None) -> ToolAgentAction:
        return ToolAgentAction(
            action="document", thought_tr="Bağlantılar", goal_tr="Tara", planned_step_id="s2",
            outputs_for=(),
            arguments={"operation": "inspect", "input_ref": "doc1", "section": "links", "cursor": cursor},
        )

    actions = [
        PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan),
        ToolAgentAction(
            action="web_url", thought_tr="Al", goal_tr="Sayfa", planned_step_id="s1",
            outputs_for=("kaynak",), arguments={"url": url},
        ),
        links_page(None),
        links_page("doc1:links:20"),
    ]
    result = run_agent("rapor linki", planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget())

    pages = [o for o in result.transcript if o.action == "document"]
    assert [o.status for o in pages] == [ExecutionStatus.OK, ExecutionStatus.OK]


def _named_source_run(tmp_path: Path, *, read_it: bool):
    url = "https://fixture.test/named"
    html = "<html><body><p>BIST 100 endeksi 100 payı kapsar.</p></body></html>".encode()
    runtime = make_runtime(
        tmp_path,
        fetcher=SafeFetcher(transport=_Transport(html), test_allowed_urls=frozenset({url})),
    )
    plan = AnalysisPlan(
        question_summary_tr="Kaynaktan özet",
        deliverables=(
            DeliverableSpec(id="kaynak", description_tr="Kaynak", kind="evidence"),
            DeliverableSpec(id="ozet", description_tr="Özet", kind="summary", required=read_it),
        ),
        steps=(
            PlannedStep(id="s1", tool="web_url", purpose_tr="Sayfayı al", outputs_for=("kaynak",)),
            PlannedStep(id="s2", tool="document", purpose_tr="Oku", outputs_for=("ozet",)),
        ),
    )
    actions = [
        PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan),
        ToolAgentAction(
            action="web_url", thought_tr="Al", goal_tr="Sayfa", planned_step_id="s1",
            outputs_for=("kaynak",), arguments={"url": url},
        ),
    ]
    if read_it:
        actions.append(
            ToolAgentAction(
                action="document", thought_tr="Oku", goal_tr="Alıntı", planned_step_id="s2",
                outputs_for=("ozet",),
                arguments={"operation": "excerpt", "input_ref": "doc1", "passage_refs": ["doc1:passage:1"]},
            )
        )
    return run_agent(
        f"{url} sayfasını özetle", planner=ScriptedPlanner(actions), runtime=runtime, budget=AgentBudget()
    )


def test_named_source_downloaded_but_never_read_is_not_ok(tmp_path: Path) -> None:
    result = _named_source_run(tmp_path, read_it=False)

    assert result.answer.status is not ExecutionStatus.OK
    assert any(o.error_code == "requested_source_not_used" for o in result.transcript)


def test_named_source_read_into_a_result_allows_answer(tmp_path: Path) -> None:
    assert _named_source_run(tmp_path, read_it=True).answer.status is ExecutionStatus.OK


def test_named_source_extracted_but_answered_from_other_data_is_not_ok(tmp_path: Path) -> None:
    url = "https://fixture.test/named"
    html = (
        "<html><body><table><tr><th>Ay</th><th>Toplam</th></tr>"
        "<tr><td>2024-01</td><td>1.234,5</td></tr></table></body></html>"
    ).encode()
    runtime = make_runtime(
        tmp_path,
        fetcher=SafeFetcher(transport=_Transport(html), test_allowed_urls=frozenset({url})),
    )
    plan = AnalysisPlan(
        question_summary_tr="Kaynaktaki değer",
        deliverables=(
            DeliverableSpec(id="tablo", description_tr="Belge tablosu", kind="table"),
            DeliverableSpec(id="ozet", description_tr="Özet", kind="summary"),
        ),
        steps=(
            PlannedStep(id="s1", tool="web_url", purpose_tr="Al", outputs_for=()),
            PlannedStep(id="s2", tool="document", purpose_tr="Çıkar", outputs_for=("tablo",)),
            PlannedStep(id="s3", tool="document", purpose_tr="Alıntıla", outputs_for=("ozet",)),
        ),
    )
    other_url = "https://fixture.test/other"
    actions = [
        PlanAgentAction(thought_tr="Plan", goal_tr="Plan", plan=plan),
        ToolAgentAction(
            action="web_url", thought_tr="Al", goal_tr="Belge", planned_step_id="s1",
            outputs_for=(), arguments={"url": url},
        ),
        ToolAgentAction(
            action="document", thought_tr="Çıkar", goal_tr="Tablo", planned_step_id="s2",
            outputs_for=("tablo",),
            arguments={"operation": "extract", "input_ref": "doc1", "target": "toplam",
                       "table_id": "table1", "locale": "tr_TR"},
        ),
        ToolAgentAction(
            action="web_url", thought_tr="Başka", goal_tr="Başka", planned_step_id="s1",
            outputs_for=(), arguments={"url": other_url},
        ),
        ToolAgentAction(
            action="document", thought_tr="Alıntı", goal_tr="Özet", planned_step_id="s3",
            outputs_for=("ozet",),
            arguments={"operation": "excerpt", "input_ref": "doc2", "passage_refs": ["doc2:passage:1"]},
        ),
    ]
    runtime.fetcher.test_allowed_urls = frozenset({url, other_url})
    result = run_agent(
        f"{url} tablosundaki toplamı söyle", planner=ScriptedPlanner(actions), runtime=runtime,
        budget=AgentBudget(),
    )

    assert result.answer.status is not ExecutionStatus.OK
    assert any(o.error_code == "requested_source_not_used" for o in result.transcript)


class _MixedQualityExtractor:
    """One good candidate, one with a source_text not in the document, one
    with `fields` not even a dict -- the kind of mixed batch a real model
    call was measured to return live."""

    def extract_fields(self, *, target: str, passages, locale):
        return (
            {
                "fields": {"toplam kredi": "1.234,56"},
                "source_ref": "html/p[1]",
                "source_text": "Toplam kredi 1.234,56 TL",
            },
            {
                "fields": "not-a-dict",
                "source_ref": "html/p[1]",
                "source_text": "Toplam kredi 1.234,56 TL",
            },
            {
                "fields": {"toplam kredi": "9.999,99"},
                "source_ref": "html/p[1]",
                "source_text": "Bu cümle belgede hiç geçmiyor",
            },
        )


class _AllRejectedExtractor:
    def extract_fields(self, *, target: str, passages, locale):
        return (
            {"fields": "not-a-dict", "source_ref": "html/p[1]", "source_text": "x"},
        )


def test_one_unverifiable_candidate_does_not_discard_the_verifiable_ones(tmp_path: Path) -> None:
    store, ref = _published_document(
        tmp_path, b"<html><body><p>Toplam kredi 1.234,56 TL</p></body></html>"
    )

    call = run_document(
        DocumentToolRequest(operation="extract", input_ref="doc1", target="toplam kredi"),
        document_ref=ref,
        store=store,
        run_id="document-test",
        model_extractor=_MixedQualityExtractor(),
    )

    assert call.result.status is ExecutionStatus.OK
    assert call.result.summary["rejected_candidates"] == 2
    assert "2 model çıkarım adayı" in call.result.warnings_tr[0]
    assert call.table is not None
    loaded = store.load(
        ActiveArtifactRef(artifact_id=call.table.artifact_id, version=call.table.version)
    )
    assert len(loaded.rows) == 1
    assert loaded.rows[0]["toplam_kredi"] == "1234.56"
    extraction = loaded.evidence["document_extraction"]
    assert len(extraction["rejected_candidates"]) == 2
    reasons = {item["reason"] for item in extraction["rejected_candidates"]}
    assert reasons == {"fields_alani_okunamadi", "alinti_kaynakta_yok"}


def test_extraction_is_refused_only_when_every_candidate_is_rejected(tmp_path: Path) -> None:
    store, ref = _published_document(
        tmp_path, b"<html><body><p>Toplam kredi 1.234,56 TL</p></body></html>"
    )

    call = run_document(
        DocumentToolRequest(operation="extract", input_ref="doc1", target="toplam kredi"),
        document_ref=ref,
        store=store,
        run_id="document-test",
        model_extractor=_AllRejectedExtractor(),
    )

    assert call.result.status is not ExecutionStatus.OK
    assert call.result.error_code == "extraction_schema_mismatch"
    assert call.table is None


class _TurkishCapitalIExtractor:
    """The source uses undotted capital I (`TOPLAM IŞLEM HACMİ`); the model's
    field name/value use the normal lowercase form -- a real OCR/prompt
    case-mismatch, not a scenario-specific fixture."""

    def extract_fields(self, *, target: str, passages, locale):
        return (
            {
                "fields": {"işlem hacmi": "1.234,56"},
                "source_ref": "html/p[1]",
                "source_text": "TOPLAM IŞLEM HACMİ: 1.234,56 TL",
            },
        )


def test_turkish_capital_i_in_the_source_still_matches_the_quote(tmp_path: Path) -> None:
    store, ref = _published_document(
        tmp_path, "<html><body><p>TOPLAM IŞLEM HACMİ: 1.234,56 TL</p></body></html>".encode()
    )

    call = run_document(
        DocumentToolRequest(operation="extract", input_ref="doc1", target="işlem hacmi"),
        document_ref=ref,
        store=store,
        run_id="document-test",
        model_extractor=_TurkishCapitalIExtractor(),
    )

    assert call.result.status is ExecutionStatus.OK
    assert call.result.summary.get("rejected_candidates") is None


class _ZeroWidthSpaceExtractor:
    """The value the model echoes back contains a zero-width space the
    source text (a PDF text layer) also carries around the number."""

    def extract_fields(self, *, target: str, passages, locale):
        return (
            {
                "fields": {"toplam kredi": "1.234,56"},
                "source_ref": "html/p[1]",
                "source_text": "Toplam kredi 1.​234,56 TL",
            },
        )


def test_a_zero_width_space_around_the_value_still_matches(tmp_path: Path) -> None:
    store, ref = _published_document(
        tmp_path, "<html><body><p>Toplam kredi 1.​234,56 TL</p></body></html>".encode()
    )

    call = run_document(
        DocumentToolRequest(operation="extract", input_ref="doc1", target="toplam kredi"),
        document_ref=ref,
        store=store,
        run_id="document-test",
        model_extractor=_ZeroWidthSpaceExtractor(),
    )

    assert call.result.status is ExecutionStatus.OK
    assert call.result.summary.get("rejected_candidates") is None


def test_a_single_row_table_still_falls_back_to_model_extraction(tmp_path: Path) -> None:
    """A header-only (or otherwise garbage) table is, for extraction
    purposes, the same "nothing structural here" situation `_extract`
    already falls back from when no table exists at all."""

    html = (
        "<html><body><p>Toplam kredi 1.234,56 TL</p>"
        "<table><tr><th>Başlık</th></tr></table></body></html>"
    ).encode()
    store, ref = _published_document(tmp_path, html)

    call = run_document(
        DocumentToolRequest(
            operation="extract", input_ref="doc1", target="toplam kredi", locale="tr_TR"
        ),
        document_ref=ref,
        store=store,
        run_id="document-test",
        model_extractor=_Extractor(),
    )

    assert call.result.status is ExecutionStatus.OK
    assert call.result.summary["source_document"] is not None
    assert call.table is not None


def test_an_explicit_table_id_naming_a_single_row_table_never_falls_back(tmp_path: Path) -> None:
    html = (
        "<html><body><p>Toplam kredi 1.234,56 TL</p>"
        "<table><tr><th>Başlık</th></tr></table></body></html>"
    ).encode()
    store, ref = _published_document(tmp_path, html)

    call = run_document(
        DocumentToolRequest(
            operation="extract", input_ref="doc1", target="toplam kredi", table_id="table1"
        ),
        document_ref=ref,
        store=store,
        run_id="document-test",
        model_extractor=_Extractor(),
    )

    assert call.result.status is ExecutionStatus.INCONCLUSIVE
    assert call.result.error_code == "structured_table_missing"
    assert call.table is None


def test_unqueried_large_link_list_gets_a_narrowing_hint(tmp_path: Path) -> None:
    links = "".join(f'<a href="/f{index}.pdf">Rapor {index}</a>' for index in range(50))
    store, ref = _published_document(tmp_path, f"<html><body>{links}</body></html>".encode())

    call = run_document(
        DocumentToolRequest(operation="inspect", input_ref="doc1", section="links"),
        document_ref=ref,
        store=store,
        run_id="document-test",
    )

    assert call.result.summary["total_matching"] == 50
    assert "ipucu" in call.result.summary
    assert "query" in call.result.summary["ipucu"]


def test_a_queried_or_small_link_list_gets_no_hint(tmp_path: Path) -> None:
    links = "".join(f'<a href="/f{index}.pdf">Rapor {index}</a>' for index in range(50))
    store, ref = _published_document(tmp_path, f"<html><body>{links}</body></html>".encode())

    queried = run_document(
        DocumentToolRequest(operation="inspect", input_ref="doc1", section="links", query="Rapor 1"),
        document_ref=ref,
        store=store,
        run_id="document-test",
    )
    assert "ipucu" not in queried.result.summary

    store2, ref2 = _published_document(
        tmp_path, '<html><body><a href="/f.pdf">Rapor</a></body></html>'.encode()
    )
    small = run_document(
        DocumentToolRequest(operation="inspect", input_ref="doc1", section="links"),
        document_ref=ref2,
        store=store2,
        run_id="document-test",
    )
    assert "ipucu" not in small.result.summary


@dataclass
class _PdfTransport:
    body: bytes

    def get(self, url: str, **kwargs: object) -> TransportResponse:
        del url, kwargs
        return TransportResponse(
            status=200, headers={"content-type": "application/pdf"}, body=self.body
        )


def test_an_unruled_official_pdf_table_extracts_without_the_model(tmp_path: Path) -> None:
    """G14 live: Borsa İstanbul's gold report has no ruling lines, PyMuPDF's
    default table finder saw nothing, and every run fell back to model field
    extraction (`extraction_empty`, bad JSON). The table is now read from
    text alignment, cell by cell, with no extractor configured at all."""

    body = (Path(__file__).resolve().parents[1] / "fixtures/web/q18_kmp_au_official.pdf").read_bytes()
    url = "https://fixture.test/altin.pdf"
    store = ArtifactStore(tmp_path, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp")
    fetched = run_web_url(
        WebUrlArgs(url=url, expected_content_hint="pdf"),
        fetcher=SafeFetcher(transport=_PdfTransport(body), test_allowed_urls=frozenset({url})),
        store=store,
        run_id="document-test",
    )
    assert fetched.artifact is not None, fetched.result

    extracted = run_document(
        DocumentToolRequest(
            operation="extract", input_ref="doc1", target="aylık altın işlemleri", locale="tr_TR"
        ),
        document_ref=fetched.artifact.ref,
        store=store,
        run_id="document-test",
        model_extractor=None,
    )

    assert extracted.result.status is ExecutionStatus.OK, extracted.result
    loaded = store.load(
        ActiveArtifactRef(artifact_id=extracted.table.artifact_id, version=extracted.table.version)
    )
    assert loaded.columns[0] == "ay_month"
    assert any("hacim_volume_tl" in column for column in loaded.columns)
    months = [row["ay_month"] for row in loaded.rows]
    assert months[0] == "Ocak / January" and months[-1] == "TOPLAM / TOTAL"
    total = loaded.rows[-1]
    assert float(total[loaded.columns[1]]) == 614_671_873_305
    assert loaded.evidence["document_extraction"]["method"] == "parsed_table_cells"
    assert loaded.evidence["document_extraction"]["cell_status_counts"]["model_extracted"] == 0
    # The source's own TOTAL row is named, so an aggregate can leave it out.
    assert extracted.result.summary["toplam_satirlari"] == [
        {"satir": len(loaded.rows), "etiket": "TOPLAM / TOTAL"}
    ]
    assert any("iki kez sayılır" in warning for warning in extracted.result.warnings_tr)


def test_a_label_value_pdf_does_not_become_an_aligned_table() -> None:
    from peanottsmor.web.parsers import parse_pdf

    body = (Path(__file__).resolve().parents[1] / "fixtures/web/q18_kmp_gold_synthetic.pdf").read_bytes()
    parsed = parse_pdf(body)

    assert parsed.tables == ()
    assert parsed.metadata["text_aligned_tables"] == []


def test_a_dash_is_a_missing_cell_and_an_all_dash_column_is_named(tmp_path: Path) -> None:
    # The shape of TCMB's one-week repo table: day-first dates, a dot decimal
    # on a Turkish page, and a "Borç Alma" column that is "-" in every row.
    html = (
        "<html><body><table>"
        "<tr><th>Tarih</th><th>Borç Alma</th><th>Borç Verme</th></tr>"
        "<tr><td>24.10.2025</td><td>-</td><td>39.50</td></tr>"
        "<tr><td>12.12.2025</td><td>-</td><td>38.00</td></tr>"
        "</table></body></html>"
    ).encode()
    store, ref = _published_document(tmp_path, html)

    call = run_document(
        DocumentToolRequest(
            operation="extract", input_ref="doc1", target="politika faizi", table_id="table1",
            locale="tr_TR",
        ),
        document_ref=ref,
        store=store,
        run_id="document-test",
    )

    assert call.result.status is ExecutionStatus.OK
    assert call.result.summary["bos_sutunlar"] == ["borc_alma"]
    loaded = store.load(
        ActiveArtifactRef(artifact_id=call.table.artifact_id, version=call.table.version)
    )
    assert [float(row["borc_verme"]) for row in loaded.rows] == [39.5, 38.0]
    assert [row["tarih"] for row in loaded.rows] == ["2025-10-24", "2025-12-12"]
    assert all(row["borc_alma"] in (None, "") for row in loaded.rows)


@pytest.mark.parametrize("dash", ["-", "—", "..."])
def test_dash_placeholders_are_missing_not_text(dash: str) -> None:
    assert _normalise_value(dash, "tr_TR") == (None, "missing")
