from __future__ import annotations

import tempfile
from pathlib import Path

from peanottsmor.analytics.recipes import (
    DeflateHousingCreditParams,
    HousingCreditRateParams,
    analyze_housing_credit_rate,
    deflate_housing_credit,
)
from peanottsmor.analytics.recipes.housing_credit_rate import (
    NOMINAL_WARNING_TR,
    SCRIPT_REF as Q01_SCRIPT_REF,
)
from peanottsmor.contracts import ActiveArtifactRef
from peanottsmor.scripts.registry import build_registry, canonical_json, export_registry
from peanottsmor.scripts.spec import ExecutionContext
from peanottsmor.validation import load_housing_dataset


ROOT = Path(__file__).resolve().parents[1]


def test_registry_lists_every_selectable_recipe_and_exports_deterministically() -> None:
    # Sorted by script_id, and the list is the selector's whole menu: an entry
    # appearing here that no plan template can compile is a question the model
    # may choose and the runtime cannot answer.
    registry = build_registry()
    assert [spec.script_ref.script_id for spec in registry.descriptors()] == [
        "analyze_bist_gold_web",
        "analyze_consumer_loan_composition",
        "analyze_credit_deposit_ratio",
        "analyze_housing_credit_rate",
        "analyze_nonperforming_loan_ratio",
        "analyze_province_credit_deposit",
        "analyze_province_real_per_capita_growth",
        "analyze_province_sector_concentration",
        "anomaly",
        "append_catalog_series_to_active_table",
        "append_external_series_to_active_table",
        "append_housing_price_index",
        "append_mortgaged_sales_share",
        "apply_operator_to_active_table",
        "build_registered_series_table",
        "change_point",
        "deflate_housing_credit",
        "extract_bddk_monthly_web",
        "housing_credit_share",
        "lagged_association",
        "onboard_external_monthly_series",
        "real_housing_credit_index",
        "reconcile_ocr_credit_web",
    ]
    with tempfile.TemporaryDirectory() as directory:
        first = Path(directory) / "first.json"
        second = Path(directory) / "second.json"
        export_registry(registry, first)
        export_registry(registry, second)
        assert first.read_bytes() == second.read_bytes()
        assert first.read_bytes().endswith(b"\n")
    committed = ROOT / "config" / "scripts" / "registry.v1.json"
    assert committed.read_text(encoding="utf-8") == canonical_json(
        registry.export_payload()
    )


def test_handoff_reader_is_bom_safe() -> None:
    dataset = load_housing_dataset(
        ROOT,
        required_series=("bddk.housing_loans.total", "evds.housing_loan_rate"),
    )
    assert "month_start" in dataset.rows[0]
    assert "\ufeffmonth_start" not in dataset.rows[0]


def test_q01_matches_golden_counts_and_warns_that_values_are_nominal() -> None:
    payload = analyze_housing_credit_rate(
        HousingCreditRateParams(start_month="2021-01", end_month="2025-12"),
        ExecutionContext(repo_root=ROOT),
    )
    assert len(payload.table_rows) == 60
    assert payload.result.summary["rate_decreased_month_count"] == 32
    assert payload.result.summary["rate_down_credit_not_increased_month_count"] == 4
    assert payload.result.summary["rate_down_credit_not_increased_months"] == [
        "2021-02",
        "2021-05",
        "2023-12",
        "2024-01",
    ]
    assert NOMINAL_WARNING_TR in payload.result.warnings_tr


def test_q02_defaults_to_active_tables_last_month_and_preserves_every_cell() -> None:
    q01 = analyze_housing_credit_rate(
        HousingCreditRateParams(start_month="2021-01", end_month="2025-12"),
        ExecutionContext(repo_root=ROOT),
    )
    active_rows = tuple(
        {key: "" if value is None else str(value) for key, value in row.items()}
        for row in q01.table_rows
    )
    q02 = deflate_housing_credit(
        DeflateHousingCreditParams(),
        ExecutionContext(
            repo_root=ROOT,
            active_artifact=ActiveArtifactRef(artifact_id="artifact_test", version=1),
            active_rows=active_rows,
            active_producer=Q01_SCRIPT_REF,
        ),
    )
    assert q02.result.summary["base_month"] == "2025-12"
    assert q02.evidence["index_base"] == "2025=100"
    assert q02.evidence["deflation_reference_month"] == "2025-12"
    new_column = q02.result.summary["real_column"]
    assert isinstance(new_column, str)
    for before, after in zip(active_rows, q02.table_rows, strict=True):
        assert {key: after[key] for key in before} == before
    base_row = q02.table_rows[-1]
    assert base_row[new_column] == float(base_row["housing_loans_total_try_million"])


