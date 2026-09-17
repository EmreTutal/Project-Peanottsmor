from __future__ import annotations

import os
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from peanottsmor.analytics.recipes.analyze_bist_gold_web import (
    MAX_LINKED_PDF_FETCHES,
    PLAN_VERIFIER_IDS,
    REQUIREMENT_ID,
    SCRIPT_REF,
    AnalyzeBistGoldWebParams,
    Params,
    analyze_bist_gold_web,
    handler,
    select_official_gold_pdf_urls,
    using_fetcher,
)
from peanottsmor.contracts import ArtifactRef, SourceLocation
from peanottsmor.contracts.common import AssertionStatus
from peanottsmor.evidence import add_required_caveats, render_verified_payload
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.scripts.spec import ExecutionContext, ScriptExecutionError
from peanottsmor.verification import verify_recipe_payload
from peanottsmor.verification.base import VerificationInput
from peanottsmor.verification.common import verify_evidence_binding
from peanottsmor.verification.series import verify_series_binding
from peanottsmor.verification.web_bist import (
    DIRECTION_RECOMPUTED_ID,
    DOCUMENT_PERIOD_ID,
    EVDS_ALIGNMENT_ID,
    EXTRACTION_RECOMPUTED_ID,
    FIELDS_AND_UNITS_ID,
    verify_direction_recomputed,
    verify_document_period,
    verify_evds_alignment,
    verify_extraction_recomputed,
    verify_fields_and_units,
)
from peanottsmor.web.errors import WebError
from peanottsmor.web.extractors.bist_gold import (
    SCRIPT_REF as EXTRACTOR_REF,
    BistGoldTransactionsExtractor,
    _parse_tr_number,
)
from peanottsmor.web.fetch import SafeFetcher, TransportResponse
from peanottsmor.web.parsers import parse_html, parse_pdf


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "web"
LANDING_URL = (
    "https://www.borsaistanbul.com/veriler/"
    "kiymetli-madenler-ve-kiymetli-taslar-piyasasi/piyasa-verileri"
)
PDF_URL = "https://www.borsaistanbul.com/dosyalar/kmtp/veriler/kmp_au.pdf"
OLDER_PDF_URL = "https://www.borsaistanbul.com/dosyalar/kmtp/veriler/kmp_zz_old.pdf"
NEWER_NAME_PDF_URL = "https://www.borsaistanbul.com/dosyalar/kmtp/veriler/kmp_aa.pdf"

# Synthetic quantity path: down, while pinned EVDS BIST gold is up 6160 → 7150.
JULY_QUANTITY = 120
AUGUST_QUANTITY = 90
JULY_TL, JULY_USD, JULY_EUR = 1000, 200, 50
AUGUST_TL, AUGUST_USD, AUGUST_EUR = 1100, 210, 55

WEB_VERIFIERS = (
    verify_document_period,
    verify_fields_and_units,
    verify_evds_alignment,
    verify_direction_recomputed,
    verify_extraction_recomputed,
)


@dataclass
class FakeTransport:
    responses: dict[str, TransportResponse]
    calls: list[str] | None = None

    def get(self, url: str, **kwargs: object) -> TransportResponse:
        del kwargs
        if self.calls is not None:
            self.calls.append(url)
        return self.responses[url]


def _response(body: bytes, content_type: str) -> TransportResponse:
    return TransportResponse(status=200, headers={"content-type": content_type}, body=body)


def _gold_lines(
    *,
    report_period: str,
    rows: tuple[tuple[str, int, int, int, int], ...],
) -> tuple[str, ...]:
    lines = [
        "KIYMETLİ MADENLER PİYASASI ALTIN İŞLEM VERİLERİ",
        f"Rapor dönemi: {report_period}",
    ]
    for period, quantity, tl_volume, usd_volume, eur_volume in rows:
        lines.extend(
            (
                f"Dönem: {period}",
                f"İşlem miktarı: {quantity} kg",
                f"İşlem hacmi TL: {tl_volume}",
                f"İşlem hacmi USD: {usd_volume}",
                f"İşlem hacmi EUR: {eur_volume}",
            )
        )
    return tuple(lines)


