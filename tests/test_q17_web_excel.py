"""Q17: BDDK monthly Excel stocks cannot be published as new originations."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
import hashlib
import inspect
import io
import os
import re
import ssl
import zipfile

import pytest

from peanottsmor.analytics.recipes.extract_bddk_monthly_web import (
    ANSWER_TR,
    OFFICIAL_BDDK_MONTHLY_EXCEL_URL,
    PLAN_VERIFIER_IDS,
    REQUIREMENT_ID,
    REVIEWED_FETCH_LIMITS,
    SCRIPT_REF,
    ExtractBddkMonthlyWebParams,
    extract_bddk_monthly_web,
)
from peanottsmor.contracts import (
    ArtifactRef,
    AssertionStatus,
    ExecutionStatus,
    MeasureType,
    SourceLocation,
    VerificationReport,
)
from peanottsmor.evidence import add_required_caveats
from peanottsmor.orchestration.engine import PLAN_TEMPLATES
from peanottsmor.scripts.spec import ExecutionContext, ScriptExecutionError
from peanottsmor.verification import verify_recipe_payload
from peanottsmor.verification.base import VerificationInput
from peanottsmor.verification.common import verify_evidence_binding
from peanottsmor.verification.web_bddk import (
    DOCUMENT_INTEGRITY_ID,
    MEASURE_SEMANTICS_ID,
    PERIOD_CELLS_ID,
    verify_document_integrity,
    verify_measure_semantics,
    verify_period_cells,
)
from peanottsmor.web.errors import WebError
from peanottsmor.web.extractors.bddk_monthly import (
    EXTRACTOR_SPEC,
    SCRIPT_REF as EXTRACTOR_REF,
    BddkMonthlyExtractor,
)
from peanottsmor.web.fetch import SafeFetcher, TransportResponse
from peanottsmor.web.parsers import parse_xlsx
from peanottsmor.web.tls import TlsTrustPolicy

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_XLSX = ROOT / "tests" / "fixtures" / "web" / "q17_bddk_monthly_stock.xlsx"
REVIEWED_CA = ROOT / "config" / "web" / "globalsign-rsa-ov-ssl-ca-2018.pem"
REVIEWED_CA_SHA256 = "20ab099881f1a46dd93b360ba3fd28fba95d37e36067e85e79db0ede29a5e963"
FIXTURE_URL = "https://fixture.test/bddk-monthly.xlsx"
STOCK_VALUES = tuple(1010 + 10 * (month - 1) for month in range(1, 13))
PERIODS = tuple(f"2024-{month:02d}" for month in range(1, 13))


def _col(index: int) -> str:
    letters = ""
    remaining = index
    while remaining:
        remaining, rem = divmod(remaining - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def _xml_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _cell_xml(ref: str, value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        text = _xml_escape(str(value))
        return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'
    return f'<c r="{ref}"><v>{value}</v></c>'


def build_stock_xlsx(
    *,
    sheet: str = "Aylik",
    layout: str = "wide",
    periods: tuple[str, ...] = PERIODS,
    values: tuple[int, ...] = STOCK_VALUES,
    row_label: str = "Konut kredileri",
    note: str = "Seri: stok / ay sonu bakiye (milyon TL)",
    junk_leading: bool = True,
) -> bytes:
    rows: list[tuple[int, list[tuple[str, object]]]] = []
    if layout == "wide":
        header: list[tuple[str, object]] = []
        data: list[tuple[str, object]] = []
        offset = 4 if junk_leading else 1
        if junk_leading:
            header.extend([("A1", "Gizli"), ("B1", "X"), ("C1", "Y")])
            data.extend([("A2", 999), ("B2", 888), ("C2", 777)])
            header.append((f"{_col(offset)}1", "Kalem"))
            data.append((f"{_col(offset)}2", row_label))
        else:
            header.append(("A1", "Kalem"))
            data.append(("A2", row_label))
        start = offset + 1 if junk_leading else 2
        for index, (period, value) in enumerate(zip(periods, values, strict=True)):
            col = _col(start + index)
            header.append((f"{col}1", period))
            data.append((f"{col}2", value))
        rows.append((1, header))
        rows.append((2, data))
        rows.append((3, [("A3", note)]))
    elif layout == "tall":
        rows.append((1, [("A1", "Dönem"), ("B1", row_label)]))
        for index, (period, value) in enumerate(zip(periods, values, strict=True), start=2):
            rows.append((index, [(f"A{index}", period), (f"B{index}", value)]))
        note_row = len(values) + 2
        rows.append((note_row, [(f"A{note_row}", note)]))
    else:
        raise ValueError(layout)

    sheet_body = []
    for row_number, cells in rows:
        inner = "".join(_cell_xml(ref, value) for ref, value in cells)
        sheet_body.append(f'<row r="{row_number}">{inner}</row>')
    sheet_xml = (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_body)}</sheetData></worksheet>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "xl/workbook.xml",
            (
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                f'<sheets><sheet name="{_xml_escape(sheet)}" sheetId="1" r:id="rId1"/>'
                "</sheets></workbook>"
            ),
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            (
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Target="worksheets/sheet1.xml" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>'
                "</Relationships>"
            ),
        )
        archive.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buffer.getvalue()


def build_official_export_xlsx(*, required_year: int = 2024) -> bytes:
    """BDDK GelismisExceleAktar shape: year+month columns, Konut Toplam header."""

    header = (
        '<row r="1">'
        '<c r="A1" t="inlineStr"><is><t></t></is></c>'
        '<c r="B1" t="inlineStr"><is><t></t></is></c>'
        '<c r="C1" t="inlineStr"><is><t></t></is></c>'
        '<c r="D1" t="inlineStr"><is><t>Tüketici Kredileri - Konut (milyon TL)-TP</t></is></c>'
        '<c r="E1" t="inlineStr"><is><t>Tüketici Kredileri - Konut (milyon TL)-YP</t></is></c>'
        '<c r="F1" t="inlineStr"><is><t>Tüketici Kredileri - Konut (milyon TL)-Toplam</t></is></c>'
        "</row>"
    )
    body = [header]
    for index, month in enumerate(range(12, 0, -1), start=2):
        total = 1000 + month
        body.append(
            f'<row r="{index}">'
            f'<c r="A{index}" t="inlineStr"><is><t>Sektör</t></is></c>'
            f'<c r="B{index}"><v>{required_year}</v></c>'
            f'<c r="C{index}"><v>{month}</v></c>'
            f'<c r="D{index}"><v>{total - 1}</v></c>'
            f'<c r="E{index}"><v>1</v></c>'
            f'<c r="F{index}"><v>{total}</v></c>'
            "</row>"
        )
    sheet_xml = (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(body)}</sheetData></worksheet>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "xl/workbook.xml",
            (
                '<?xml version="1.0" encoding="utf-8"?>'
                '<x:workbook xmlns:x="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<x:sheets><x:sheet name="Rapor" sheetId="1" r:id="rId1" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/>'
                "</x:sheets></x:workbook>"
            ),
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            (
                '<?xml version="1.0" encoding="utf-8"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                'Target="/xl/worksheets/sheet.xml" Id="rId1"/>'
                "</Relationships>"
            ),
        )
        archive.writestr("xl/worksheets/sheet.xml", sheet_xml)
    return buffer.getvalue()


def _artifact(sha256: str = "a" * 64) -> ArtifactRef:
    return ArtifactRef(
        artifact_id="doc_q17",
        version=1,
        kind="document",
        relative_path="data/artifacts/doc_q17/v0001/document.bin",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        sha256=sha256,
    )


def _source(sha256: str = "a" * 64) -> SourceLocation:
    return SourceLocation(
        url="https://www.bddk.org.tr/bulletin.xlsx",
        sha256=sha256,
        fetched_at=datetime(2026, 9, 17, tzinfo=UTC),
        extraction_method="excel",
    )


def _extract(content: bytes):
    parsed = parse_xlsx(content)
    return BddkMonthlyExtractor().extract(
        parsed, document_artifact=_artifact(), source=_source()
    )


@dataclass
class FakeTransport:
    body: bytes
    content_type: str = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    urls: list[str] = field(default_factory=list)

    def get(self, url: str, **kwargs: object) -> TransportResponse:
        del kwargs
        self.urls.append(url)
        return TransportResponse(
            status=200,
            headers={"content-type": self.content_type},
            body=self.body,
        )


def _allowed_url(url: str) -> str:
    return str(ExtractBddkMonthlyWebParams(url=url).url)


def _fetcher(body: bytes, url: str = FIXTURE_URL) -> SafeFetcher:
    allowed = _allowed_url(url)
    return SafeFetcher(
        transport=FakeTransport(body),
        test_allowed_urls=frozenset({allowed}),
    )


def _run_recipe(body: bytes | None = None, url: str = FIXTURE_URL):
    content = body if body is not None else build_stock_xlsx()
    return extract_bddk_monthly_web(
        ExtractBddkMonthlyWebParams(url=url),
        ExecutionContext(repo_root=ROOT),
        fetcher=_fetcher(content, url),
    )


def _input_from_payload(payload, *, rows=None) -> VerificationInput:
    table_rows = tuple(dict(row) for row in (rows if rows is not None else payload.table_rows))
    return VerificationInput(
        run_id="run_q17",
        script_ref=SCRIPT_REF,
        arguments={"url": FIXTURE_URL, "expected_content_hint": "excel"},
        table_rows=table_rows,
        summary=dict(payload.result.summary),
        evidence=dict(payload.evidence),
        warnings_tr=tuple(payload.result.warnings_tr),
        sources=tuple(payload.result.sources),
    )


def _report(data: VerificationInput) -> VerificationReport:
    checks = (
        verify_document_integrity(data),
        verify_period_cells(data),
        verify_measure_semantics(data),
        verify_evidence_binding(data),
    )
    return VerificationReport(
        report_id="vr_q17",
        run_id=data.run_id,
        attempt_id="att_1",
        checks=checks,
        covered_requirement_ids=(REQUIREMENT_ID,),
        script_ref=data.script_ref,
    )


def test_on_disk_synthetic_fixture_is_readable_stock_table() -> None:
    dataset = _extract(FIXTURE_XLSX.read_bytes())
    assert len(dataset.values) == 12
    assert all(item.measure_type is MeasureType.STOCK for item in dataset.values)


def test_extractor_reads_twelve_2024_stocks_by_label_not_position() -> None:
    dataset = _extract(build_stock_xlsx())
    assert dataset.schema_id == EXTRACTOR_SPEC.schema_id
    assert len(dataset.values) == 12
    periods = tuple(item.period for item in dataset.values)
    assert tuple(sorted(periods)) == PERIODS
    assert {item.period for item in dataset.values} == set(PERIODS)
    numbers = {item.period: item.normalized_value for item in dataset.values}
    for period, expected in zip(PERIODS, STOCK_VALUES, strict=True):
        assert numbers[period] == expected
    for item in dataset.values:
        assert item.measure_type is MeasureType.STOCK
        assert item.unit == "TRY_million"
        assert item.currency == "TRY"
        assert item.extractor_ref == EXTRACTOR_REF
        assert item.source.sheet == "Aylik"
        assert item.source.cell and re.fullmatch(r"[A-Z]+[1-9][0-9]*", item.source.cell)
        assert item.source.locator == f"Aylik!{item.source.cell}"
    # Leading junk numbers must not be treated as the series.
    published = {item.normalized_value for item in dataset.values}
    assert 999 not in published
    assert 888 not in published
    assert 777 not in published


def test_extractor_tall_layout_uses_konut_column_header() -> None:
    dataset = _extract(build_stock_xlsx(layout="tall", junk_leading=False))
    assert len(dataset.values) == 12
    assert all(item.source.cell.startswith("B") for item in dataset.values)


def test_official_export_layout_reads_konut_total_by_year_and_month() -> None:
    dataset = _extract(build_official_export_xlsx())
    assert len(dataset.values) == 12
    by_period = {item.period: item for item in dataset.values}
    assert by_period["2024-12"].normalized_value == 1012
    assert by_period["2024-01"].normalized_value == 1001
    assert all(item.measure_type is MeasureType.STOCK for item in dataset.values)
    assert all(item.source.cell.startswith("F") for item in dataset.values)


def test_missing_konut_or_stock_label_is_schema_mismatch() -> None:
    no_konut = build_stock_xlsx(row_label="Ticari krediler")
    with pytest.raises(WebError) as missing_konut:
        _extract(no_konut)
    assert missing_konut.value.error_code == "extraction_schema_mismatch"

    no_stock = build_stock_xlsx(note="Seri: akım / kullandırım")
    with pytest.raises(WebError) as missing_stock:
        _extract(no_stock)
    assert missing_stock.value.error_code == "extraction_schema_mismatch"

    no_unit = build_stock_xlsx(note="Seri: stok / ay sonu bakiye")
    with pytest.raises(WebError) as missing_unit:
        _extract(no_unit)
    assert missing_unit.value.error_code == "extraction_schema_mismatch"


def test_flow_labeled_sheet_does_not_emit_originations() -> None:
    with pytest.raises(WebError) as caught:
        _extract(
            build_stock_xlsx(
                row_label="Konut kredisi kullandırım",
                note="Yeni kullandırım / akım serisi",
            )
        )
    assert caught.value.error_code == "extraction_schema_mismatch"


def test_flow_wording_with_stock_note_still_emits_stock() -> None:
    dataset = _extract(
        build_stock_xlsx(row_label="Konut kredileri kullandırım değil")
    )
    assert all(item.measure_type is MeasureType.STOCK for item in dataset.values)
    assert len(dataset.values) == 12


def test_missing_month_and_duplicate_period_fail_schema() -> None:
    missing = build_stock_xlsx(
        periods=PERIODS[:5] + PERIODS[6:],
        values=STOCK_VALUES[:5] + STOCK_VALUES[6:],
    )
    with pytest.raises(WebError) as missing_month:
        _extract(missing)
    assert missing_month.value.error_code == "extraction_schema_mismatch"

    duplicate = build_stock_xlsx(
        periods=("2024-01",) + PERIODS,
        values=(STOCK_VALUES[0],) + STOCK_VALUES,
    )
    with pytest.raises(WebError) as duplicated:
        _extract(duplicate)
    assert duplicated.value.error_code == "extraction_schema_mismatch"


def test_recipe_keeps_stock_table_without_origination_number() -> None:
    payload = _run_recipe()
    assert payload.result.script_ref == SCRIPT_REF
    assert payload.result.status is ExecutionStatus.INCONCLUSIVE
    assert payload.result.sources == [OFFICIAL_BDDK_MONTHLY_EXCEL_URL]
    assert all(str(source).startswith("https://") for source in payload.result.sources)
    assert not any("127.0.0.1" in str(source) for source in payload.result.sources)
    assert payload.result.summary["month_count"] == 12
    assert payload.result.summary["source_measure"] == "stock"
    assert payload.result.summary["requested_measure"] == "flow"
    assert payload.result.summary["sheet"] == "Aylik"
    assert re.fullmatch(r"[0-9a-f]{64}", str(payload.result.summary["sha256"]))
    assert len(payload.table_rows) == 12
    for row, period, value in zip(payload.table_rows, PERIODS, STOCK_VALUES, strict=True):
        assert row["period"] == period
        assert row["value"] == value
        assert row["measure_type"] == "stock"
        assert row["sheet"] == "Aylik"
        assert row["cell"]
        assert row["locator"] == f"Aylik!{row['cell']}"
    totals = [row["value"] for row in payload.table_rows]
    assert sum(totals) not in totals
    assert payload.answer_tr == ANSWER_TR
    assert "geri ödeme" in payload.answer_tr
    for value in STOCK_VALUES:
        assert str(value) not in payload.answer_tr
    assert not re.search(r"kulland[ıi]r[ıi]lan[^\n]{0,40}\d", payload.answer_tr)
    assert PLAN_VERIFIER_IDS[-1] == "common.evidence_binding"
    assert REQUIREMENT_ID == "R_web_bddk_stock_flow_limitation"


def test_production_recipe_rejects_unreviewed_source_before_network() -> None:
    with pytest.raises(ScriptExecutionError) as caught:
        extract_bddk_monthly_web(
            ExtractBddkMonthlyWebParams(url="https://example.com/bddk.xlsx"),
            ExecutionContext(repo_root=ROOT),
        )
    assert caught.value.error_code == "source_policy_unresolved"


def test_verified_limitation_publish_keeps_stock_table_and_sources(tmp_path: Path) -> None:
    from peanottsmor.contracts import ExecuteSelection, QuestionRequest
    from peanottsmor.evidence import ArtifactStore
    from peanottsmor.orchestration.execution import publish_verified_limitation
    from peanottsmor.orchestration.refusal import explain_refusal
    from peanottsmor.scripts.registry import build_registry

    payload = _run_recipe()
    store = ArtifactStore(
        ROOT, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp"
    )
    answer = publish_verified_limitation(
        run_id="run_q17_publish",
        selection=ExecuteSelection(
            decision="execute",
            script_ref=SCRIPT_REF,
            arguments={"url": FIXTURE_URL, "expected_content_hint": "excel"},
        ),
        payload=payload,
        limitation_code="data_limitation_stock_flow",
        request=QuestionRequest(
            question_tr="2024 BDDK Excel dosyasından yeni konut kredisi kullandırımı"
        ),
        registry=build_registry(),
        artifact_store=store,
    )
    assert answer.status is ExecutionStatus.INCONCLUSIVE
    assert answer.error_code == "data_limitation_stock_flow"
    assert answer.answer_tr == explain_refusal("data_limitation_stock_flow")
    assert "data_limitation_stock_flow" not in answer.answer_tr
    kinds = [item.kind for item in answer.artifacts]
    assert kinds == ["table", "evidence"]
    assert answer.sources == payload.result.sources
    assert all(source.startswith("https://") for source in answer.sources)
    table = next(item for item in answer.artifacts if item.kind == "table")
    csv_text = (
        tmp_path / "artifacts" / table.artifact_id / "v0001" / "table.csv"
    ).read_text(encoding="utf-8")
    assert "stock" in csv_text
    assert "2024-01" in csv_text
    for value in STOCK_VALUES:
        assert str(value) not in answer.answer_tr
    from peanottsmor.contracts import ActiveArtifactRef
    from peanottsmor.evidence import ArtifactStoreError

    with pytest.raises(ArtifactStoreError) as inactive:
        store.load(
            ActiveArtifactRef(
                artifact_id=table.artifact_id,
                version=table.version,
            )
        )
    assert inactive.value.error_code == "missing_context"


def test_verified_limitation_graph_keeps_artifacts_off_active_table(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pytest.importorskip("langgraph")
    pytest.importorskip("langgraph.checkpoint.sqlite")

    import importlib

    from peanottsmor.contracts import ExecuteSelection, QuestionRequest
    from peanottsmor.evidence import ArtifactStore
    from peanottsmor.llm import SelectorOutcome
    from peanottsmor.orchestration import answer_question
    from peanottsmor.orchestration.refusal import explain_refusal
    from peanottsmor.orchestration.state_store import OrchestratorStateStore
    from peanottsmor.scripts.registry import build_registry

    official = _allowed_url(OFFICIAL_BDDK_MONTHLY_EXCEL_URL)
    body = FIXTURE_XLSX.read_bytes()
    q17_mod = importlib.import_module(
        "peanottsmor.analytics.recipes.extract_bddk_monthly_web"
    )

    def fake_fetcher(*args: object, **kwargs: object):
        del args, kwargs
        return _fetcher(body, official)

    monkeypatch.setattr(q17_mod, "SafeFetcher", fake_fetcher)

    class FixedSelector:
        def select(self, request, descriptors, active_metadata):
            del request, descriptors, active_metadata
            return SelectorOutcome(
                ExecuteSelection(
                    decision="execute",
                    script_ref=SCRIPT_REF,
                    arguments={"url": official, "expected_content_hint": "excel"},
                )
            )

    store = ArtifactStore(
        ROOT, artifact_root=tmp_path / "artifacts", temp_root=tmp_path / "tmp"
    )
    database = tmp_path / "orchestrator.sqlite3"
    answer = answer_question(
        QuestionRequest(
            question_tr=(
                "BDDK Aylık Bülten Excel dosyasından 2024 konut kredisi "
                "yeni kullandırım tutarını ay ay hesapla"
            )
        ),
        selector=FixedSelector(),
        registry=build_registry(),
        artifact_store=store,
        repo_root=ROOT,
        database_path=database,
        session_id="sess_q17_lim",
        run_id="run_q17_lim",
    )
    assert answer.status is ExecutionStatus.INCONCLUSIVE
    assert answer.error_code == "data_limitation_stock_flow"
    assert answer.answer_tr == explain_refusal("data_limitation_stock_flow")
    kinds = {item.kind for item in answer.artifacts}
    assert kinds == {"table", "evidence"}
    assert answer.sources
    session = OrchestratorStateStore(database).read_session("sess_q17_lim")
    assert session.active_artifact is None


def test_happy_fixture_is_verified_limitation_not_dropped_exception() -> None:
    payload = _run_recipe()
    report = _report(_input_from_payload(payload))
    by_id = {check.verifier_id: check for check in report.checks}
    assert by_id[DOCUMENT_INTEGRITY_ID].status is AssertionStatus.PASSED
    assert by_id[PERIOD_CELLS_ID].status is AssertionStatus.PASSED
    assert by_id["common.evidence_binding"].status is AssertionStatus.PASSED
    assert by_id[MEASURE_SEMANTICS_ID].status is AssertionStatus.FAILED
    assert by_id[MEASURE_SEMANTICS_ID].failure_code == "data_limitation_stock_flow"
    assert report.blocking_failure_codes == ("data_limitation_stock_flow",)
    assert report.verified_limitation_code == "data_limitation_stock_flow"
    assert payload.result.error_code is None


def test_registered_plan_verifiers_still_yield_verified_limitation() -> None:
    payload = add_required_caveats(_run_recipe())
    template = PLAN_TEMPLATES[SCRIPT_REF.script_id]
    report = verify_recipe_payload(
        run_id="run_q17_registry",
        script_ref=SCRIPT_REF,
        arguments={"url": FIXTURE_URL},
        payload=payload,
        verifier_ids=template.verifier_ids,
        requirement_ids=template.satisfies_requirement_ids,
    )
    assert report.verified_limitation_code == "data_limitation_stock_flow"
    assert not report.safe_to_synthesize


def test_measure_semantics_catches_flow_label_and_summed_kullandirim() -> None:
    payload = _run_recipe()
    flow_rows = tuple(
        {**row, "measure_type": "flow"} for row in payload.table_rows
    )
    flow_check = verify_measure_semantics(_input_from_payload(payload, rows=flow_rows))
    assert flow_check.status is AssertionStatus.FAILED
    assert flow_check.failure_code == "data_limitation_stock_flow"

    total = sum(float(row["value"]) for row in payload.table_rows)
    summed = tuple(payload.table_rows) + (
        {
            "period": "2024-total",
            "value": total,
            "unit": "TRY_million",
            "measure_type": "flow",
            "locator": "Aylik!E14",
            "sheet": "Aylik",
            "cell": "E14",
            "label": "kullandırım",
        },
    )
    sum_check = verify_measure_semantics(_input_from_payload(payload, rows=summed))
    assert sum_check.status is AssertionStatus.FAILED
    assert sum_check.failure_code == "data_limitation_stock_flow"


def test_period_cells_catches_missing_month_and_duplicate() -> None:
    payload = _run_recipe()
    missing = tuple(row for row in payload.table_rows if row["period"] != "2024-06")
    missing_check = verify_period_cells(_input_from_payload(payload, rows=missing))
    assert missing_check.status is AssertionStatus.FAILED
    assert missing_check.failure_code == "extraction_schema_mismatch"

    duplicate = tuple(payload.table_rows) + (dict(payload.table_rows[0]),)
    duplicate_check = verify_period_cells(_input_from_payload(payload, rows=duplicate))
    assert duplicate_check.status is AssertionStatus.FAILED
    assert duplicate_check.failure_code == "extraction_schema_mismatch"


def test_recipe_schema_failure_does_not_invent_originations() -> None:
    with pytest.raises(ScriptExecutionError) as caught:
        _run_recipe(build_stock_xlsx(note="Seri: akım / kullandırım"))
    assert caught.value.error_code == "extraction_schema_mismatch"


def test_verifiers_do_not_import_recipe_helpers() -> None:
    import peanottsmor.verification.web_bddk as module

    source = inspect.getsource(module)
    assert "extract_bddk_monthly_web" not in source
    assert "analytics.recipes" not in source
    assert "require_measure_compatibility" not in source


def test_q17_tls_policy_never_disables_verification() -> None:
    context = TlsTrustPolicy().ssl_context()
    assert context.check_hostname is True
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert "verify" not in inspect.signature(SafeFetcher.__init__).parameters
    assert "verify" not in inspect.signature(SafeFetcher.fetch).parameters


def test_reviewed_globalsign_intermediate_is_pinned() -> None:
    data = REVIEWED_CA.read_bytes()
    assert hashlib.sha256(data).hexdigest() == REVIEWED_CA_SHA256
    assert b"BEGIN CERTIFICATE" in data
    assert REVIEWED_FETCH_LIMITS.timeout_seconds == 30.0


@pytest.mark.skipif(
    os.environ.get("PEANOTTSMOR_LIVE_Q17") != "1",
    reason="Live Q17 TLS smoke is opt-in via PEANOTTSMOR_LIVE_Q17=1",
)
def test_live_q17_recipe_publishes_stock_flow_limitation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WEB_CA_BUNDLE", str(REVIEWED_CA))
    context = TlsTrustPolicy.from_env().ssl_context()
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    payload = extract_bddk_monthly_web(
        ExtractBddkMonthlyWebParams(url=OFFICIAL_BDDK_MONTHLY_EXCEL_URL),
        ExecutionContext(repo_root=ROOT),
    )
    assert payload.result.status is ExecutionStatus.INCONCLUSIVE
    assert payload.answer_tr == ANSWER_TR
    assert "kullandırım" in payload.answer_tr
    assert payload.table_rows
    assert all(row["measure_type"] == "stock" for row in payload.table_rows)
    assert all(str(source).startswith("https://") for source in payload.result.sources)
    report = _report(_input_from_payload(payload))
    by_id = {check.verifier_id: check for check in report.checks}
    assert by_id[DOCUMENT_INTEGRITY_ID].status is AssertionStatus.PASSED
    assert by_id[PERIOD_CELLS_ID].status is AssertionStatus.PASSED
    assert by_id[MEASURE_SEMANTICS_ID].failure_code == "data_limitation_stock_flow"
    assert "kullandırım" not in " ".join(
        f"{key} {value}" for row in payload.table_rows for key, value in row.items()
    ).lower()
