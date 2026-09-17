from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from peanottsmor.contracts import ArtifactRef, ScriptRef, SourceLocation, WebDataset
from peanottsmor.web.errors import WebError
from peanottsmor.web.extractors import Extractor, ExtractorRegistry
from peanottsmor.web.extractors._generic import GENERIC_TABLE_COPY_REF, GenericTableExtractor
from peanottsmor.web.extractors.base import ExtractorSpec
from peanottsmor.web.parsers import ParsedDocument, parse_html, parse_pdf, parse_xlsx


def _artifact() -> ArtifactRef:
    return ArtifactRef(
        artifact_id="doc_generic",
        version=1,
        kind="document",
        relative_path="data/artifacts/doc_generic/v0001/document.bin",
        media_type="text/html",
        sha256="a" * 64,
    )


def _source() -> SourceLocation:
    return SourceLocation(
        url="https://example.com/report",
        sha256="a" * 64,
        fetched_at=datetime(2026, 9, 17, tzinfo=UTC),
        extraction_method="static_html",
    )


def test_registry_exact_version_lookup_and_unknown_ref() -> None:
    registry = ExtractorRegistry((GenericTableExtractor(),))
    found = registry.get(GENERIC_TABLE_COPY_REF)
    assert found.spec.schema_id == "web.generic_table.v1"
    with pytest.raises(WebError) as missing_id:
        registry.get(ScriptRef(script_id="generic_table_copy", version="9.9.9"))
    assert missing_id.value.error_code == "script_not_registered"
    with pytest.raises(WebError) as missing_name:
        registry.get(ScriptRef(script_id="not_an_extractor", version="1.0.0"))
    assert missing_name.value.error_code == "script_not_registered"


def test_generic_extractor_copies_tables_with_source_locations() -> None:
    parsed = parse_html(
        b"<html><body><p>Tablo</p><table><tr><td>12</td></tr></table></body></html>",
        source_url="https://example.com/report",
    )
    dataset = GenericTableExtractor().extract(
        parsed, document_artifact=_artifact(), source=_source()
    )
    assert isinstance(dataset, WebDataset)
    assert dataset.values[0].source.locator == "table[1]/r1c1"
    assert dataset.values[0].normalized_value == "12"
    assert dataset.values[0].extractor_ref == GENERIC_TABLE_COPY_REF


def test_extractor_failure_does_not_return_partial_dataset() -> None:
    parsed = parse_html(
        b"<html><body><table><tr><td>12</td></tr></table></body></html>",
        source_url="https://example.com/report",
    )

    class FailAfterSeeingTable(Extractor):
        spec = ExtractorSpec(
            script_ref=ScriptRef(script_id="fail_after_table", version="1.0.0"),
            accepted_kinds=frozenset({"html"}),
            accepted_media_types=frozenset({"text/html"}),
            schema_id="web.fail.v1",
            min_rows=1,
        )

        def _extract(self, parsed: ParsedDocument, **kwargs: object) -> WebDataset:
            del kwargs
            assert parsed.tables
            raise WebError("extraction_schema_mismatch", "Şema uyuşmuyor")

    with pytest.raises(WebError) as caught:
        FailAfterSeeingTable().extract(
            parsed, document_artifact=_artifact(), source=_source()
        )
    assert caught.value.error_code == "extraction_schema_mismatch"


def test_pdf_missing_labels_does_not_use_positional_fallback() -> None:
    pymupdf = pytest.importorskip("pymupdf")
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Unrelated numbers 11 22 33")
    for x in (72, 180, 300):
        page.draw_line((x, 100), (x, 180))
    for y in (100, 140, 180):
        page.draw_line((72, y), (300, y))
    page.insert_text((82, 126), "A")
    page.insert_text((190, 126), "B")
    page.insert_text((82, 166), "11")
    page.insert_text((190, 166), "22")
    content = document.tobytes()
    document.close()
    parsed = parse_pdf(content)
    extractor = GenericTableExtractor(required_labels=("Altin Islemleri", "Hacim"))
    with pytest.raises(WebError) as caught:
        extractor.extract(parsed, document_artifact=_artifact(), source=_source())
    assert caught.value.error_code == "extraction_schema_mismatch"


def test_pdf_with_labels_yields_located_values() -> None:
    pymupdf = pytest.importorskip("pymupdf")
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Altin Islemleri Hacim")
    for x in (72, 180, 300):
        page.draw_line((x, 100), (x, 180))
    for y in (100, 140, 180):
        page.draw_line((72, y), (300, y))
    page.insert_text((82, 126), "Hacim")
    page.insert_text((190, 126), "125")
    page.insert_text((82, 166), "TL")
    page.insert_text((190, 166), "125")
    content = document.tobytes()
    document.close()
    parsed = parse_pdf(content)
    dataset = GenericTableExtractor(required_labels=("Altin Islemleri",)).extract(
        parsed, document_artifact=_artifact(), source=_source()
    )
    assert dataset.values
    assert any(value.source.page == 1 for value in dataset.values)
    assert any(value.source.locator and "page[1]" in value.source.locator for value in dataset.values)


def test_excel_extractor_keeps_sheet_and_cell() -> None:
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "xl/workbook.xml",
            """<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Krediler" sheetId="1" r:id="rId1"/></sheets></workbook>""",
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/></Relationships>""",
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            """<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="2"><c r="B2"><v>125.5</v></c></row></sheetData></worksheet>""",
        )
    parsed = parse_xlsx(buffer.getvalue())
    dataset = GenericTableExtractor().extract(
        parsed, document_artifact=_artifact(), source=_source()
    )
    value = dataset.values[0]
    assert value.source.sheet == "Krediler"
    assert value.source.cell == "B2"
    assert value.normalized_value == Decimal("125.5")


def test_require_labels_helper_raises_schema_mismatch() -> None:
    extractor = GenericTableExtractor()
    with pytest.raises(WebError) as caught:
        extractor.require_labels("no labels here", ("Konut kredisi",))
    assert caught.value.error_code == "extraction_schema_mismatch"