def synthetic_gold_pdf(
    *,
    report_period: str = "2026 Temmuz–Ağustos",
    rows: tuple[tuple[str, int, int, int, int], ...] | None = None,
    extra_lines: tuple[str, ...] = (),
) -> bytes:
    pymupdf = pytest.importorskip("pymupdf")
    if rows is None:
        rows = (
            ("2026-07", JULY_QUANTITY, JULY_TL, JULY_USD, JULY_EUR),
            ("2026-08", AUGUST_QUANTITY, AUGUST_TL, AUGUST_USD, AUGUST_EUR),
        )
    document = pymupdf.open()
    page = document.new_page()
    for index, line in enumerate(_gold_lines(report_period=report_period, rows=rows) + extra_lines):
        top = 40 + index * 22
        page.insert_htmlbox(pymupdf.Rect(40, top, 560, top + 20), line)
    content = document.tobytes()
    document.close()
    return content


def unlabeled_numbers_pdf() -> bytes:
    pymupdf = pytest.importorskip("pymupdf")
    document = pymupdf.open()
    page = document.new_page()
    page.insert_htmlbox(
        pymupdf.Rect(40, 40, 500, 200),
        "Unrelated numbers 11 22 33 120 90 1000 200 50",
    )
    content = document.tobytes()
    document.close()
    return content


def missing_eur_label_pdf() -> bytes:
    pymupdf = pytest.importorskip("pymupdf")
    document = pymupdf.open()
    page = document.new_page()
    lines = (
        "KIYMETLİ MADENLER PİYASASI ALTIN İŞLEM VERİLERİ",
        "Rapor dönemi: 2026 Temmuz–Ağustos",
        "Dönem: 2026-07",
        "İşlem miktarı: 120 kg",
        "İşlem hacmi TL: 1000",
        "İşlem hacmi USD: 200",
        "Hacim 50",
    )
    for index, line in enumerate(lines):
        top = 40 + index * 22
        page.insert_htmlbox(pymupdf.Rect(40, top, 560, top + 20), line)
    content = document.tobytes()
    document.close()
    return content


def _artifact() -> ArtifactRef:
    return ArtifactRef(
        artifact_id="doc_q18",
        version=1,
        kind="document",
        relative_path="data/artifacts/doc_q18/v0001/document.bin",
        media_type="application/pdf",
        sha256="b" * 64,
    )


def _source(url: str = PDF_URL) -> SourceLocation:
    return SourceLocation(
        url=url,
        sha256="b" * 64,
        fetched_at=datetime(2026, 9, 17, tzinfo=UTC),
        extraction_method="pdf_text",
    )


def _landing_html() -> bytes:
    return (FIXTURES / "q18_kmp_landing.html").read_bytes()


def _fetcher(
    pdf: bytes,
    *,
    html: bytes | None = None,
    extra: dict[str, TransportResponse] | None = None,
) -> SafeFetcher:
    responses = {
        LANDING_URL: _response(html if html is not None else _landing_html(), "text/html"),
        PDF_URL: _response(pdf, "application/pdf"),
    }
    if extra:
        responses.update(extra)
    return SafeFetcher(
        transport=FakeTransport(responses),
        test_allowed_urls=frozenset(responses),
    )


def _payload(pdf: bytes | None = None, **fetcher_kwargs: object):
    with using_fetcher(
        _fetcher(pdf if pdf is not None else synthetic_gold_pdf(), **fetcher_kwargs)
    ):
        return analyze_bist_gold_web(
            Params(),
            ExecutionContext(repo_root=ROOT),
        )


def _input(payload, *, rows=None, summary=None, evidence=None) -> VerificationInput:
    return VerificationInput(
        run_id="run_q18",
        script_ref=SCRIPT_REF,
        arguments={"landing_url": LANDING_URL},
        table_rows=tuple(dict(row) for row in (rows if rows is not None else payload.table_rows)),
        summary=dict(summary if summary is not None else payload.result.summary),
        evidence=dict(evidence if evidence is not None else payload.evidence),
        sources=tuple(payload.result.sources),
    )


