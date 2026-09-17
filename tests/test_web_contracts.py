from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from peanottsmor.contracts import (
    ExtractedValue,
    MeasureType,
    ScriptRef,
    SearchCandidate,
    SearchCandidateRecord,
    SourceLocation,
    WebDataset,
    WebSearchArgs,
    WebUrlArgs,
    derive_candidate_id,
)
from peanottsmor.contracts.mvp import ArtifactRef
from peanottsmor.web.search import FixtureSearchBackend


def test_search_result_limit_and_date_order_are_closed() -> None:
    assert WebSearchArgs(query="BDDK kredi", max_results=5).max_results == 5
    with pytest.raises(ValidationError):
        WebSearchArgs(query="BDDK kredi", max_results=6)
    with pytest.raises(ValidationError):
        WebSearchArgs(query="BDDK kredi", date_range=("2026-02-01", "2026-01-01"))


def test_web_url_requires_exactly_one_selector() -> None:
    assert WebUrlArgs(url="https://www.bddk.org.tr/report.pdf").candidate_id is None
    with pytest.raises(ValidationError):
        WebUrlArgs()
    with pytest.raises(ValidationError):
        WebUrlArgs(url="https://example.com", candidate_id="cand_x")


def test_source_location_requires_hash_and_one_based_locator() -> None:
    source = SourceLocation(
        url="https://example.com/report.xlsx",
        sha256="a" * 64,
        fetched_at=datetime.now(UTC),
        sheet="Sheet1",
        cell="B2",
        extraction_method="spreadsheet_cells",
    )
    assert source.cell == "B2"
    assert source.locator is None
    with pytest.raises(ValidationError):
        SourceLocation.model_validate({**source.model_dump(), "cell": "B0"})


def test_source_location_old_payload_accepts_missing_locator() -> None:
    payload = {
        "url": "https://example.com/report.pdf",
        "sha256": "b" * 64,
        "fetched_at": datetime.now(UTC).isoformat(),
        "page": 2,
        "extraction_method": "pdf_text",
    }
    source = SourceLocation.model_validate(payload)
    assert source.locator is None
    assert source.page == 2


def test_source_location_new_payload_produces_locator() -> None:
    source = SourceLocation(
        url="https://example.com/report.pdf",
        sha256="c" * 64,
        fetched_at=datetime.now(UTC),
        page=1,
        locator="h1.gold-transactions",
        extraction_method="pdf_text",
    )
    dumped = json.loads(source.model_dump_json())
    assert dumped["locator"] == "h1.gold-transactions"
    restored = SourceLocation.model_validate(dumped)
    assert restored.locator == "h1.gold-transactions"


def test_extracted_value_and_web_dataset_round_trip_decimal() -> None:
    source = SourceLocation(
        url="https://www.bddk.org.tr/report.xlsx",
        sha256="d" * 64,
        fetched_at=datetime(2026, 9, 1, tzinfo=UTC),
        sheet="Aylik",
        cell="B4",
        extraction_method="spreadsheet_cells",
    )
    value = ExtractedValue(
        value_id="v_housing_stock",
        field_id="housing_loans_stock",
        raw_text="1.234,5",
        normalized_value=Decimal("1234.5"),
        period="2024-12",
        unit="TRY million",
        currency="TRY",
        measure_type=MeasureType.STOCK,
        source=source,
        extractor_ref=ScriptRef(script_id="extract_bddk_monthly_web", version="1.0.0"),
    )
    dataset = WebDataset(
        document_artifact=ArtifactRef(
            artifact_id="doc_bddk",
            version=1,
            kind="document",
            relative_path="artifacts/doc_bddk/v0001/document.bin",
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            sha256="e" * 64,
        ),
        schema_id="bddk.monthly.housing_stock@1.0.0",
        values=(value,),
        warnings_tr=("Stok serisidir.",),
    )
    payload = json.loads(dataset.model_dump_json())
    restored = WebDataset.model_validate(payload)
    assert Decimal(str(restored.values[0].normalized_value)) == Decimal("1234.5")
    assert restored.values[0].measure_type is MeasureType.STOCK
    assert restored.document_artifact.kind == "document"
    assert restored.values[0].source.cell == "B4"


def test_search_candidate_requires_source_class_and_rank() -> None:
    with pytest.raises(ValidationError):
        SearchCandidate(
            candidate_id="a" * 64,
            url="https://example.com/report",
            title="Rapor",
            backend_id="fixture",
        )
    candidate = SearchCandidate(
        candidate_id="a" * 64,
        run_id="run_1",
        rank=1,
        url="https://www.bddk.org.tr/report",
        title="BDDK bülten",
        backend_id="fixture",
        source_class="reviewed_official",
    )
    assert candidate.rank == 1
    assert candidate.source_class == "reviewed_official"


def test_candidate_id_is_sha256_of_run_backend_and_url() -> None:
    first = derive_candidate_id("run_1", "fixture", "https://www.bddk.org.tr/a")
    second = derive_candidate_id("run_1", "fixture", "https://www.bddk.org.tr/a")
    other = derive_candidate_id("run_2", "fixture", "https://www.bddk.org.tr/a")
    assert first == second
    assert first != other
    assert len(first) == 64


def test_search_candidate_record_carries_run_scope_fields() -> None:
    record = SearchCandidateRecord(
        candidate_id=derive_candidate_id("run_1", "fixture", "https://example.com/a"),
        run_id="run_1",
        rank=2,
        url="https://example.com/a",
        title="Açık web",
        source_class="open_web",
        backend_id="fixture",
        created_at=datetime.now(UTC),
    )
    assert record.rank == 2
    assert record.source_class == "open_web"


def test_fixture_search_fills_rank_source_class_and_run_id() -> None:
    backend = FixtureSearchBackend(
        {
            "BDDK rapor": [
                {"title": "BDDK aylık bülten", "url": "https://www.bddk.org.tr/report"}
            ]
        }
    )
    candidates = backend.search(WebSearchArgs(query="BDDK rapor"))
    assert len(candidates) == 1
    assert candidates[0].rank == 1
    assert candidates[0].run_id == "run_fixture"
    assert candidates[0].source_class == "reviewed_official"
    assert candidates[0].candidate_id == derive_candidate_id(
        "run_fixture", "fixture", "https://www.bddk.org.tr/report"
    )
