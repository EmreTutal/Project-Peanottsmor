"""Column semantics come from the registry and the explicit map, never a guess."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from peanottsmor.analytics.column_semantics import (
    ColumnSemanticsError,
    lineage,
    resolve,
)

ROOT = Path(__file__).resolve().parents[2]

#: The reviewed record the core discovers generically from `config/domains/*`.
#: Read here as data rather than imported from a domain package, because the
#: core must not depend on one and neither should its tests.
DATASET_COLUMN_SERIES: dict[str, str] = json.loads(
    (ROOT / "config" / "domains" / "finance" / "column_semantics.json").read_text(
        encoding="utf-8"
    )
)["dataset_columns"]

#: Two derived names the same record gives a lineage but no registration.
CREDIT_DEPOSIT_RATIO_COLUMN = (
    "bddk_total_credit_month_end_share_of_bddk_total_deposits_month_end"
)
NPL_RATIO_COLUMN = (
    "bddk_nonperforming_loans_month_end_share_of_bddk_total_credit_month_end"
)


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


def test_lineage_names_the_two_series_behind_each_banking_ratio_column() -> None:
    """Without this, evidence-binding refuses to publish either ratio's
    change_point continuation, even once its transform is supplied -- the
    verifier has nothing to bind the claim to."""

    credit_deposit = lineage(CREDIT_DEPOSIT_RATIO_COLUMN, repo_root=ROOT)
    assert [item.series_id for item in credit_deposit] == [
        "bddk.total_credit.month_end",
        "bddk.total_deposits.month_end",
    ]
    npl = lineage(NPL_RATIO_COLUMN, repo_root=ROOT)
    assert [item.series_id for item in npl] == [
        "bddk.nonperforming_loans.month_end",
        "bddk.total_credit.month_end",
    ]
    # Still deliberately unregistered for `resolve`/`auto` transform purposes.
    assert resolve(CREDIT_DEPOSIT_RATIO_COLUMN, repo_root=ROOT) is None
    assert resolve(NPL_RATIO_COLUMN, repo_root=ROOT) is None


def test_a_missing_registry_file_is_an_error_not_a_default(tmp_path: Path) -> None:
    with pytest.raises(ColumnSemanticsError):
        resolve("cpi_2025_100", repo_root=tmp_path)


def test_a_lakehouse_produced_column_resolves_through_the_catalog() -> None:
    from peanottsmor.lakehouse import column_name

    semantics = resolve(column_name("bddk.total_credit.month_end"), repo_root=ROOT)
    assert semantics is not None
    assert semantics.series_id == "bddk.total_credit.month_end"
    assert semantics.stock_or_flow == "stock"
    assert semantics.unit == "TRY_million"
    assert semantics.status == "ready"
    assert semantics.source_url.startswith("https://")
    npl = resolve(column_name("bddk.nonperforming_loans.month_end"), repo_root=ROOT)
    assert npl is not None and npl.series_id == "bddk.nonperforming_loans.month_end"
    assert lineage(column_name("bddk.total_credit.month_end"), repo_root=ROOT)[0].series_id == (
        "bddk.total_credit.month_end"
    )


def test_a_day1_column_and_its_lakehouse_name_resolve_to_the_same_series() -> None:
    from peanottsmor.lakehouse import column_name

    stored = resolve("housing_loans_total_try_million", repo_root=ROOT)
    produced = resolve(column_name("bddk.housing_loans.total"), repo_root=ROOT)
    assert stored is not None and produced is not None
    assert stored.series_id == produced.series_id == "bddk.housing_loans.total"


def test_the_fallback_map_agrees_with_the_bindings_file() -> None:
    from peanottsmor.analytics.column_semantics import _stored_columns

    bindings = _stored_columns(ROOT)
    for column, series_id in DATASET_COLUMN_SERIES.items():
        assert bindings[column] == series_id


def test_a_series_that_is_not_ready_resolves_but_is_refused_by_a_recipe() -> None:
    from peanottsmor.analytics.change_detection import ChangePointParams, detect_change_points
    from peanottsmor.lakehouse import column_name
    from peanottsmor.analytics.runtime import AnalysisError as ScriptExecutionError
    from tests.support.analytics import context, noise, synthetic_rows

    column = column_name("evds.bist_gold_close.try_per_gram")
    semantics = resolve(column, repo_root=ROOT)
    assert semantics is not None and semantics.status == "comparison_only"
    rows = synthetic_rows({column: noise()})
    with pytest.raises(ScriptExecutionError) as caught:
        detect_change_points(ChangePointParams(column=column), context(rows))
    assert caught.value.error_code == "arguments_invalid"
    assert "comparison_only" in str(caught.value)
