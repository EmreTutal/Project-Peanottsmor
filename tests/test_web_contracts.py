from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from peanottsmor.contracts import SourceLocation, WebSearchArgs, WebUrlArgs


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
    with pytest.raises(ValidationError):
        SourceLocation.model_validate({**source.model_dump(), "cell": "B0"})
