"""Readable labels for table and chart columns; the stored names never change."""

from __future__ import annotations

from peanottsmor.catalog.labels import column_label, unit_label
from peanottsmor.contracts import CatalogStatus, Frequency, MeasureType, SeriesMeta


def _meta(series_id: str, name: str, unit: str) -> SeriesMeta:
    return SeriesMeta(
        series_id=series_id,
        source="bddk",
        source_series_code=series_id,
        name_tr=name,
        frequency=Frequency.WEEKLY,
        measure_type=MeasureType.STOCK,
        unit=unit,
        status=CatalogStatus.READY,
        catalog_revision="fixture",
    )


CATALOG = (
    _meta("bddk.total_credit.weekly", "Toplam krediler (haftalık)", "TRY_million"),
    _meta("bddk.consumer_loans.total", "Tüketici kredileri", "TRY_million"),
)


def test_a_series_column_reads_as_its_catalog_name_and_unit() -> None:
    assert column_label("bddk_total_credit_weekly", CATALOG) == "Toplam krediler (haftalık) (milyon TL)"
    assert column_label("period", CATALOG) == "Dönem"


def test_derived_columns_name_the_operation_in_turkish() -> None:
    assert column_label("bddk_total_credit_weekly_pct_change", CATALOG) == (
        "Toplam krediler (haftalık) – yüzde değişim (%)"
    )
    assert column_label("bddk_total_credit_weekly_delta", CATALOG) == (
        "Toplam krediler (haftalık) – değişim (milyon TL)"
    )
    assert column_label(
        "bddk_total_credit_weekly_share_of_bddk_consumer_loans_total", CATALOG
    ) == "Toplam krediler (haftalık) / Tüketici kredileri"
    assert column_label("bddk_total_credit_weekly_index_2021_01", CATALOG) == (
        "Toplam krediler (haftalık) – endeks (2021-01=100)"
    )


def test_an_unknown_column_is_only_made_readable() -> None:
    assert column_label("increased_weeks", CATALOG) == "increased weeks"
    assert unit_label("Varil başına ABD doları") == "Varil başına ABD doları"
    assert unit_label("percent") == "%"
