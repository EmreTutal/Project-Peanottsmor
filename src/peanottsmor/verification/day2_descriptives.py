"""Independent contract and arithmetic checks for D2-003 artifacts."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path
from typing import Any


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def _pearson(x: list[float], y: list[float]) -> float:
    mean_x = sum(x) / len(x)
    mean_y = sum(y) / len(y)
    numerator = sum((a - mean_x) * (b - mean_y) for a, b in zip(x, y, strict=True))
    denominator = math.sqrt(
        sum((a - mean_x) ** 2 for a in x) * sum((b - mean_y) ** 2 for b in y)
    )
    return numerator / denominator


def verify_day2_descriptives(repo_root: Path, *, run_id: str) -> dict[str, Any]:
    run_dir = repo_root / "output/day2-analysis" / run_id
    paths = {
        "manifest": run_dir / "input_manifest.json",
        "ledger": run_dir / "transformation_ledger.csv",
        "statistics": run_dir / "descriptive_statistics.csv",
        "correlations": run_dir / "correlation_table.csv",
        "diagnostics": run_dir / "diagnostics.csv",
        "summary": run_dir / "descriptive_summary.json",
    }
    figure_paths = sorted((run_dir / "figures").glob("*.svg")) if (run_dir / "figures").is_dir() else []
    errors = [f"missing artifact: {path.relative_to(repo_root)}" for path in paths.values() if not path.is_file()]
    if len(figure_paths) != 4:
        errors.append(f"expected four SVG figures, got {len(figure_paths)}")
    if errors:
        return {"status": "fail", "run_id": run_id, "errors": errors}

    feature_path = repo_root / "data/features/day2_feature_matrix.csv"
    _, features = _rows(feature_path)
    if len(features) != 66:
        errors.append(f"expected 66 feature rows, got {len(features)}")

    statistic_fields, statistics = _rows(paths["statistics"])
    expected_statistic_fields = [
        "section", "variable", "unit", "transformation", "source", "group",
        "statistic", "value", "n_obs", "period_start", "period_end",
    ]
    if statistic_fields != expected_statistic_fields:
        errors.append("descriptive-statistics columns do not match the contract")
    if len(statistics) != 234:
        errors.append(f"expected 234 descriptive rows, got {len(statistics)}")

    lookup = {
        (row["section"], row["variable"], row["group"], row["statistic"]): row
        for row in statistics
    }
    rates = [float(row["housing_loan_rate_percent"]) for row in features]
    expected_mean = sum(rates) / len(rates)
    observed_mean = float(
        lookup[("overall", "housing_loan_rate_percent", "all_months", "mean")]["value"]
    )
    if not math.isclose(observed_mean, expected_mean, rel_tol=1e-10, abs_tol=1e-10):
        errors.append("housing-loan-rate mean does not independently recompute")

    correlation_fields, correlations = _rows(paths["correlations"])
    if correlation_fields != [
        "variable_x", "variable_y", "correlation", "n_obs", "sample_definition", "evidence_level"
    ]:
        errors.append("correlation-table columns do not match the contract")
    if len(correlations) != 28:
        errors.append(f"expected 28 upper-triangle correlation rows, got {len(correlations)}")
    if any(row["n_obs"] != "61" for row in correlations):
        errors.append("correlations are not all bound to the 61-row primary common sample")
    primary = [row for row in features if row["primary_sample_eligible"] == "true"]
    x = [float(row["log_forward_mortgaged_sales_total_1_3"]) for row in primary]
    y = [float(row["rate_change_pp"]) for row in primary]
    expected_corr = _pearson(x, y)
    observed_corr_row = next(
        row for row in correlations
        if row["variable_x"] == "log_forward_mortgaged_sales_total_1_3"
        and row["variable_y"] == "rate_change_pp"
    )
    if not math.isclose(float(observed_corr_row["correlation"]), expected_corr, rel_tol=1e-10, abs_tol=1e-10):
        errors.append("primary descriptive correlation does not independently recompute")

    diagnostic_fields, diagnostics = _rows(paths["diagnostics"])
    if diagnostic_fields != [
        "model_id", "diagnostic", "statistic", "value", "reference_or_threshold", "status", "interpretation"
    ]:
        errors.append("diagnostic columns do not match the artifact contract")
    if any(row["model_id"] != "PREMODEL-D2-003" for row in diagnostics):
        errors.append("a diagnostic row is not marked as pre-model")
    if any(not math.isfinite(float(row["value"])) for row in diagnostics):
        errors.append("diagnostics contain a non-finite statistic")
    if sum(row["diagnostic"].startswith("adf:") for row in diagnostics) != 12:
        errors.append("expected 12 ADF diagnostic rows")
    if sum(row["diagnostic"].startswith("kpss:") for row in diagnostics) != 12:
        errors.append("expected 12 KPSS diagnostic rows")
    if sum(row["diagnostic"].startswith("fixed_window_stability:") for row in diagnostics) != 3:
        errors.append("expected three fixed-window stability rows")
    if any(
        row["status"] == "investigate_keep_in_primary" and "retained" not in row["interpretation"]
        for row in diagnostics
    ):
        errors.append("an unusual-month flag does not explicitly retain the observation")

    required_figure_tokens = ("2021-01–2026-06", "Evidence: descriptive", "Sources:")
    for path in figure_paths:
        text = path.read_text(encoding="utf-8")
        if any(token not in text for token in required_figure_tokens):
            errors.append(f"figure label contract failed: {path.name}")
        if "<svg" not in text or "</svg>" not in text:
            errors.append(f"invalid SVG envelope: {path.name}")

    summary = json.loads(paths["summary"].read_text(encoding="utf-8"))
    if summary.get("evidence_level") != "descriptive" or summary.get("claim_limits") != {
        "primary_exposure_coefficient_estimated": False,
        "adjusted_association_established": False,
        "causal_effect_established": False,
    }:
        errors.append("summary does not preserve the descriptive claim ceiling")
    if summary.get("diagnostics", {}).get("flagged_month_policy") != "retain_all":
        errors.append("summary does not preserve unusual observations")

    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    if manifest.get("run_id") != run_id or manifest.get("stage") != "D2-003":
        errors.append("manifest identity mismatch")
    for relative_path, expected_hash in manifest.get("outputs", {}).items():
        target = repo_root / relative_path
        if not target.is_file() or _sha256(target) != expected_hash:
            errors.append(f"manifest output hash mismatch: {relative_path}")

    return {
        "status": "pass" if not errors else "fail",
        "run_id": run_id,
        "descriptive_rows": len(statistics),
        "correlation_rows": len(correlations),
        "diagnostic_rows": len(diagnostics),
        "figure_count": len(figure_paths),
        "primary_sample_rows": len(primary),
        "errors": errors,
    }


__all__ = ["verify_day2_descriptives"]