def test_exports_and_handler_alias() -> None:
    assert SCRIPT_REF.script_id == "analyze_bist_gold_web"
    assert SCRIPT_REF.version == "1.0.0"
    assert Params is AnalyzeBistGoldWebParams
    assert handler is analyze_bist_gold_web
    assert REQUIREMENT_ID == "R_web_bist_gold_table"
    assert PLAN_VERIFIER_IDS == (
        DOCUMENT_PERIOD_ID,
        FIELDS_AND_UNITS_ID,
        EVDS_ALIGNMENT_ID,
        DIRECTION_RECOMPUTED_ID,
        EXTRACTION_RECOMPUTED_ID,
        "common.evidence_binding",
        "common.series_binding",
    )
    assert EXTRACTOR_REF.script_id == "bist_gold_transactions"


def test_link_policy_keeps_reviewed_kmp_pdf_in_document_order() -> None:
    parsed = parse_html(_landing_html(), source_url=LANDING_URL)
    assert "https://evil.example/kmp_au.pdf" in parsed.links
    assert select_official_gold_pdf_urls(parsed.links) == (PDF_URL,)


def test_recipe_rejects_unreviewed_landing_before_fetch() -> None:
    fetcher = SafeFetcher(
        transport=FakeTransport({}, calls=[]),
        test_allowed_urls=frozenset({"https://example.com/landing"}),
    )
    with using_fetcher(fetcher), pytest.raises(ScriptExecutionError) as caught:
        analyze_bist_gold_web(
            Params(landing_url="https://example.com/landing"),
            ExecutionContext(repo_root=ROOT),
        )
    assert caught.value.error_code == "source_policy_unresolved"
    assert fetcher.transport.calls == []


def test_link_policy_caps_pdf_fetches_to_workflow_budget() -> None:
    links = tuple(
        f"https://www.borsaistanbul.com/dosyalar/kmtp/kmp_au_{index}.pdf"
        for index in range(5)
    )
    assert select_official_gold_pdf_urls(links) == links[:MAX_LINKED_PDF_FETCHES]
    assert MAX_LINKED_PDF_FETCHES == 2


def test_recipe_rejects_pdf_redirect_outside_reviewed_source() -> None:
    redirected = "https://example.com/kmp_au.pdf"
    fetcher = _fetcher(
        synthetic_gold_pdf(),
        extra={
            PDF_URL: TransportResponse(
                status=302,
                headers={"location": redirected},
                body=b"",
            ),
            redirected: _response(synthetic_gold_pdf(), "application/pdf"),
        },
    )

    with using_fetcher(fetcher), pytest.raises(ScriptExecutionError) as caught:
        analyze_bist_gold_web(Params(), ExecutionContext(repo_root=ROOT))

    assert caught.value.error_code == "source_policy_unresolved"


def test_turkish_grouped_numbers_are_not_read_as_decimal_fractions() -> None:
    assert _parse_tr_number("1.234") == 1234
    assert str(_parse_tr_number("1.234.567,89")) == "1234567.89"


def test_extractor_binds_labels_units_and_page_locators() -> None:
    parsed = parse_pdf(synthetic_gold_pdf())
    dataset = BistGoldTransactionsExtractor().extract(
        parsed, document_artifact=_artifact(), source=_source()
    )
    assert dataset.schema_id == "web.bist_gold_transactions.v1"
    by_field = {(value.period, value.field_id): value for value in dataset.values}
    report = by_field[("2026-07/2026-08", "report_period")]
    assert report.source.locator == "page[1]/text[2]"
    quantity = by_field[("2026-08", "quantity")]
    assert quantity.normalized_value == AUGUST_QUANTITY
    assert quantity.unit == "kg"
    assert quantity.measure_type.value == "flow"
    assert quantity.source.page == 1
    assert quantity.source.locator == "page[1]/text[9]"
    assert quantity.extractor_ref == EXTRACTOR_REF
    tl = by_field[("2026-07", "volume_tl")]
    assert tl.currency == "TRY"
    assert tl.unit == "TL"
    usd = by_field[("2026-07", "volume_usd")]
    assert usd.currency == "USD"
    assert usd.normalized_value == JULY_USD


def test_committed_fixture_pdf_extracts() -> None:
    content = (FIXTURES / "q18_kmp_gold_synthetic.pdf").read_bytes()
    dataset = BistGoldTransactionsExtractor().extract(
        parse_pdf(content), document_artifact=_artifact(), source=_source()
    )
    months = {value.period for value in dataset.values if value.field_id == "quantity"}
    assert months == {"2026-07", "2026-08"}
    assert any(value.field_id == "report_period" for value in dataset.values)


