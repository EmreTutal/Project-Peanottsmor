from __future__ import annotations

import csv
import json
import math
import shutil
from pathlib import Path

import pytest

from peanottsmor.analytics.day2_features import (
    EXPECTED_INPUT_COLUMNS,
    EXPECTED_INPUT_SHA256,
    PRIMARY_MODEL_COLUMNS,
    build_feature_rows,
    materialize_day2_features,
    sha256_file,
)
from peanottsmor.verification.day2_features import verify_materialized_day2_features


ROOT = Path(__file__).resolve().parents[1]
DAY1 = ROOT / "data/handoff/day1"


def _source_rows() -> list[dict[str, str]]:
    with (DAY1 / "p0_monthly_dataset.csv").open(
        "r", encoding="utf-8-sig", newline=""
    ) as handle:
        return list(csv.DictReader(handle))


def _copy_inputs(root: Path) -> None:
    target = root / "data/handoff/day1"
    (target / "quality").mkdir(parents=True)
    shutil.copy2(DAY1 / "p0_monthly_dataset.csv", target / "p0_monthly_dataset.csv")
    shutil.copy2(DAY1 / "series_registry.csv", target / "series_registry.csv")
    shutil.copy2(
        DAY1 / "quality/p0_monthly_dataset_quality.json",
        target / "quality/p0_monthly_dataset_quality.json",
    )


def test_day2_locked_feature_formulas_and_primary_sample() -> None:
    source = _source_rows()
    build = build_feature_rows(source)
    assert build.primary_sample_rows == 61
    assert build.primary_sample_start == "2021-03-01"
    assert build.primary_sample_end == "2026-03-01"

    march = build.rows[2]
    assert march["rate_change_pp"] == "-0.25"
    assert float(march["forward_mortgaged_sales_total_1_3"]) == 18779 + 11282 + 30613
    assert float(march["log_forward_mortgaged_sales_total_1_3"]) == pytest.approx(
        math.log(18779 + 11282 + 30613), rel=1e-11
    )
    expected_lagged_inflation = 100 * (math.log(16.27) - math.log(16.13))
    assert float(march["lag1_monthly_log_cpi_change_pct"]) == pytest.approx(
        expected_lagged_inflation, rel=1e-11
    )
    assert march["primary_sample_eligible"] == "true"
    assert build.rows[1]["primary_sample_eligible"] == "false"
    assert build.rows[-3]["primary_sample_eligible"] == "false"


def test_day2_every_derived_column_has_one_ledger_row() -> None:
    build = build_feature_rows(_source_rows())
    derived = set(build.fieldnames) - set(EXPECTED_INPUT_COLUMNS)
    ledger_names = [row["feature_name"] for row in build.ledger]
    assert len(ledger_names) == len(set(ledger_names))
    assert set(ledger_names) == derived
    assert set(PRIMARY_MODEL_COLUMNS).isdisjoint(
        {
            "placebo_future_rate_change_pp_lead1",
            "placebo_future_rate_change_pp_lead2",
            "placebo_future_rate_change_pp_lead3",
        }
    )


def test_day2_materialization_is_deterministic_and_quality_passes(tmp_path: Path) -> None:
    _copy_inputs(tmp_path)
    outputs = materialize_day2_features(
        tmp_path,
        run_id="20260916T190000",
        created_at="2026-09-16T19:00:00+03:00",
    )
    first_bytes = {name: path.read_bytes() for name, path in outputs.items()}
    outputs = materialize_day2_features(
        tmp_path,
        run_id="20260916T190000",
        created_at="2026-09-16T19:00:00+03:00",
    )
    assert {name: path.read_bytes() for name, path in outputs.items()} == first_bytes

    quality = json.loads(outputs["feature_quality"].read_text(encoding="utf-8"))
    assert quality["status"] == "pass"
    assert quality["input_sha256"] == EXPECTED_INPUT_SHA256
    assert quality["primary_sample"] == {
        "rows": 61,
        "first_month": "2021-03",
        "last_month": "2026-03",
        "leading_rows_lost": 2,
        "trailing_rows_lost": 3,
        "reason": "Two prior months are required for lagged monthly-change controls and three future months for the direct endpoint.",
    }
    assert quality["leakage_checks"] == {
        "all_primary_time_varying_controls_are_t_minus_1": True,
        "forward_columns_are_outcomes_only": True,
        "placebo_leads_excluded_from_primary_columns": True,
        "contemporaneous_or_future_housing_stock_excluded": True,
    }

    manifest = json.loads(outputs["input_manifest"].read_text(encoding="utf-8"))
    assert manifest["run_id"] == "20260916T190000"
    assert manifest["seed"] is None
    assert manifest["inputs"][0]["sha256"] == EXPECTED_INPUT_SHA256
    assert manifest["outputs"]["feature_matrix"]["sha256"] == sha256_file(
        outputs["feature_matrix"]
    )
    verification = verify_materialized_day2_features(
        tmp_path, run_id="20260916T190000"
    )
    assert verification["status"] == "pass", verification["errors"]
    assert len(verification["random_audit_months"]) == 5
    assert verification["primary_sample_rows"] == 61


def test_day2_materialization_rejects_an_unpinned_input(tmp_path: Path) -> None:
    _copy_inputs(tmp_path)
    dataset = tmp_path / "data/handoff/day1/p0_monthly_dataset.csv"
    dataset.write_bytes(dataset.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="canonical input hash mismatch"):
        materialize_day2_features(
            tmp_path,
            run_id="20260916T190000",
            created_at="2026-09-16T19:00:00+03:00",
        )


def test_day2_independent_verifier_rejects_corrupted_feature(tmp_path: Path) -> None:
    _copy_inputs(tmp_path)
    outputs = materialize_day2_features(
        tmp_path,
        run_id="20260916T190000",
        created_at="2026-09-16T19:00:00+03:00",
    )
    text = outputs["feature_matrix"].read_text(encoding="utf-8")
    outputs["feature_matrix"].write_text(
        text.replace("60674,11.0132705492", "60675,11.0132705492", 1),
        encoding="utf-8",
    )
    verification = verify_materialized_day2_features(
        tmp_path, run_id="20260916T190000"
    )
    assert verification["status"] == "fail"
    assert any("feature matrix hash" in error for error in verification["errors"])


def test_day2_plan_and_graph_preserve_identification_limits() -> None:
    plan = json.loads(
        (ROOT / "config/analysis/day2_plan.v1.json").read_text(encoding="utf-8")
    )
    assert plan["evidence_ceiling"] == "adjusted association"
    assert plan["superseded_decisions"] == {"D2-D020": "D2-D026"}
    assert plan["primary_common_sample_rows"] == 61

    with (ROOT / "analysis/plans/day2_causal_edges.csv").open(
        "r", encoding="utf-8", newline=""
    ) as handle:
        edges = list(csv.DictReader(handle))
    unavailable = {edge["source_node"] for edge in edges if edge["measured"] == "false"}
    assert {
        "policy_and_funding_conditions",
        "income_and_employment",
        "housing_supply_and_construction",
        "exchange_rate",
        "expectations",
        "regulation_and_lending_standards",
    }.issubset(unavailable)
    housing_stock_edges = [
        edge for edge in edges if edge["source_node"] == "housing_loan_stock"
    ]
    assert housing_stock_edges[0]["adjustment_policy"] == "exclude_contemporaneous_and_future"
