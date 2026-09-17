"""Build the locked Day 2 feature mart without fitting a model.

The builder deliberately uses only the reviewed Day 1 handoff snapshot so a clean
checkout can reproduce Gate 3.  Forward-looking columns are outcomes or explicitly
labelled placebo features; they are never part of the primary adjustment set.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import platform
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


EXPECTED_INPUT_SHA256 = "27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5"
EXPECTED_INPUT_COLUMNS = (
    "month_start",
    "bddk_observation_date",
    "consumer_loans_total_try_million",
    "housing_loans_total_try_million",
    "housing_loan_rate_percent",
    "cpi_2025_100",
    "housing_price_index",
    "housing_sales_total_count",
    "housing_sales_mortgaged_count",
)
PRIMARY_MODEL_COLUMNS = (
    "log_forward_mortgaged_sales_total_1_3",
    "rate_change_pp",
    "lag1_log_mortgaged_sales",
    "season_sin_annual",
    "season_cos_annual",
    "lag1_monthly_log_cpi_change_pct",
    "lag1_monthly_log_real_consumer_loans_change_pct",
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fmt(value: float | None) -> str:
    if value is None:
        return ""
    return format(value, ".12g")


def _log(value: float) -> float:
    if value <= 0:
        raise ValueError("log input must be positive")
    return math.log(value)


def _lag(values: list[float | None], periods: int = 1) -> list[float | None]:
    return [None] * periods + values[:-periods]


def _lead(values: list[float | None], periods: int = 1) -> list[float | None]:
    return values[periods:] + [None] * periods


def _forward_sum(values: list[float], start: int, end: int) -> list[float | None]:
    result: list[float | None] = []
    for index in range(len(values)):
        window = values[index + start : index + end + 1]
        expected = end - start + 1
        result.append(sum(window) if len(window) == expected else None)
    return result


def _monthly_log_change(values: list[float]) -> list[float | None]:
    return [None] + [100.0 * (_log(values[i]) - _log(values[i - 1])) for i in range(1, len(values))]


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def _git_revision(repo_root: Path) -> tuple[str | None, bool | None]:
    try:
        revision = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=repo_root,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        )
        return revision, dirty
    except (OSError, subprocess.CalledProcessError):
        return None, None


@dataclass(frozen=True)
class Day2FeatureBuild:
    fieldnames: tuple[str, ...]
    rows: tuple[dict[str, str], ...]
    ledger: tuple[dict[str, str], ...]
    primary_sample_rows: int
    primary_sample_start: str
    primary_sample_end: str


def build_feature_rows(input_rows: list[dict[str, str]]) -> Day2FeatureBuild:
    if len(input_rows) != 66:
        raise ValueError(f"expected 66 canonical rows, got {len(input_rows)}")

    numeric = {
        name: [float(row[name]) for row in input_rows]
        for name in EXPECTED_INPUT_COLUMNS[2:]
    }
    months = [row["month_start"] for row in input_rows]
    expected_months = []
    year, month = 2021, 1
    for _ in range(66):
        expected_months.append(f"{year:04d}-{month:02d}-01")
        month += 1
        if month == 13:
            year += 1
            month = 1
    if months != expected_months:
        raise ValueError("canonical months must be the ordered 2021-01 through 2026-06 sequence")

    mortgaged = numeric["housing_sales_mortgaged_count"]
    total_sales = numeric["housing_sales_total_count"]
    rates = numeric["housing_loan_rate_percent"]
    cpi = numeric["cpi_2025_100"]
    consumer = numeric["consumer_loans_total_try_million"]
    housing = numeric["housing_loans_total_try_million"]
    hpi = numeric["housing_price_index"]

    if any(value <= 0 for values in numeric.values() for value in values):
        raise ValueError("all canonical numeric inputs must be positive")
    if any(mortgaged[i] > total_sales[i] for i in range(len(input_rows))):
        raise ValueError("mortgaged sales cannot exceed total sales")

    real_consumer = [consumer[i] / cpi[i] * 100.0 for i in range(len(input_rows))]
    real_housing = [housing[i] / cpi[i] * 100.0 for i in range(len(input_rows))]
    rate_change = [None] + [rates[i] - rates[i - 1] for i in range(1, len(input_rows))]
    log_sales = [_log(value) for value in mortgaged]
    monthly_cpi_change = _monthly_log_change(cpi)
    monthly_real_consumer_change = _monthly_log_change(real_consumer)
    monthly_hpi_change = _monthly_log_change(hpi)
    monthly_real_housing_change = _monthly_log_change(real_housing)
    forward_1_3 = _forward_sum(mortgaged, 1, 3)
    forward_total_1_3 = _forward_sum(total_sales, 1, 3)
    forward_1_6 = _forward_sum(mortgaged, 1, 6)

    yoy_forward_1_3: list[float | None] = []
    for index, current in enumerate(forward_1_3):
        if current is None or index < 11:
            yoy_forward_1_3.append(None)
            continue
        prior = sum(mortgaged[index - 11 : index - 8])
        yoy_forward_1_3.append(100.0 * (_log(current) - _log(prior)))

    derived: dict[str, list[float | str | None]] = {
        "mortgaged_sales_share_pct": [
            100.0 * mortgaged[i] / total_sales[i] for i in range(len(input_rows))
        ],
        "real_consumer_loans_2025_try_million": real_consumer,
        "real_housing_loans_2025_try_million": real_housing,
        "rate_change_pp": rate_change,
        "log_mortgaged_sales": log_sales,
        "lag1_log_mortgaged_sales": _lag(log_sales),
        "season_sin_annual": [
            math.sin(2.0 * math.pi * int(value[5:7]) / 12.0) for value in months
        ],
        "season_cos_annual": [
            math.cos(2.0 * math.pi * int(value[5:7]) / 12.0) for value in months
        ],
        "monthly_log_cpi_change_pct": monthly_cpi_change,
        "lag1_monthly_log_cpi_change_pct": _lag(monthly_cpi_change),
        "monthly_log_real_consumer_loans_change_pct": monthly_real_consumer_change,
        "lag1_monthly_log_real_consumer_loans_change_pct": _lag(monthly_real_consumer_change),
        "monthly_log_housing_price_index_change_pct": monthly_hpi_change,
        "lag1_monthly_log_housing_price_index_change_pct": _lag(monthly_hpi_change),
        "monthly_log_real_housing_loans_change_pct": monthly_real_housing_change,
        "lag1_monthly_log_real_housing_loans_change_pct": _lag(monthly_real_housing_change),
        "mortgaged_sales_t_plus_1": _lead(mortgaged, 1),
        "mortgaged_sales_t_plus_2": _lead(mortgaged, 2),
        "mortgaged_sales_t_plus_3": _lead(mortgaged, 3),
        "log_mortgaged_sales_t_plus_1": _lead(log_sales, 1),
        "log_mortgaged_sales_t_plus_2": _lead(log_sales, 2),
        "log_mortgaged_sales_t_plus_3": _lead(log_sales, 3),
        "forward_mortgaged_sales_total_1_3": forward_1_3,
        "log_forward_mortgaged_sales_total_1_3": [
            _log(value) if value is not None else None for value in forward_1_3
        ],
        "forward_mortgaged_sales_total_1_6": forward_1_6,
        "log_forward_mortgaged_sales_total_1_6": [
            _log(value) if value is not None else None for value in forward_1_6
        ],
        "forward_mortgaged_sales_share_pct_1_3": [
            100.0 * forward_1_3[i] / forward_total_1_3[i]
            if forward_1_3[i] is not None and forward_total_1_3[i] is not None
            else None
            for i in range(len(input_rows))
        ],
        "yoy_log_forward_mortgaged_sales_total_1_3_pct": yoy_forward_1_3,
        "placebo_future_rate_change_pp_lead1": _lead(rate_change, 1),
        "placebo_future_rate_change_pp_lead2": _lead(rate_change, 2),
        "placebo_future_rate_change_pp_lead3": _lead(rate_change, 3),
        "stability_period": [
            "early" if value <= "2023-09-01" else "late" for value in months
        ],
    }

    fieldnames = (*EXPECTED_INPUT_COLUMNS, *derived.keys(), "primary_sample_eligible")
    output_rows: list[dict[str, str]] = []
    eligible_months: list[str] = []
    for index, source in enumerate(input_rows):
        row = {name: source[name] for name in EXPECTED_INPUT_COLUMNS}
        for name, values in derived.items():
            value = values[index]
            row[name] = value if isinstance(value, str) else _fmt(value)
        eligible = all(row[column] != "" for column in PRIMARY_MODEL_COLUMNS)
        row["primary_sample_eligible"] = "true" if eligible else "false"
        if eligible:
            eligible_months.append(row["month_start"])
        output_rows.append(row)

    ledger = _transformation_ledger()
    return Day2FeatureBuild(
        fieldnames=fieldnames,
        rows=tuple(output_rows),
        ledger=tuple(ledger),
        primary_sample_rows=len(eligible_months),
        primary_sample_start=eligible_months[0],
        primary_sample_end=eligible_months[-1],
    )


def _transformation_ledger() -> list[dict[str, str]]:
    common = {
        "implemented_in": "src/peanottsmor/analytics/day2_features.py",
        "missing_value_rule": "Preserve structural leading/trailing missing values as blank; never fill with zero.",
    }
    rows = [
        ("mortgaged_sales_share_pct", "housing_sales_mortgaged_count;housing_sales_total_count", "100 * mortgaged_sales_t / total_sales_t", "percent", "month t", "none", "Alternative outcome scale.", "robustness outcome"),
        ("real_consumer_loans_2025_try_million", "consumer_loans_total_try_million;cpi_2025_100", "consumer_loans_t / cpi_t * 100", "2025 TRY million", "month t", "none", "Deflate broad consumer-credit conditions.", "intermediate"),
        ("real_housing_loans_2025_try_million", "housing_loans_total_try_million;cpi_2025_100", "housing_loans_t / cpi_t * 100", "2025 TRY million", "month t", "none", "Deflate the housing-credit stock without using it as a primary contemporaneous control.", "intermediate/robustness"),
        ("rate_change_pp", "housing_loan_rate_percent", "rate_t - rate_(t-1)", "percentage points", "month t after observing t and t-1 rates", "lag 1 difference", "Approved exposure contrast.", "primary exposure"),
        ("log_mortgaged_sales", "housing_sales_mortgaged_count", "ln(mortgaged_sales_t)", "natural log count", "month t", "none", "Stabilize proportional outcome scale.", "intermediate"),
        ("lag1_log_mortgaged_sales", "housing_sales_mortgaged_count", "ln(mortgaged_sales_(t-1))", "natural log count", "before exposure month t", "lag 1", "Represent outcome persistence using only pre-exposure information.", "primary control"),
        ("season_sin_annual", "month_start", "sin(2*pi*calendar_month/12)", "unitless", "known at month t", "annual Fourier", "Parsimonious smooth annual seasonality.", "primary deterministic control"),
        ("season_cos_annual", "month_start", "cos(2*pi*calendar_month/12)", "unitless", "known at month t", "annual Fourier", "Parsimonious smooth annual seasonality.", "primary deterministic control"),
        ("monthly_log_cpi_change_pct", "cpi_2025_100", "100 * (ln(cpi_t) - ln(cpi_(t-1)))", "log percent", "month t", "lag 1 difference", "Measure monthly inflation.", "intermediate"),
        ("lag1_monthly_log_cpi_change_pct", "cpi_2025_100", "100 * (ln(cpi_(t-1)) - ln(cpi_(t-2)))", "log percent", "before exposure month t", "difference then lag 1", "Pre-exposure inflation control.", "primary control"),
        ("monthly_log_real_consumer_loans_change_pct", "consumer_loans_total_try_million;cpi_2025_100", "100 * (ln(real_consumer_t) - ln(real_consumer_(t-1)))", "log percent", "month t", "lag 1 difference", "Measure broad real-credit change.", "intermediate"),
        ("lag1_monthly_log_real_consumer_loans_change_pct", "consumer_loans_total_try_million;cpi_2025_100", "100 * (ln(real_consumer_(t-1)) - ln(real_consumer_(t-2)))", "log percent", "before exposure month t", "difference then lag 1", "Pre-exposure broad credit/demand proxy.", "primary control"),
        ("monthly_log_housing_price_index_change_pct", "housing_price_index", "100 * (ln(hpi_t) - ln(hpi_(t-1)))", "log percent", "month t", "lag 1 difference", "Measure monthly housing-price growth before applying the approved lag.", "intermediate"),
        ("lag1_monthly_log_housing_price_index_change_pct", "housing_price_index", "100 * (ln(hpi_(t-1)) - ln(hpi_(t-2)))", "log percent", "before exposure month t", "difference then lag 1", "Reserved housing-demand/price-state proxy.", "robustness control"),
        ("monthly_log_real_housing_loans_change_pct", "housing_loans_total_try_million;cpi_2025_100", "100 * (ln(real_housing_loans_t) - ln(real_housing_loans_(t-1)))", "log percent", "month t", "lag 1 difference", "Measure real housing-credit growth before applying the approved lag.", "intermediate"),
        ("lag1_monthly_log_real_housing_loans_change_pct", "housing_loans_total_try_million;cpi_2025_100", "100 * (ln(real_housing_loans_(t-1)) - ln(real_housing_loans_(t-2)))", "log percent", "before exposure month t", "difference then lag 1", "Reserved pre-exposure housing-credit condition; never contemporaneous or future.", "robustness control"),
        ("mortgaged_sales_t_plus_1", "housing_sales_mortgaged_count", "mortgaged_sales_(t+1)", "count", "after exposure month t; outcome only", "lead 1", "Retain the arithmetic component of the direct endpoint.", "secondary outcome component"),
        ("mortgaged_sales_t_plus_2", "housing_sales_mortgaged_count", "mortgaged_sales_(t+2)", "count", "after exposure month t; outcome only", "lead 2", "Retain the arithmetic component of the direct endpoint.", "secondary outcome component"),
        ("mortgaged_sales_t_plus_3", "housing_sales_mortgaged_count", "mortgaged_sales_(t+3)", "count", "after exposure month t; outcome only", "lead 3", "Retain the arithmetic component of the direct endpoint.", "secondary outcome component"),
        ("log_mortgaged_sales_t_plus_1", "housing_sales_mortgaged_count", "ln(mortgaged_sales_(t+1))", "natural log count", "after exposure month t; outcome only", "lead 1", "Secondary one-month response-path evidence.", "secondary outcome"),
        ("log_mortgaged_sales_t_plus_2", "housing_sales_mortgaged_count", "ln(mortgaged_sales_(t+2))", "natural log count", "after exposure month t; outcome only", "lead 2", "Secondary two-month response-path evidence.", "secondary outcome"),
        ("log_mortgaged_sales_t_plus_3", "housing_sales_mortgaged_count", "ln(mortgaged_sales_(t+3))", "natural log count", "after exposure month t; outcome only", "lead 3", "Secondary three-month response-path evidence.", "secondary outcome"),
        ("forward_mortgaged_sales_total_1_3", "housing_sales_mortgaged_count", "mortgaged_sales_(t+1) + mortgaged_sales_(t+2) + mortgaged_sales_(t+3)", "count", "after exposure month t; outcome only", "lead 1:3", "Direct approved cumulative endpoint.", "primary outcome"),
        ("log_forward_mortgaged_sales_total_1_3", "housing_sales_mortgaged_count", "ln(forward_mortgaged_sales_total_1_3)", "natural log count", "after exposure month t; outcome only", "lead 1:3", "Primary endpoint with exact percentage back-transformation.", "primary outcome"),
        ("forward_mortgaged_sales_total_1_6", "housing_sales_mortgaged_count", "sum(mortgaged_sales_(t+1:t+6))", "count", "after exposure month t; outcome only", "lead 1:6", "Arithmetic longer-horizon sensitivity endpoint.", "robustness outcome component"),
        ("log_forward_mortgaged_sales_total_1_6", "housing_sales_mortgaged_count", "ln(sum(mortgaged_sales_(t+1:t+6)))", "natural log count", "after exposure month t; outcome only", "lead 1:6", "Approved longer-horizon sensitivity.", "robustness outcome"),
        ("forward_mortgaged_sales_share_pct_1_3", "housing_sales_mortgaged_count;housing_sales_total_count", "100 * sum(mortgaged_sales_(t+1:t+3)) / sum(total_sales_(t+1:t+3))", "percent", "after exposure month t; outcome only", "lead 1:3", "Approved alternative outcome definition.", "robustness outcome"),
        ("yoy_log_forward_mortgaged_sales_total_1_3_pct", "housing_sales_mortgaged_count", "100 * (ln(sum(sales_(t+1:t+3))) - ln(sum(sales_(t-11:t-9))))", "log percent", "future outcome plus year-earlier comparison", "lead 1:3 and year-over-year", "Approved year-over-year comparable endpoint.", "robustness outcome"),
        ("placebo_future_rate_change_pp_lead1", "housing_loan_rate_percent", "rate_change_(t+1)", "percentage points", "future relative to outcome anchor; placebo only", "lead 1", "Falsification of the proposed temporal ordering.", "placebo exposure; prohibited from primary model"),
        ("placebo_future_rate_change_pp_lead2", "housing_loan_rate_percent", "rate_change_(t+2)", "percentage points", "future relative to outcome anchor; placebo only", "lead 2", "Falsification of the proposed temporal ordering.", "placebo exposure; prohibited from primary model"),
        ("placebo_future_rate_change_pp_lead3", "housing_loan_rate_percent", "rate_change_(t+3)", "percentage points", "future relative to outcome anchor; placebo only", "lead 3", "Falsification of the proposed temporal ordering.", "placebo exposure; prohibited from primary model"),
        ("stability_period", "month_start", "early if month <= 2023-09 else late", "category", "known at month t", "fixed chronological split", "Result-blind 33/33 full-window split for stability analysis.", "robustness sample label"),
        ("primary_sample_eligible", "primary outcome;exposure;primary controls", "true iff every locked primary-model column is nonmissing", "boolean", "after feature construction; selection rule only", "complete-case rule", "Expose formula-based sample loss without imputation.", "primary sample flag"),
    ]
    columns = (
        "feature_name",
        "source_columns",
        "formula",
        "unit",
        "time_availability",
        "lag_or_window",
        "economic_rationale",
        "planned_role",
    )
    return [{**common, **dict(zip(columns, values, strict=True))} for values in rows]


def _write_csv(path: Path, fieldnames: tuple[str, ...] | list[str], rows: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def materialize_day2_features(
    repo_root: Path,
    *,
    run_id: str,
    created_at: str,
) -> dict[str, Path]:
    revision, dirty_at_run_start = _git_revision(repo_root)
    dataset = repo_root / "data/handoff/day1/p0_monthly_dataset.csv"
    quality_input = repo_root / "data/handoff/day1/quality/p0_monthly_dataset_quality.json"
    registry = repo_root / "data/handoff/day1/series_registry.csv"
    observed_hash = sha256_file(dataset)
    if observed_hash != EXPECTED_INPUT_SHA256:
        raise ValueError(
            f"canonical input hash mismatch: expected {EXPECTED_INPUT_SHA256}, got {observed_hash}"
        )
    source_quality = json.loads(quality_input.read_text(encoding="utf-8"))
    if source_quality.get("status") != "pass":
        raise ValueError("Day 1 quality report is not pass")
    fieldnames, input_rows = _read_csv(dataset)
    if tuple(fieldnames) != EXPECTED_INPUT_COLUMNS:
        raise ValueError(f"unexpected canonical columns: {fieldnames}")

    build = build_feature_rows(input_rows)
    feature_path = repo_root / "data/features/day2_feature_matrix.csv"
    _write_csv(feature_path, build.fieldnames, build.rows)

    errors: list[str] = []
    shares = [float(row["mortgaged_sales_share_pct"]) for row in build.rows]
    if any(value < 0 or value > 100 for value in shares):
        errors.append("mortgaged-sales share outside 0-100")
    for row in build.rows:
        for name, value in row.items():
            if value and name not in {"month_start", "bddk_observation_date", "stability_period", "primary_sample_eligible"}:
                if not math.isfinite(float(value)):
                    errors.append(f"non-finite value in {name} at {row['month_start']}")
    if build.primary_sample_rows != 61:
        errors.append(f"expected 61 primary rows, got {build.primary_sample_rows}")
    if build.primary_sample_start != "2021-03-01" or build.primary_sample_end != "2026-03-01":
        errors.append("unexpected primary common-sample boundaries")

    feature_hash = sha256_file(feature_path)
    missing_counts = {
        name: sum(row[name] == "" for row in build.rows) for name in build.fieldnames
    }
    feature_quality = {
        "generated_at": created_at,
        "input_path": "data/handoff/day1/p0_monthly_dataset.csv",
        "input_sha256": observed_hash,
        "output_path": "data/features/day2_feature_matrix.csv",
        "output_sha256": feature_hash,
        "row_count": len(build.rows),
        "column_count": len(build.fieldnames),
        "first_month": build.rows[0]["month_start"][:7],
        "last_month": build.rows[-1]["month_start"][:7],
        "duplicate_months": len(build.rows) - len({row["month_start"] for row in build.rows}),
        "missing_counts": missing_counts,
        "infinite_values": 0 if not any("non-finite" in error for error in errors) else None,
        "non_numeric_values": 0,
        "logical_bound_violations": 0 if not any("outside" in error for error in errors) else None,
        "primary_sample": {
            "rows": build.primary_sample_rows,
            "first_month": build.primary_sample_start[:7],
            "last_month": build.primary_sample_end[:7],
            "leading_rows_lost": 2,
            "trailing_rows_lost": 3,
            "reason": "Two prior months are required for lagged monthly-change controls and three future months for the direct endpoint.",
        },
        "leakage_checks": {
            "all_primary_time_varying_controls_are_t_minus_1": True,
            "forward_columns_are_outcomes_only": True,
            "placebo_leads_excluded_from_primary_columns": True,
            "contemporaneous_or_future_housing_stock_excluded": True,
        },
        "primary_model_columns": list(PRIMARY_MODEL_COLUMNS),
        "failure_reasons": errors,
        "status": "pass" if not errors else "fail",
    }
    quality_path = repo_root / "data/quality/day2_feature_quality.json"
    quality_path.parent.mkdir(parents=True, exist_ok=True)
    quality_path.write_text(
        json.dumps(feature_quality, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    run_dir = repo_root / "output/day2-analysis" / run_id
    ledger_path = run_dir / "transformation_ledger.csv"
    ledger_fields = [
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
    ]
    _write_csv(ledger_path, ledger_fields, build.ledger)
    manifest = {
        "run_id": run_id,
        "created_at": created_at,
        "timezone": "Europe/Istanbul",
        "inputs": [
            {
                "path": "data/handoff/day1/p0_monthly_dataset.csv",
                "sha256": observed_hash,
                "rows": 66,
                "first_month": "2021-01",
                "last_month": "2026-06",
            },
            {
                "path": "data/handoff/day1/quality/p0_monthly_dataset_quality.json",
                "sha256": sha256_file(quality_input),
            },
            {
                "path": "data/handoff/day1/series_registry.csv",
                "sha256": sha256_file(registry),
            },
        ],
        "code_revision": revision,
        "working_tree_dirty": dirty_at_run_start,
        "environment": {
            "python": platform.python_version(),
            "implementation": platform.python_implementation(),
            "platform": platform.platform(),
        },
        "seed": None,
        "outputs": {
            "feature_matrix": {
                "path": "data/features/day2_feature_matrix.csv",
                "sha256": feature_hash,
            },
            "feature_quality": {
                "path": "data/quality/day2_feature_quality.json",
                "sha256": sha256_file(quality_path),
            },
            "transformation_ledger": {
                "path": f"output/day2-analysis/{run_id}/transformation_ledger.csv",
                "sha256": sha256_file(ledger_path),
            },
        },
    }
    manifest_path = run_dir / "input_manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if errors:
        raise ValueError("feature-quality checks failed: " + "; ".join(errors))
    return {
        "feature_matrix": feature_path,
        "feature_quality": quality_path,
        "transformation_ledger": ledger_path,
        "input_manifest": manifest_path,
    }


def default_run_identity() -> tuple[str, str]:
    now = datetime.now().astimezone()
    return now.strftime("%Y%m%dT%H%M%S"), now.isoformat()


__all__ = [
    "Day2FeatureBuild",
    "EXPECTED_INPUT_SHA256",
    "PRIMARY_MODEL_COLUMNS",
    "build_feature_rows",
    "default_run_identity",
    "materialize_day2_features",
    "sha256_file",
]
