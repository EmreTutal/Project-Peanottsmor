"""Deterministic Gate 4 descriptives and pre-model diagnostics for Day 2."""

from __future__ import annotations

import csv
import hashlib
import html
import json
import math
import platform
import subprocess
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import numpy as np


PERIOD = "2021-01–2026-06"
MODEL_ID = "PREMODEL-D2-003"
DIAGNOSTIC_CODE_PATH = "src/peanottsmor/analytics/day2_descriptives.py"
SUMMARY_META = {
    "consumer_loans_total_try_million": ("TRY million", "level", "BDDK weekly; month-end"),
    "housing_loans_total_try_million": ("TRY million", "level", "BDDK weekly; month-end"),
    "real_consumer_loans_2025_try_million": ("2025 TRY million", "CPI-deflated level", "BDDK + TCMB EVDS CPI"),
    "real_housing_loans_2025_try_million": ("2025 TRY million", "CPI-deflated level", "BDDK + TCMB EVDS CPI"),
    "housing_loan_rate_percent": ("percent", "monthly mean level", "TCMB EVDS"),
    "rate_change_pp": ("percentage points", "monthly first difference", "TCMB EVDS"),
    "cpi_2025_100": ("2025=100 index", "level", "TCMB EVDS"),
    "housing_price_index": ("index", "level", "TCMB EVDS"),
    "housing_sales_total_count": ("count", "monthly flow", "TCMB EVDS / TÜİK"),
    "housing_sales_mortgaged_count": ("count", "monthly flow", "TCMB EVDS / TÜİK"),
    "mortgaged_sales_share_pct": ("percent", "monthly ratio", "TCMB EVDS / TÜİK"),
    "log_mortgaged_sales": ("natural log count", "natural log", "TCMB EVDS / TÜİK"),
    "log_forward_mortgaged_sales_total_1_3": ("natural log count", "log of t+1:t+3 total", "TCMB EVDS / TÜİK"),
    "lag1_monthly_log_cpi_change_pct": ("log percent", "monthly log change ending t-1", "TCMB EVDS"),
    "lag1_monthly_log_real_consumer_loans_change_pct": ("log percent", "real monthly log change ending t-1", "BDDK + TCMB EVDS CPI"),
}
CORRELATION_VARIABLES = (
    "log_forward_mortgaged_sales_total_1_3",
    "rate_change_pp",
    "lag1_log_mortgaged_sales",
    "season_sin_annual",
    "season_cos_annual",
    "lag1_monthly_log_cpi_change_pct",
    "lag1_monthly_log_real_consumer_loans_change_pct",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_revision(repo_root: Path) -> tuple[str | None, bool | None]:
    try:
        revision = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo_root, check=True, capture_output=True, text=True
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "status", "--porcelain"], cwd=repo_root, check=True, capture_output=True, text=True
            ).stdout.strip()
        )
        return revision, dirty
    except (OSError, subprocess.CalledProcessError):
        return None, None