def test_committed_official_pdf_extracts_labeled_table() -> None:
    import hashlib

    content = (FIXTURES / "q18_kmp_au_official.pdf").read_bytes()
    assert hashlib.sha256(content).hexdigest() == (
        "b1b5dbce86659e70d3186ba22e5414e1df44eb7d777d3b36cf963f76072f5831"
    )
    dataset = BistGoldTransactionsExtractor().extract(
        parse_pdf(content), document_artifact=_artifact(), source=_source()
    )
    by_field = {(value.period, value.field_id): value for value in dataset.values}
    assert by_field[("2026-01/2026-08", "report_period")].normalized_value == "2026-01/2026-08"
    quantity = by_field[("2026-08", "quantity")]
    assert quantity.normalized_value == 18696
    assert quantity.unit == "kg"
    assert quantity.source.locator == "page[1]/text[21]"
    assert by_field[("2026-08", "volume_tl")].normalized_value == 42_923_527_122
    assert by_field[("2026-07", "quantity")].normalized_value == 26166
    months = {value.period for value in dataset.values if value.field_id == "quantity"}
    assert months == {
        "2026-01",
        "2026-02",
        "2026-03",
        "2026-04",
        "2026-05",
        "2026-06",
        "2026-07",
        "2026-08",
    }
    assert "2026-09" not in months


def test_official_pdf_binds_columns_by_header_x_not_text_order() -> None:
    import re

    parsed = parse_pdf((FIXTURES / "q18_kmp_au_official.pdf").read_bytes())
    number = re.compile(r"[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?")
    blocks = [dict(item) for item in parsed.metadata["text_blocks"]]
    scrambled = False
    for item in blocks:
        text = str(item.get("text", ""))
        if not text.casefold().startswith("ağustos"):
            continue
        matches = list(number.finditer(text))
        tokens = [match.group(0) for match in matches]
        assert len(tokens) == 10
        reversed_tokens = list(reversed(tokens))
        assert reversed_tokens != tokens
        rewritten = text
        for match, replacement in zip(reversed(matches), tokens, strict=True):
            rewritten = rewritten[: match.start()] + replacement + rewritten[match.end() :]
        item["text"] = rewritten
        scrambled = True
    assert scrambled
    tampered = replace(
        parsed,
        metadata={**parsed.metadata, "text_blocks": blocks},
    )
    dataset = BistGoldTransactionsExtractor().extract(
        tampered, document_artifact=_artifact(), source=_source()
    )
    by_field = {(value.period, value.field_id): value for value in dataset.values}
    assert by_field[("2026-08", "quantity")].normalized_value == 18696
    assert by_field[("2026-08", "volume_tl")].normalized_value == 42_923_527_122


def test_official_pdf_refuses_without_word_positions() -> None:
    parsed = parse_pdf((FIXTURES / "q18_kmp_au_official.pdf").read_bytes())
    stripped = replace(
        parsed,
        metadata={key: value for key, value in parsed.metadata.items() if key != "words"},
    )
    with pytest.raises(WebError) as error:
        BistGoldTransactionsExtractor().extract(
            stripped, document_artifact=_artifact(), source=_source()
        )
    assert error.value.error_code == "extraction_schema_mismatch"
    assert "etiket konumuna" in str(error.value).casefold()


def test_official_pdf_rejects_duplicate_month_rows() -> None:
    parsed = parse_pdf((FIXTURES / "q18_kmp_au_official.pdf").read_bytes())
    blocks = [dict(item) for item in parsed.metadata["text_blocks"]]
    august = next(
        item for item in blocks if str(item.get("text", "")).lower().startswith("ağustos")
    )
    duplicate = dict(august)
    duplicate["locator"] = "page[1]/text[999]"
    duplicate["text"] = str(duplicate["text"]).replace("18.696", "99.999")
    tampered = replace(
        parsed,
        metadata={**parsed.metadata, "text_blocks": [*blocks, duplicate]},
    )

    with pytest.raises(WebError) as error:
        BistGoldTransactionsExtractor().extract(
            tampered, document_artifact=_artifact(), source=_source()
        )
    assert error.value.error_code == "extraction_schema_mismatch"
    assert "Yinelenen" in str(error.value)


