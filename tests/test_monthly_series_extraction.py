from __future__ import annotations

from dataclasses import dataclass

import pytest
from pydantic import ValidationError

from peanottsmor.contracts import MeasureType
from peanottsmor.web.errors import WebError
from peanottsmor.web.fetch import SafeFetcher, TransportResponse
from peanottsmor.web.monthly_series import (
    MonthlySeriesExtractionRequest,
    extract_monthly_series,
    fetch_monthly_series,
)
from peanottsmor.web.parsers import ParserRegistry, parse_csv, parse_html

SHA = "a" * 64


def _request(**changes: object) -> MonthlySeriesExtractionRequest:
    values: dict[str, object] = {
        "url": "https://fixture.test/series.csv",
        "series_name": "Konut Kredisi Stoku",
        "period_label": "Dönem",
        "value_label": "Değer",
        "unit": "Milyon TL",
        "measure_type": MeasureType.STOCK,
        "expected_content_hint": "auto",
    }
    values.update(changes)
    return MonthlySeriesExtractionRequest.model_validate(values)


def _extract(content: bytes, **changes: object):
    parsed = parse_csv(content)
    return extract_monthly_series(
        parsed,
        _request(**changes),
        source_url="https://fixture.test/series.csv",
        source_sha256=SHA,
        media_type="text/csv",
        extraction_method="csv_cells",
    )


def test_csv_labels_produce_sorted_source_located_monthly_observations() -> None:
    series = _extract(
        "Dönem;Değer\n2024-02;1.250\n2024-01;1.100\n".encode("utf-8")
    )

    assert [item.period for item in series.observations] == ["2024-01", "2024-02"]
    assert [item.value for item in series.observations] == [1100.0, 1250.0]
    assert all(item.locator.startswith("csv/") for item in series.observations)
    assert series.measure_type is MeasureType.STOCK


def test_html_table_uses_explicit_labels_and_keeps_missing_value() -> None:
    parsed = parse_html(
        b"<table><tr><th>Donem</th><th>Deger</th></tr>"
        b"<tr><td>2024-01</td><td>10</td></tr>"
        b"<tr><td>2024-02</td><td></td></tr></table>",
        source_url="https://fixture.test/table",
    )
    series = extract_monthly_series(
        parsed,
        _request(),
        source_url="https://fixture.test/table",
        source_sha256=SHA,
        media_type="text/html",
        extraction_method="static_html",
    )

    assert [item.value for item in series.observations] == [10.0, None]


def test_two_matching_tables_are_refused_instead_of_picking_first() -> None:
    parsed = parse_html(
        b"<table><tr><th>Donem</th><th>Deger</th></tr>"
        b"<tr><td>2024-01</td><td>10</td></tr><tr><td>2024-02</td><td>11</td></tr></table>"
        b"<table><tr><th>Donem</th><th>Deger</th></tr>"
        b"<tr><td>2024-01</td><td>20</td></tr><tr><td>2024-02</td><td>21</td></tr></table>",
        source_url="https://fixture.test/tables",
    )

    with pytest.raises(WebError) as caught:
        extract_monthly_series(
            parsed,
            _request(),
            source_url="https://fixture.test/tables",
            source_sha256=SHA,
            media_type="text/html",
            extraction_method="static_html",
        )
    assert caught.value.error_code == "ambiguous_series_table"


def test_duplicate_month_is_refused() -> None:
    with pytest.raises(WebError) as caught:
        _extract(b"Donem,Deger\n2024-01,10\n2024-01,11\n")
    assert caught.value.error_code == "duplicate_period"


def test_unknown_labels_and_one_row_fail_closed() -> None:
    with pytest.raises(WebError) as caught:
        _extract(b"Tarih,Tutar\n2024-01,10\n2024-02,11\n")
    assert caught.value.error_code == "extraction_schema_mismatch"

    with pytest.raises(WebError) as caught:
        _extract(b"Donem,Deger\n2024-01,10\n")
    assert caught.value.error_code == "insufficient_observations"


def test_rate_with_ambiguous_three_digit_separator_is_not_guessed() -> None:
    with pytest.raises(WebError) as caught:
        _extract(
            "Donem;Deger\n2024-01;3,125\n2024-02;3,250\n".encode("utf-8"),
            measure_type=MeasureType.RATE,
        )
    assert caught.value.error_code == "malformed_document"


def test_request_refuses_non_https_or_overlapping_labels() -> None:
    with pytest.raises(ValidationError):
        _request(url="http://fixture.test/series.csv")
    with pytest.raises(ValidationError):
        _request(value_label="Dönem")


def test_year_and_turkish_month_columns_are_supported_when_explicit() -> None:
    parsed = parse_csv("Yıl;Ay;Değer\n2024;Ocak;10\n2024;Şubat;12\n".encode("utf-8"))
    series = extract_monthly_series(
        parsed,
        _request(period_label="Yıl|Ay"),
        source_url="https://fixture.test/series.csv",
        source_sha256=SHA,
        media_type="text/csv",
        extraction_method="csv_cells",
    )
    assert [item.period for item in series.observations] == ["2024-01", "2024-02"]


@dataclass
class CsvTransport:
    body: bytes

    def get(self, url: str, **kwargs: object) -> TransportResponse:
        del kwargs
        assert url == "https://fixture.test/series.csv?token=secret"
        return TransportResponse(
            status=200,
            headers={"content-type": "text/csv"},
            body=self.body,
        )


def test_fetch_path_reuses_safe_fetcher_and_redacts_stored_url() -> None:
    url = "https://fixture.test/series.csv?token=secret"
    request = _request(url=url)
    result = fetch_monthly_series(
        request,
        fetcher=SafeFetcher(
            transport=CsvTransport(b"Donem,Deger\n2024-01,10\n2024-02,11\n"),
            test_allowed_urls=frozenset({url}),
        ),
    )

    assert result.parsed.kind == "csv"
    assert result.series.source_url == (
        "https://fixture.test/series.csv?token=%5Bredacted%5D"
    )
    assert result.series.source_sha256 == result.fetched.sha256
    assert result.series.extraction_method == "csv_cells"