def test_defaulted_base_month_is_surfaced_in_answer_and_warnings() -> None:
    """The selector can drop a stated month; the fallback must never stay silent."""

    q01 = analyze_housing_credit_rate(
        HousingCreditRateParams(start_month="2021-01", end_month="2025-12"),
        ExecutionContext(repo_root=ROOT),
    )
    context = ExecutionContext(
        repo_root=ROOT,
        active_artifact=ActiveArtifactRef(artifact_id="test", version=1),
        active_rows=q01.table_rows,
        active_producer=Q01_SCRIPT_REF,
    )

    silent = deflate_housing_credit(DeflateHousingCreditParams(), context)
    assert silent.result.summary["base_month_defaulted"] is True
    assert silent.result.warnings_tr
    assert "2025-12" in silent.result.warnings_tr[0]
    assert "2025-12" in silent.answer_tr

    explicit = deflate_housing_credit(
        DeflateHousingCreditParams(base_month="2024-06"), context
    )
    assert explicit.result.summary["base_month_defaulted"] is False
    assert explicit.result.warnings_tr == []


def test_q01_reads_its_numbers_through_the_catalog_not_a_named_column() -> None:
    """The migration's actual claim, pinned value by value.

    `tests/test_lakehouse_binding.py` already pins the lakehouse against the
    reviewed gate. This pins the *recipe* against the lakehouse, so the two ends
    of the move are held from both sides: the gate still decides which months
    exist, and every published number is the one the catalog resolved.
    """

    from decimal import Decimal

    from peanottsmor.catalog import load_catalog
    from peanottsmor.lakehouse import build_series_table, column_name
    from peanottsmor.analytics.recipes.housing_credit_rate import (
        CREDIT_SERIES,
        RATE_SERIES,
        SERIES_IDS,
    )

    payload = analyze_housing_credit_rate(
        HousingCreditRateParams(start_month="2021-02", end_month="2026-06"),
        ExecutionContext(repo_root=ROOT),
    )
    table = build_series_table(
        SERIES_IDS,
        catalog=load_catalog(ROOT),
        repo_root=ROOT,
        start_period="2021-02",
        end_period="2026-06",
    )
    by_month = {str(row["period"]): row for row in table.rows}

    assert len(payload.table_rows) == len(by_month) == 65
    for row in payload.table_rows:
        month = str(row["month_start"])[:7]
        source = by_month[month]
        assert Decimal(str(row["housing_loans_total_try_million"])) == Decimal(
            str(source[column_name(CREDIT_SERIES)])
        )
        assert Decimal(str(row["housing_loan_rate_percent"])) == Decimal(
            str(source[column_name(RATE_SERIES)])
        )


def test_q01_evidence_names_the_snapshot_and_keeps_the_pinned_dataset_hash() -> None:
    # The hash is pinned in the day 2 gate and in the L3 plan for Q03, so the
    # migration is only value-preserving if it survives unchanged.
    payload = analyze_housing_credit_rate(
        HousingCreditRateParams(start_month="2021-02", end_month="2026-06"),
        ExecutionContext(repo_root=ROOT),
    )
    dataset = load_housing_dataset(
        ROOT, required_series=("bddk.housing_loans.total", "evds.housing_loan_rate")
    )
    assert payload.evidence["dataset_sha256"] == dataset.dataset_sha256
    # Credit still comes from day 1; the rate now comes from the medallion Gold
    # slice (`tests/test_medallion_evds_rate.py`), whose values equal day 1's.
    assert payload.evidence["snapshot_ids"] == [
        "day1.p0_monthly@27af3b282d65",
        "gold.evds_housing_loan_rate@05e4832c8032",
    ]


def test_a_lakehouse_refusal_reaches_the_run_as_its_catalog_code() -> None:
    """Not as an exception nobody up the stack catches.

    `execute_recipe` handles `ScriptExecutionError`; `LakehouseError` is not in
    that tuple, so an unconverted refusal would crash the run instead of being
    reported.
    """

    from peanottsmor.scripts.spec import ScriptExecutionError
    from peanottsmor.analytics.recipes.housing_credit_rate import _lakehouse_values

    try:
        _lakehouse_values(ExecutionContext(repo_root=ROOT), "2026-06", "2021-02")
    except ScriptExecutionError as exc:
        assert exc.error_code == "arguments_invalid"
    else:  # pragma: no cover - the call must refuse
        raise AssertionError("ters sirali donem reddedilmedi")