def test_official_pdf_recipe_aligns_overlap_to_evds() -> None:
    payload = _payload((FIXTURES / "q18_kmp_au_official.pdf").read_bytes())
    assert [row["period"] for row in payload.table_rows] == ["2026-07", "2026-08"]
    first, last = payload.table_rows
    assert first["quantity"] == 26166
    assert last["quantity"] == 18696
    assert last["quantity_unit"] == "kg"
    assert last["volume_tl"] == 42_923_527_122
    assert last["price_direction"] == "up"
    assert last["quantity_direction"] == "down"
    assert payload.result.summary["directions_same"] is False
    assert payload.result.summary["report_period"] == "2026-01/2026-08"
    assert payload.evidence["document_sha256"] == (
        "b1b5dbce86659e70d3186ba22e5414e1df44eb7d777d3b36cf963f76072f5831"
    )
    import hashlib as _hashlib
    import base64 as _base64

    stored = _base64.b64decode(payload.evidence["document_base64"])
    assert _hashlib.sha256(stored).hexdigest() == payload.evidence["document_sha256"]
    assert payload.evidence["value_locators"]["2026-08:quantity"]
    assert last["quantity_locator"] == "page[1]/text[21]"
    assert payload.evidence["parser_ref"]["script_id"] == "pdf_text"
    assert payload.evidence["extractor_ref"]["script_id"] == "bist_gold_transactions"


def test_recipe_rejects_duplicate_month_fields_defensively() -> None:
    duplicated = synthetic_gold_pdf(
        rows=(
            ("2026-07", JULY_QUANTITY, JULY_TL, JULY_USD, JULY_EUR),
            ("2026-08", AUGUST_QUANTITY, AUGUST_TL, AUGUST_USD, AUGUST_EUR),
            ("2026-08", 99999, AUGUST_TL, AUGUST_USD, AUGUST_EUR),
        )
    )
    with pytest.raises(ScriptExecutionError) as error:
        _payload(duplicated)
    assert error.value.error_code == "extraction_schema_mismatch"


def test_missing_labels_and_unlabeled_numbers_are_schema_mismatch() -> None:
    extractor = BistGoldTransactionsExtractor()
    with pytest.raises(WebError) as unlabeled:
        extractor.extract(
            parse_pdf(unlabeled_numbers_pdf()),
            document_artifact=_artifact(),
            source=_source(),
        )
    assert unlabeled.value.error_code == "extraction_schema_mismatch"
    with pytest.raises(WebError) as missing_eur:
        extractor.extract(
            parse_pdf(missing_eur_label_pdf()),
            document_artifact=_artifact(),
            source=_source(),
        )
    assert missing_eur.value.error_code == "extraction_schema_mismatch"


def test_recipe_table_units_directions_and_evds_series() -> None:
    payload = _payload()
    assert [row["period"] for row in payload.table_rows] == ["2026-07", "2026-08"]
    first, last = payload.table_rows
    assert first["quantity"] == JULY_QUANTITY
    assert last["quantity"] == AUGUST_QUANTITY
    assert first["quantity_unit"] == last["quantity_unit"] == "kg"
    assert first["volume_tl_unit"] == "TL"
    assert first["volume_usd_unit"] == "USD"
    assert first["volume_eur_unit"] == "EUR"
    assert first["evds_price_unit"] == "TL/gr"
    assert last["price_direction"] == "up"
    assert last["quantity_direction"] == "down"
    assert payload.result.summary["directions_same"] is False
    assert payload.evidence["series_ids"] == ["evds.bist_gold_close.try_per_gram"]
    assert "gram_gold" not in str(payload.evidence)
    assert payload.evidence["selection_rule"] == "extracted_report_period"
    assert payload.evidence["document_sha256"] == payload.result.summary["document_sha256"]
    assert payload.result.sources == [LANDING_URL, PDF_URL]
    assert all(source.startswith("https://") for source in payload.result.sources)
    assert "neden oldu" not in payload.answer_tr.casefold()
    assert "Nedensellik iddiası yoktur" in payload.answer_tr
    assert str(JULY_QUANTITY) in payload.answer_tr
    assert str(AUGUST_QUANTITY) in payload.answer_tr


