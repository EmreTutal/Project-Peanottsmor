"""Independent arithmetic and boundary checks for the Day 2 feature mart."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import random
from pathlib import Path
from typing import Any


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def _assert_close(
    errors: list[str],
    row: dict[str, str],
    column: str,
    expected: float | None,
    *,
    tolerance: float = 1e-8,
) -> None:
    observed = row[column]
    if expected is None:
        if observed != "":
            errors.append(f"{row['month_start']} {column}: expected structural missing")
        return
    if observed == "":
        errors.append(f"{row['month_start']} {column}: unexpectedly missing")
        return
    if not math.isclose(float(observed), expected, rel_tol=tolerance, abs_tol=tolerance):
        errors.append(
            f"{row['month_start']} {column}: expected {expected!r}, observed {observed!r}"
        )


def verify_materialized_day2_features(repo_root: Path, *, run_id: str) -> dict[str, Any]:
    source_path = repo_root / "data/handoff/day1/p0_monthly_dataset.csv"
    feature_path = repo_root / "data/features/day2_feature_matrix.csv"
    quality_path = repo_root / "data/quality/day2_feature_quality.json"
    ledger_path = repo_root / "output/day2-analysis" / run_id / "transformation_ledger.csv"
    manifest_path = repo_root / "output/day2-analysis" / run_id / "input_manifest.json"
    required = [source_path, feature_path, quality_path, ledger_path, manifest_path]
    missing = [str(path.relative_to(repo_root)) for path in required if not path.is_file()]
    if missing:
        return {"status": "fail", "errors": [f"missing artifact: {path}" for path in missing]}

    _, source = _rows(source_path)
    feature_names, features = _rows(feature_path)
    errors: list[str] = []
    if len(source) != 66 or len(features) != 66:
        errors.append(f"expected 66 source and feature rows, got {len(source)} and {len(features)}")
    if [row["month_start"] for row in source] != [row["month_start"] for row in features]:
        errors.append("source and feature month sequences differ")

    usable = min(len(source), len(features))
    candidates = list(range(2, max(2, usable - 3)))
    sampled = sorted(random.Random(20260916).sample(candidates, min(5, len(candidates))))
    boundary = [index for index in (0, 1, 2, 62, 63, 64, 65) if index < usable]
    audited = sorted(set(sampled + boundary))
    sales = [float(row["housing_sales_mortgaged_count"]) for row in source]
    total = [float(row["housing_sales_total_count"]) for row in source]
    rates = [float(row["housing_loan_rate_percent"]) for row in source]
    cpi = [float(row["cpi_2025_100"]) for row in source]
    consumer = [float(row["consumer_loans_total_try_million"]) for row in source]

    for index in audited:
        row = features[index]
        _assert_close(errors, row, "mortgaged_sales_share_pct", 100 * sales[index] / total[index])
        expected_rate_change = rates[index] - rates[index - 1] if index >= 1 else None
        _assert_close(errors, row, "rate_change_pp", expected_rate_change)
        expected_lagged_cpi = (
            100 * (math.log(cpi[index - 1]) - math.log(cpi[index - 2]))
            if index >= 2
            else None
        )
        _assert_close(errors, row, "lag1_monthly_log_cpi_change_pct", expected_lagged_cpi)
        if index >= 2:
            real_previous = consumer[index - 1] / cpi[index - 1] * 100
            real_two_back = consumer[index - 2] / cpi[index - 2] * 100
            expected_credit = 100 * (math.log(real_previous) - math.log(real_two_back))
        else:
            expected_credit = None
        _assert_close(
            errors,
            row,
            "lag1_monthly_log_real_consumer_loans_change_pct",
            expected_credit,
        )
        expected_forward = sum(sales[index + 1 : index + 4]) if index + 3 < usable else None
        _assert_close(errors, row, "forward_mortgaged_sales_total_1_3", expected_forward)
        _assert_close(
            errors,
            row,
            "log_forward_mortgaged_sales_total_1_3",
            math.log(expected_forward) if expected_forward is not None else None,
        )
        expected_eligible = "true" if 2 <= index <= 62 else "false"
        if row["primary_sample_eligible"] != expected_eligible:
            errors.append(
                f"{row['month_start']} primary_sample_eligible: expected {expected_eligible}"
            )

    quality = json.loads(quality_path.read_text(encoding="utf-8"))
    if quality.get("status") != "pass":
        errors.append("feature-quality status is not pass")
    if quality.get("output_sha256") != _sha256(feature_path):
        errors.append("feature matrix hash does not match feature-quality report")
    if quality.get("primary_sample", {}).get("rows") != 61:
        errors.append("feature-quality primary sample is not 61 rows")

    ledger_names, ledger = _rows(ledger_path)
    expected_ledger_columns = {
        "feature_name",
        "source_columns",
        "formula",
        "unit",
        "time_availability",
        "lag_or_window",
        "missing_value_rule",
        "economic_rationale",
        "planned_role",
        "implemented_in",
    }
    if set(ledger_names) != expected_ledger_columns:
        errors.append("transformation ledger columns do not match the contract")
    canonical_columns = set(source[0]) if source else set()
    derived_columns = set(feature_names) - canonical_columns
    if {row["feature_name"] for row in ledger} != derived_columns:
        errors.append("transformation ledger does not cover each derived column exactly once")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("run_id") != run_id:
        errors.append("manifest run_id mismatch")
    output_records = manifest.get("outputs", {})
    if output_records.get("feature_matrix", {}).get("sha256") != _sha256(feature_path):
        errors.append("manifest feature-matrix hash mismatch")
    if output_records.get("transformation_ledger", {}).get("sha256") != _sha256(ledger_path):
        errors.append("manifest transformation-ledger hash mismatch")

    return {
        "status": "pass" if not errors else "fail",
        "run_id": run_id,
        "audited_months": [features[index]["month_start"] for index in audited],
        "random_audit_months": [features[index]["month_start"] for index in sampled],
        "boundary_audit_months": [features[index]["month_start"] for index in boundary],
        "primary_sample_rows": sum(
            row["primary_sample_eligible"] == "true" for row in features
        ),
        "errors": errors,
    }


__all__ = ["verify_materialized_day2_features"]
