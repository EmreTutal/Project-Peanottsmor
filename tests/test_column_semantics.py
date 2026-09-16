"""Column semantics come from the registry and the explicit map, never a guess."""

from __future__ import annotations

from pathlib import Path

import pytest

from peanottsmor.analytics.column_semantics import (
    DATASET_COLUMN_SERIES,
    ColumnSemanticsError,
    lineage,
    resolve,
)


ROOT = Path(__file__).resolve().parents[1]


def test_every_numeric_dataset_column_resolves_to_a_ready_series() -> None:
    for column, series_id in DATASET_COLUMN_SERIES.items():
        semantics = resolve(column, repo_root=ROOT)
        assert semantics is not None, column
        assert semantics.series_id == series_id
        assert semantics.status == "ready"
        assert semantics.source_url.startswith("https://")
        assert semantics.stock_or_flow in {"stock", "flow", "rate", "index", "ratio"}


def test_semantics_match_the_handoff_readme() -> None:
    assert resolve("housing_loans_total_try_million", repo_root=ROOT).stock_or_flow == "stock"
    assert resolve("housing_loan_rate_percent", repo_root=ROOT).stock_or_flow == "rate"
    assert resolve("cpi_2025_100", repo_root=ROOT).stock_or_flow == "index"
    assert resolve("housing_sales_total_count", repo_root=ROOT).stock_or_flow == "flow"
    assert resolve("housing_loan_rate_percent", repo_root=ROOT).unit == "percent"


@pytest.mark.parametrize(
    "column",
    [
        "month_start",
        "bddk_observation_date",
        "housing_loans_real_2025_12_try_million",
        "regime_housing_loan_rate_percent",
        "anomaly_housing_sales_total_count",
        "does_not_exist",
    ],
)
def test_derived_and_unknown_columns_have_no_semantics(column: str) -> None:
    assert resolve(column, repo_root=ROOT) is None


def test_lineage_names_the_registered_series_behind_a_derived_column() -> None:
    real = lineage("housing_loans_real_2025_12_try_million", repo_root=ROOT)
    assert [item.series_id for item in real] == ["bddk.housing_loans.total", "evds.cpi"]
    regime = lineage("regime_housing_loans_real_2025_12_try_million", repo_root=ROOT)
    assert [item.series_id for item in regime] == ["bddk.housing_loans.total", "evds.cpi"]
    score = lineage("anomaly_score_housing_sales_total_count", repo_root=ROOT)
    assert [item.series_id for item in score] == ["evds.housing_sales.total"]
    direct = lineage("housing_loan_rate_percent", repo_root=ROOT)
    assert [item.series_id for item in direct] == ["evds.housing_loan_rate"]
    assert lineage("does_not_exist", repo_root=ROOT) == ()
    assert lineage("regime_", repo_root=ROOT) == ()


def test_a_missing_registry_file_is_an_error_not_a_default(tmp_path: Path) -> None:
    with pytest.raises(ColumnSemanticsError):
        resolve("cpi_2025_100", repo_root=tmp_path)