def test_independent_verifiers_and_evidence_binding_pass() -> None:
    payload = _payload()
    data = _input(payload)
    for verifier in WEB_VERIFIERS:
        check = verifier(data)
        assert check.status is AssertionStatus.PASSED, (check.verifier_id, check.observed)
    evidence = verify_evidence_binding(data)
    assert evidence.status is AssertionStatus.PASSED
    series = verify_series_binding(data)
    assert series.status is AssertionStatus.PASSED
    extraction = verify_extraction_recomputed(data)
    assert extraction.status is AssertionStatus.PASSED


def test_extraction_recomputed_fails_on_table_tamper() -> None:
    payload = _payload((FIXTURES / "q18_kmp_au_official.pdf").read_bytes())
    rows = [dict(row) for row in payload.table_rows]
    rows[-1]["quantity"] = 1
    check = verify_extraction_recomputed(_input(payload, rows=rows))
    assert check.status is AssertionStatus.FAILED
    assert check.failure_code == "extraction_recompute_failed"


def test_extraction_recomputed_fails_without_document_bytes() -> None:
    payload = _payload()
    evidence = dict(payload.evidence)
    evidence.pop("document_base64")
    check = verify_extraction_recomputed(_input(payload, evidence=evidence))
    assert check.status is AssertionStatus.FAILED
    assert check.failure_code == "document_integrity_failed"


def test_registered_plan_renders_a_verified_comparison() -> None:
    payload = add_required_caveats(_payload())
    template = PLAN_TEMPLATES[SCRIPT_REF.script_id]
    report = verify_recipe_payload(
        run_id="run_q18_registry",
        script_ref=SCRIPT_REF,
        arguments={"landing_url": LANDING_URL},
        payload=payload,
        verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids,
    )
    assert report.safe_to_synthesize
    rendered = render_verified_payload(payload, report)
    assert "Nedensellik iddiası yoktur" in rendered.answer_tr
    assert "aynı değildir" in rendered.answer_tr
    assert str(JULY_QUANTITY) in rendered.answer_tr
    assert str(AUGUST_QUANTITY) in rendered.answer_tr