def _read_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _write_csv(path: Path, fieldnames: Sequence[str], rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _series(rows: list[dict[str, str]], name: str) -> np.ndarray:
    return np.asarray(
        [float(row[name]) if row.get(name, "") != "" else np.nan for row in rows], dtype=float
    )


def _finite(values: np.ndarray) -> np.ndarray:
    return values[np.isfinite(values)]


def _fmt(value: float) -> str:
    return format(float(value), ".12g")


def _human(value: float, decimals: int = 2) -> str:
    return f"{float(value):,.{decimals}f}"


def _summary_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    output: list[dict[str, str]] = []
    for variable, (unit, transformation, source) in SUMMARY_META.items():
        values = _finite(_series(rows, variable))
        statistics = {
            "count": float(values.size),
            "mean": float(np.mean(values)),
            "std_dev": float(np.std(values, ddof=1)) if values.size > 1 else math.nan,
            "minimum": float(np.min(values)),
            "p25": float(np.quantile(values, 0.25)),
            "median": float(np.median(values)),
            "p75": float(np.quantile(values, 0.75)),
            "maximum": float(np.max(values)),
        }
        for statistic, value in statistics.items():
            output.append(
                {
                    "section": "overall",
                    "variable": variable,
                    "unit": unit,
                    "transformation": transformation,
                    "source": source,
                    "group": "all_months",
                    "statistic": statistic,
                    "value": _fmt(value),
                    "n_obs": str(values.size),
                    "period_start": "2021-01",
                    "period_end": "2026-06",
                }
            )

    month_numbers = np.asarray([int(row["month_start"][5:7]) for row in rows])
    for variable in (
        "housing_sales_total_count",
        "housing_sales_mortgaged_count",
        "mortgaged_sales_share_pct",
    ):
        unit, transformation, source = SUMMARY_META[variable]
        values = _series(rows, variable)
        for month in range(1, 13):
            group_values = values[month_numbers == month]
            for statistic, value in (
                ("mean", np.mean(group_values)),
                ("median", np.median(group_values)),
                ("std_dev", np.std(group_values, ddof=1)),
            ):
                output.append(
                    {
                        "section": "month_of_year",
                        "variable": variable,
                        "unit": unit,
                        "transformation": transformation,
                        "source": source,
                        "group": f"month_{month:02d}",
                        "statistic": statistic,
                        "value": _fmt(value),
                        "n_obs": str(group_values.size),
                        "period_start": "2021-01",
                        "period_end": "2026-06",
                    }
                )

    for variable in ("housing_sales_mortgaged_count", "rate_change_pp", "mortgaged_sales_share_pct"):
        unit, transformation, source = SUMMARY_META[variable]
        for group, start, end in (("early", 0, 33), ("late", 33, 66)):
            values = _finite(_series(rows[start:end], variable))
            output.append(
                {
                    "section": "fixed_stability_window",
                    "variable": variable,
                    "unit": unit,
                    "transformation": transformation,
                    "source": source,
                    "group": group,
                    "statistic": "mean",
                    "value": _fmt(np.mean(values)),
                    "n_obs": str(values.size),
                    "period_start": rows[start]["month_start"][:7],
                    "period_end": rows[end - 1]["month_start"][:7],
                }
            )
    return output


def _correlation_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    output: list[dict[str, str]] = []
    primary_mask = np.asarray([row["primary_sample_eligible"] == "true" for row in rows])
    for left_index, left in enumerate(CORRELATION_VARIABLES):
        x = _series(rows, left)
        for right in CORRELATION_VARIABLES[left_index:]:
            y = _series(rows, right)
            mask = primary_mask & np.isfinite(x) & np.isfinite(y)
            correlation = float(np.corrcoef(x[mask], y[mask])[0, 1])
            output.append(
                {
                    "variable_x": left,
                    "variable_y": right,
                    "correlation": _fmt(correlation),
                    "n_obs": str(int(mask.sum())),
                    "sample_definition": "locked 61-row primary common sample",
                    "evidence_level": "descriptive",
                }
            )
    return output


def _autocorrelation(values: np.ndarray, lag: int) -> tuple[float, int]:
    finite = _finite(values)
    if finite.size <= lag:
        return math.nan, 0
    return float(np.corrcoef(finite[lag:], finite[:-lag])[0, 1]), int(finite.size - lag)


def _ols(y: np.ndarray, x: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    beta, _, rank, _ = np.linalg.lstsq(x, y, rcond=None)
    if rank < x.shape[1]:
        raise ValueError("diagnostic design matrix is rank deficient")
    residuals = y - x @ beta
    degrees = y.size - x.shape[1]
    if degrees <= 0:
        raise ValueError("diagnostic regression has no residual degrees of freedom")
    sigma2 = float(residuals @ residuals / degrees)
    covariance = sigma2 * np.linalg.inv(x.T @ x)
    return beta, covariance, sigma2


def _adf_statistic(values: np.ndarray, lag: int, trend: bool) -> tuple[float, int]:
    y = _finite(values)
    delta = np.diff(y)
    dependent: list[float] = []
    design: list[list[float]] = []
    for t in range(lag + 1, y.size):
        row = [1.0, float(y[t - 1])]
        row.extend(float(y[t - offset] - y[t - offset - 1]) for offset in range(1, lag + 1))
        if trend:
            row.append(float(t))
        dependent.append(float(y[t] - y[t - 1]))
        design.append(row)
    beta, covariance, _ = _ols(np.asarray(dependent), np.asarray(design))
    return float(beta[1] / math.sqrt(covariance[1, 1])), len(dependent)


def _kpss_statistic(values: np.ndarray, bandwidth: int, trend: bool) -> tuple[float, int]:
    y = _finite(values)
    columns = [np.ones(y.size)]
    if trend:
        columns.append(np.arange(1, y.size + 1, dtype=float))
    x = np.column_stack(columns)
    beta, _, _ = _ols(y, x)
    residuals = y - x @ beta
    cumulative = np.cumsum(residuals)
    gamma0 = float(residuals @ residuals / y.size)
    long_run = gamma0
    for lag in range(1, bandwidth + 1):
        gamma = float(residuals[lag:] @ residuals[:-lag] / y.size)
        long_run += 2.0 * (1.0 - lag / (bandwidth + 1.0)) * gamma
    return float(np.sum(cumulative**2) / (y.size**2 * long_run)), int(y.size)


def _fourier_r_squared(rows: list[dict[str, str]]) -> tuple[float, int]:
    y = _series(rows, "log_mortgaged_sales")
    x = np.column_stack(
        [np.ones(y.size), _series(rows, "season_sin_annual"), _series(rows, "season_cos_annual")]
    )
    beta, _, _ = _ols(y, x)
    residuals = y - x @ beta
    total = float(np.sum((y - np.mean(y)) ** 2))
    return 1.0 - float(residuals @ residuals) / total, int(y.size)


def _diagnostic_row(
    diagnostic: str,
    statistic: str,
    value: float,
    reference: str,
    status: str,
    interpretation: str,
) -> dict[str, str]:
    return {
        "model_id": MODEL_ID,
        "diagnostic": diagnostic,
        "statistic": statistic,
        "value": _fmt(value),
        "reference_or_threshold": reference,
        "status": status,
        "interpretation": interpretation,
    }


def _diagnostic_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    output: list[dict[str, str]] = []
    diagnostic_variables = {
        "housing_loan_rate_percent": _series(rows, "housing_loan_rate_percent"),
        "rate_change_pp": _series(rows, "rate_change_pp"),
        "log_mortgaged_sales": _series(rows, "log_mortgaged_sales"),
        "log_housing_price_index": np.log(_series(rows, "housing_price_index")),
        "log_real_consumer_loans": np.log(_series(rows, "real_consumer_loans_2025_try_million")),
        "log_real_housing_loans": np.log(_series(rows, "real_housing_loans_2025_try_million")),
    }
    for variable, values in diagnostic_variables.items():
        for lag in (1, 3, 6, 12):
            value, n_obs = _autocorrelation(values, lag)
            output.append(
                _diagnostic_row(
                    f"autocorrelation:{variable}",
                    f"pearson_lag_{lag}",
                    value,
                    f"context only; n_pairs={n_obs}",
                    "report",
                    "Persistence diagnostic; it does not select or reject the locked model by itself.",
                )
            )
        for trend, label, critical in ((False, "constant", -2.90), (True, "constant_trend", -3.47)):
            value, n_obs = _adf_statistic(values, lag=1, trend=trend)
            status = "unit_root_rejected_5pct_approx" if value < critical else "unit_root_not_rejected"
            output.append(
                _diagnostic_row(
                    f"adf:{variable}:{label}",
                    "tau",
                    value,
                    f"approximate 5% critical={critical}; fixed lag=1; n={n_obs}",
                    status,
                    "Complementary small-sample diagnostic; no automatic model-family change is authorized.",
                )
            )
        for trend, label, critical in ((False, "level_stationary", 0.463), (True, "trend_stationary", 0.146)):
            value, n_obs = _kpss_statistic(values, bandwidth=4, trend=trend)
            status = "stationarity_not_rejected_5pct_approx" if value < critical else "stationarity_rejected"
            output.append(
                _diagnostic_row(
                    f"kpss:{variable}:{label}",
                    "kpss",
                    value,
                    f"approximate 5% critical={critical}; Bartlett bandwidth=4; n={n_obs}",
                    status,
                    "Complementary small-sample diagnostic; disagreement with ADF is reported as ambiguity.",
                )
            )

    fourier_r2, n_obs = _fourier_r_squared(rows)
    output.append(
        _diagnostic_row(
            "seasonality:annual_fourier",
            "descriptive_r_squared",
            fourier_r2,
            f"constant + one annual sine/cosine pair; n={n_obs}",
            "report",
            "Descriptive coverage of log-sales seasonality; not a model-selection score.",
        )
    )

    for variable in ("rate_change_pp", "log_mortgaged_sales", "mortgaged_sales_share_pct"):
        values = _series(rows, variable)
        early = _finite(values[:33])
        late = _finite(values[33:])
        pooled = math.sqrt((float(np.var(early, ddof=1)) + float(np.var(late, ddof=1))) / 2.0)
        smd = (float(np.mean(late)) - float(np.mean(early))) / pooled if pooled > 0 else 0.0
        status = "material_window_difference" if abs(smd) >= 0.5 else "limited_window_difference"
        output.append(
            _diagnostic_row(
                f"fixed_window_stability:{variable}",
                "standardized_mean_difference_late_minus_early",
                smd,
                "|SMD| >= 0.5 is a contextual instability flag; fixed 2023-09/2023-10 boundary",
                status,
                "The split was fixed before inspection and does not exclude either window.",
            )
        )

    for variable in ("rate_change_pp", "housing_sales_mortgaged_count", "mortgaged_sales_share_pct"):
        values = _series(rows, variable)
        finite_values = _finite(values)
        q1, q3 = np.quantile(finite_values, (0.25, 0.75))
        iqr = q3 - q1
        low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        for index, value in enumerate(values):
            if np.isfinite(value) and (value < low or value > high):
                output.append(
                    _diagnostic_row(
                        f"univariate_iqr_flag:{variable}:{rows[index]['month_start'][:7]}",
                        "observed_value",
                        float(value),
                        f"Tukey fences [{_fmt(low)}, {_fmt(high)}]",
                        "investigate_keep_in_primary",
                        "Candidate unusual month only; it is retained and does not define a breakpoint.",
                    )
                )
    return output


def _polyline(
    values: np.ndarray,
    left: float,
    top: float,
    width: float,
    height: float,
    minimum: float,
    maximum: float,
) -> str:
    span = maximum - minimum or 1.0
    points = []
    for index, value in enumerate(values):
        if not np.isfinite(value):
            continue
        x = left + width * index / max(1, values.size - 1)
        y = top + height * (1.0 - (float(value) - minimum) / span)
        points.append(f"{x:.2f},{y:.2f}")
    return " ".join(points)


def _write_svg(
    path: Path,
    title: str,
    panels: list[tuple[str, list[tuple[str, np.ndarray, str]]]],
) -> None:
    width = 1100
    panel_height = 190
    height = 100 + panel_height * len(panels) + 70
    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="45" y="38" font-family="Arial" font-size="22" font-weight="bold">{html.escape(title)}</text>',
        f'<text x="45" y="64" font-family="Arial" font-size="13">Period: {PERIOD} | Evidence: descriptive | No result-selected regime markers</text>',
    ]
    for panel_index, (panel_title, series) in enumerate(panels):
        top = 94 + panel_index * panel_height
        chart_top, chart_height = top + 35, 105
        chart_left, chart_width = 75, 950
        all_values = np.concatenate([_finite(values) for _, values, _ in series])
        minimum, maximum = float(np.min(all_values)), float(np.max(all_values))
        elements.extend(
            [
                f'<text x="45" y="{top + 18}" font-family="Arial" font-size="14" font-weight="bold">{html.escape(panel_title)}</text>',
                f'<line x1="{chart_left}" y1="{chart_top}" x2="{chart_left}" y2="{chart_top + chart_height}" stroke="#777"/>',
                f'<line x1="{chart_left}" y1="{chart_top + chart_height}" x2="{chart_left + chart_width}" y2="{chart_top + chart_height}" stroke="#777"/>',
                f'<text x="8" y="{chart_top + 8}" font-family="Arial" font-size="11">{maximum:.3g}</text>',
                f'<text x="8" y="{chart_top + chart_height}" font-family="Arial" font-size="11">{minimum:.3g}</text>',
                f'<text x="{chart_left}" y="{chart_top + chart_height + 18}" font-family="Arial" font-size="11">2021-01</text>',
                f'<text x="{chart_left + chart_width - 50}" y="{chart_top + chart_height + 18}" font-family="Arial" font-size="11">2026-06</text>',
            ]
        )
        legend_x = 720
        for series_index, (label, values, color) in enumerate(series):
            elements.append(
                f'<polyline fill="none" stroke="{color}" stroke-width="2" points="{_polyline(values, chart_left, chart_top, chart_width, chart_height, minimum, maximum)}"/>'
            )
            elements.append(
                f'<text x="{legend_x}" y="{top + 18 + 16 * series_index}" font-family="Arial" font-size="11" fill="{color}">{html.escape(label)}</text>'
            )
    footer_y = height - 28
    elements.append(
        f'<text x="45" y="{footer_y}" font-family="Arial" font-size="11">Sources: BDDK weekly stocks (month-end); TCMB EVDS monthly/weekly-derived series; sales via TÜİK series in EVDS.</text>'
    )
    elements.append("</svg>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(elements) + "\n", encoding="utf-8")


def _write_figures(rows: list[dict[str, str]], figure_dir: Path) -> list[Path]:
    colors = ("#1565c0", "#c62828", "#2e7d32")
    figures: list[tuple[str, str, list[tuple[str, list[tuple[str, np.ndarray, str]]]]]] = [
        (
            "canonical_levels.svg",
            "Canonical levels",
            [
                ("Housing-loan rate | percent | monthly mean | TCMB EVDS", [("housing_loan_rate_percent", _series(rows, "housing_loan_rate_percent"), colors[0])]),
                ("CPI | 2025=100 index | level | TCMB EVDS", [("cpi_2025_100", _series(rows, "cpi_2025_100"), colors[1])]),
                ("Housing price index | index | level | TCMB EVDS", [("housing_price_index", _series(rows, "housing_price_index"), colors[2])]),
                ("Housing sales | count | monthly flow | TCMB EVDS/TÜİK", [("total sales", _series(rows, "housing_sales_total_count"), colors[0]), ("mortgaged sales", _series(rows, "housing_sales_mortgaged_count"), colors[1])]),
            ],
        ),
        (
            "credit_nominal_real.svg",
            "Nominal and CPI-deflated credit stocks",
            [
                ("Consumer loans | nominal TRY million | BDDK month-end", [("nominal consumer loans", _series(rows, "consumer_loans_total_try_million"), colors[0])]),
                ("Consumer loans | 2025 TRY million | BDDK + TCMB EVDS CPI", [("real consumer loans", _series(rows, "real_consumer_loans_2025_try_million"), colors[1])]),
                ("Housing loans | nominal TRY million | BDDK month-end", [("nominal housing loans", _series(rows, "housing_loans_total_try_million"), colors[0])]),
                ("Housing loans | 2025 TRY million | BDDK + TCMB EVDS CPI", [("real housing loans", _series(rows, "real_housing_loans_2025_try_million"), colors[1])]),
            ],
        ),
        (
            "sales_rate_share.svg",
            "Sales, mortgage share, and rate change",
            [
                ("Mortgaged sales | count | monthly flow | TCMB EVDS/TÜİK", [("mortgaged sales", _series(rows, "housing_sales_mortgaged_count"), colors[0])]),
                ("Mortgage share | percent | mortgaged / total | TCMB EVDS/TÜİK", [("mortgage share", _series(rows, "mortgaged_sales_share_pct"), colors[1])]),
                ("Housing-loan-rate change | percentage points | monthly difference | TCMB EVDS", [("rate change", _series(rows, "rate_change_pp"), colors[2])]),
            ],
        ),
        (
            "primary_transformed_series.svg",
            "Pre-specified transformed series",
            [
                ("Primary endpoint | log t+1:t+3 mortgaged-sales total | TCMB EVDS/TÜİK", [("log forward total", _series(rows, "log_forward_mortgaged_sales_total_1_3"), colors[0])]),
                ("Exposure | monthly rate change in percentage points | TCMB EVDS", [("rate change", _series(rows, "rate_change_pp"), colors[1])]),
                ("Inflation control | lagged monthly log percent | TCMB EVDS", [("lagged CPI change", _series(rows, "lag1_monthly_log_cpi_change_pct"), colors[2])]),
                ("Broad-credit control | lagged real monthly log percent | BDDK + CPI", [("lagged real consumer-loan change", _series(rows, "lag1_monthly_log_real_consumer_loans_change_pct"), colors[0])]),
            ],
        ),
    ]
    paths: list[Path] = []
    for filename, title, panels in figures:
        path = figure_dir / filename
        _write_svg(path, title, panels)
        paths.append(path)
    return paths


def materialize_day2_descriptives(
    repo_root: Path,
    *,
    run_id: str,
    created_at: str,
    parent_feature_run_id: str,
) -> dict[str, Path]:
    revision, dirty_at_run_start = _git_revision(repo_root)
    feature_path = repo_root / "data/features/day2_feature_matrix.csv"
    quality_path = repo_root / "data/quality/day2_feature_quality.json"
    plan_path = repo_root / "analysis/plans/day2_analysis_plan.md"
    graph_path = repo_root / "analysis/plans/day2_causal_edges.csv"
    parent_ledger = repo_root / "output/day2-analysis" / parent_feature_run_id / "transformation_ledger.csv"
    for path in (feature_path, quality_path, plan_path, graph_path, parent_ledger):
        if not path.is_file():
            raise ValueError(f"required D2-003 input is missing: {path.relative_to(repo_root)}")
    quality = json.loads(quality_path.read_text(encoding="utf-8"))
    if quality.get("status") != "pass" or quality.get("output_sha256") != _sha256(feature_path):
        raise ValueError("D2-002 feature quality or hash gate failed")
    rows = _read_rows(feature_path)
    if len(rows) != 66 or sum(row["primary_sample_eligible"] == "true" for row in rows) != 61:
        raise ValueError("unexpected feature-mart coverage")

    run_dir = repo_root / "output/day2-analysis" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = run_dir / "transformation_ledger.csv"
    ledger_path.write_bytes(parent_ledger.read_bytes())
    descriptive_path = run_dir / "descriptive_statistics.csv"
    correlation_path = run_dir / "correlation_table.csv"
    diagnostics_path = run_dir / "diagnostics.csv"
    summary = _summary_rows(rows)
    correlations = _correlation_rows(rows)
    diagnostics = _diagnostic_rows(rows)
    _write_csv(
        descriptive_path,
        ["section", "variable", "unit", "transformation", "source", "group", "statistic", "value", "n_obs", "period_start", "period_end"],
        summary,
    )
    _write_csv(
        correlation_path,
        ["variable_x", "variable_y", "correlation", "n_obs", "sample_definition", "evidence_level"],
        correlations,
    )
    _write_csv(
        diagnostics_path,
        ["model_id", "diagnostic", "statistic", "value", "reference_or_threshold", "status", "interpretation"],
        diagnostics,
    )
    figure_paths = _write_figures(rows, run_dir / "figures")

    rate = _finite(_series(rows, "housing_loan_rate_percent"))
    sales = _finite(_series(rows, "housing_sales_mortgaged_count"))
    share = _finite(_series(rows, "mortgaged_sales_share_pct"))
    primary_corr = next(
        float(row["correlation"])
        for row in correlations
        if row["variable_x"] == "log_forward_mortgaged_sales_total_1_3"
        and row["variable_y"] == "rate_change_pp"
    )
    flagged_months = sorted(
        {
            row["diagnostic"].rsplit(":", 1)[-1]
            for row in diagnostics
            if row["status"] == "investigate_keep_in_primary"
        }
    )
    stationarity_rejections = sum(row["status"] == "stationarity_rejected" for row in diagnostics)
    unit_root_nonrejections = sum(row["status"] == "unit_root_not_rejected" for row in diagnostics)
    report_path = run_dir / "day2_descriptive_report.md"
    report_path.write_text(
        "\n".join(
            [
                "# Day 2 Descriptive Evidence and Pre-Model Diagnostics",
                "",
                f"Run `{run_id}` | Period {PERIOD} | Evidence level: **descriptive**",
                "",
                "No primary exposure coefficient is estimated in this report. All 66 months remain in the feature mart; the locked primary common sample contains 61 exposure months.",
                "",
                "## Descriptive snapshot",
                "",
                f"- The housing-loan rate ranged from {_human(np.min(rate))}% to {_human(np.max(rate))}% (mean {_human(np.mean(rate))}%).",
                f"- Monthly mortgaged sales ranged from {_human(np.min(sales), 0)} to {_human(np.max(sales), 0)} (mean {_human(np.mean(sales), 0)}).",
                f"- The mortgaged-sales share ranged from {_human(np.min(share))}% to {_human(np.max(share))}% (mean {_human(np.mean(share))}%).",
                f"- In the locked 61-row common sample, the descriptive correlation between monthly rate change and the log next-three-month sales total is {_human(primary_corr, 3)}; this is not an adjusted or causal estimate.",
                "- Nominal and CPI-deflated credit stocks are shown under separate labels and scales.",
                "",
                "## Pre-model diagnostics",
                "",
                f"ADF/KPSS checks produced {unit_root_nonrejections} unit-root non-rejections and {stationarity_rejections} stationarity rejections across level/trend views. Small-sample disagreement is treated as diagnostic ambiguity, not as permission to change the locked model.",
                f"Candidate unusual months under predeclared Tukey fences: {', '.join(flagged_months) if flagged_months else 'none'}. Every flagged month is retained.",
                "The fixed early/late split is 2021-01–2023-09 versus 2023-10–2026-06; no breakpoint was selected from the outcome.",
                "",
                "## Interpretation boundary",
                "",
                "These artifacts describe levels, transformations, persistence, seasonality, and possible instability. They do not establish an adjusted association, prediction improvement, or causal effect. D2-004 may proceed only under the locked specification and its hard diagnostic-downgrade rule.",
                "",
                "## Machine-readable evidence",
                "",
                "- `descriptive_statistics.csv`",
                "- `correlation_table.csv`",
                "- `diagnostics.csv`",
                "- `figures/`",
                "",
            ]
        ),
        encoding="utf-8",
    )

    output_paths = [descriptive_path, correlation_path, diagnostics_path, report_path, ledger_path, *figure_paths]
    manifest = {
        "run_id": run_id,
        "created_at": created_at,
        "timezone": "Europe/Istanbul",
        "stage": "D2-003",
        "parent_feature_run_id": parent_feature_run_id,
        "inputs": [
            {"path": str(feature_path.relative_to(repo_root)).replace("\\", "/"), "sha256": _sha256(feature_path), "rows": 66, "first_month": "2021-01", "last_month": "2026-06"},
            {"path": str(quality_path.relative_to(repo_root)).replace("\\", "/"), "sha256": _sha256(quality_path)},
            {"path": str(plan_path.relative_to(repo_root)).replace("\\", "/"), "sha256": _sha256(plan_path)},
            {"path": str(graph_path.relative_to(repo_root)).replace("\\", "/"), "sha256": _sha256(graph_path)},
        ],
        "code_revision": revision,
        "working_tree_dirty": dirty_at_run_start,
        "environment": {"python": platform.python_version(), "numpy": np.__version__, "platform": platform.platform()},
        "seed": 20260916,
        "diagnostic_conventions": {
            "adf": "constant and constant+trend; fixed lag 1; approximate 5% critical values",
            "kpss": "level and trend stationarity; Bartlett bandwidth 4; approximate 5% critical values",
            "unusual_months": "Tukey 1.5 IQR fences; retain all observations",
            "stability_split": "fixed full-window midpoint: 2023-09 / 2023-10",
        },
        "outputs": {
            str(path.relative_to(repo_root)).replace("\\", "/"): _sha256(path) for path in output_paths
        },
    }
    manifest_path = run_dir / "input_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "manifest": manifest_path,
        "descriptive_statistics": descriptive_path,
        "correlation_table": correlation_path,
        "diagnostics": diagnostics_path,
        "report": report_path,
        "figures": run_dir / "figures",
    }


__all__ = ["materialize_day2_descriptives"]