def test_orchestrator_publishes_verified_gold_table(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pytest.importorskip("langgraph")
    pytest.importorskip("langgraph.checkpoint.sqlite")

    import importlib

    from peanottsmor.contracts import ExecuteSelection, ExecutionStatus, QuestionRequest
    from peanottsmor.evidence import ArtifactStore
    from peanottsmor.llm import SelectorOutcome
    from peanottsmor.orchestration import answer_question
    from peanottsmor.scripts.registry import build_registry

    q18_mod = importlib.import_module(
        "peanottsmor.analytics.recipes.analyze_bist_gold_web"
    )
    pdf = (FIXTURES / "q18_kmp_au_official.pdf").read_bytes()
    monkeypatch.setattr(q18_mod, "SafeFetcher", lambda *args, **kwargs: _fetcher(pdf))

    class FixedSelector:
        def select(self, request, descriptors, active_metadata):
            del request, descriptors, active_metadata
            return SelectorOutcome(
                ExecuteSelection(
                    decision="execute",
                    script_ref=SCRIPT_REF,
                    arguments={"landing_url": LANDING_URL},
                )
            )

    store = ArtifactStore(
        ROOT, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp"
    )
    answer = answer_question(
        QuestionRequest(
            question_tr="Borsa İstanbul altın işlemleri PDF'ini EVDS ile karşılaştır"
        ),
        selector=FixedSelector(),
        registry=build_registry(),
        artifact_store=store,
        repo_root=ROOT,
        database_path=tmp_path / "orchestrator.sqlite3",
        session_id="sess_q18",
        run_id="run_q18_orch",
    )
    assert answer.status is ExecutionStatus.OK
    assert "18696" in answer.answer_tr
    assert "26166" in answer.answer_tr
    assert "Nedensellik iddiası yoktur" in answer.answer_tr


def test_unit_swap_fails_fields_and_units() -> None:
    payload = _payload()
    rows = [dict(row) for row in payload.table_rows]
    for row in rows:
        row["volume_tl"] = row["volume_usd"]
        row["volume_tl_unit"] = "USD"
    check = verify_fields_and_units(_input(payload, rows=rows))
    assert check.status is AssertionStatus.FAILED
    assert check.failure_code == "fields_units_invalid"


def test_period_shift_fails_document_period_or_alignment() -> None:
    payload = _payload()
    rows = [dict(row) for row in payload.table_rows]
    rows[0]["period"] = "2026-05"
    rows[0]["month_start"] = "2026-05-01"
    rows[1]["period"] = "2026-06"
    rows[1]["month_start"] = "2026-06-01"
    data = _input(payload, rows=rows)
    period_check = verify_document_period(data)
    align_check = verify_evds_alignment(data)
    assert period_check.status is AssertionStatus.FAILED
    assert align_check.status is AssertionStatus.FAILED
    assert period_check.failure_code == "document_period_mismatch"
    assert align_check.failure_code == "evds_alignment_failed"


def test_direction_summary_tamper_is_caught() -> None:
    payload = _payload()
    summary = dict(payload.result.summary)
    summary["quantity_direction"] = "up"
    summary["directions_same"] = True
    check = verify_direction_recomputed(_input(payload, summary=summary))
    assert check.status is AssertionStatus.FAILED
    assert check.failure_code == "direction_mismatch"


def test_latest_pdf_is_chosen_by_extracted_period_not_filename() -> None:
    older = synthetic_gold_pdf(
        report_period="2026 Mayıs–Haziran",
        rows=(
            ("2026-05", 200, 800, 100, 10),
            ("2026-06", 180, 900, 110, 11),
        ),
    )
    newer = synthetic_gold_pdf()
    html = b"""<!doctype html><html><body>
    <a href="/dosyalar/kmtp/veriler/kmp_zz_old.pdf">eski</a>
    <a href="/dosyalar/kmtp/veriler/kmp_aa.pdf">yeni donem</a>
    </body></html>"""
    fetcher = _fetcher(
        newer,
        html=html,
        extra={
            OLDER_PDF_URL: _response(older, "application/pdf"),
            NEWER_NAME_PDF_URL: _response(newer, "application/pdf"),
        },
    )
    with using_fetcher(fetcher):
        payload = analyze_bist_gold_web(
            AnalyzeBistGoldWebParams(landing_url=LANDING_URL),
            ExecutionContext(repo_root=ROOT),
        )
    assert payload.evidence["pdf_url"] == NEWER_NAME_PDF_URL
    assert payload.result.summary["latest_period"] == "2026-08"
    assert payload.result.summary["selection_rule"] == "extracted_report_period"
    assert max(OLDER_PDF_URL, NEWER_NAME_PDF_URL) == OLDER_PDF_URL


def test_recipe_refuses_missing_labels_without_numeric_fallback() -> None:
    with pytest.raises(ScriptExecutionError) as caught:
        _payload(unlabeled_numbers_pdf())
    assert caught.value.error_code == "extraction_schema_mismatch"


@pytest.mark.skipif(os.environ.get("PEANOTTSMOR_LIVE_Q18") != "1", reason="live Q18 off")
def test_live_bist_smoke() -> None:
    pytest.importorskip("pymupdf")
    payload = analyze_bist_gold_web(Params(), ExecutionContext(repo_root=ROOT))
    assert payload.table_rows
    last = payload.table_rows[-1]
    assert last["quantity_unit"] == "kg"
    assert last["volume_tl_unit"] == "TL"
    assert last["volume_usd_unit"] == "USD"
    assert last["volume_eur_unit"] == "EUR"
    assert last["period"]
    assert last["quantity"]
    assert last["volume_tl"]
    assert last["price_direction"] in {"up", "down", "unchanged"}
    assert last["quantity_direction"] in {"up", "down", "unchanged"}
    assert payload.evidence["series_ids"] == ["evds.bist_gold_close.try_per_gram"]
    assert payload.evidence["document_sha256"]
    assert payload.result.summary["document_sha256"] == payload.evidence["document_sha256"]
    assert all(str(source).startswith("https://") for source in payload.result.sources)
    input_data = _input(payload)
    for verifier in WEB_VERIFIERS:
        check = verifier(input_data)
        assert check.status is AssertionStatus.PASSED, (verifier.__name__, check.failure_code, check.observed)
