"""Verified-value extractors used by declarative generic recipes.

The functions deliberately accept the neutral object type from ``spec.py`` so
recipe modules do not import the verification package during registry startup.
The verification entry point supplies its immutable ``VerificationInput``.
"""

from __future__ import annotations

from typing import Any, cast


Extracted = tuple[dict[str, int | float | str | bool], dict[str, str]]


def _data(value: object) -> Any:
    return cast(Any, value)


def registered_series_table_values(data: object, passed_ids: frozenset[str]) -> Extracted:
    required = {"flexible_series.registered_table", "common.evidence_binding", "common.series_binding"}
    if not required <= passed_ids:
        return {}, {}
    summary = _data(data).summary
    return {
        "start_month": str(summary["start_month"]),
        "end_month": str(summary["end_month"]),
        "row_count": int(summary["row_count"]),
        "series_count": len(summary["series_ids"]),
    }, {"row_count": "count", "series_count": "count"}


def external_monthly_series_values(data: object, passed_ids: frozenset[str]) -> Extracted:
    required = {"flexible_series.external_table", "common.evidence_binding", "common.series_binding"}
    if not required <= passed_ids:
        return {}, {}
    summary = _data(data).summary
    return {
        "start_month": str(summary["start_month"]), "end_month": str(summary["end_month"]),
        "row_count": int(summary["row_count"]), "column": str(summary["column"]),
        "unit": str(summary["unit"]), "measure_type": str(summary["measure_type"]),
    }, {"row_count": "count", "column": "column_id", "unit": "unit", "measure_type": "measure_type"}


def operator_continuation_values(data: object, passed_ids: frozenset[str]) -> Extracted:
    verified_data = _data(data)
    summary = verified_data.summary
    operation = str(summary.get("operation", ""))
    required = {
        "continuation.parent_preserved", "continuation.inputs_match_parent",
        "continuation.matches_operator", f"operator.{operation}_recomputed",
        "common.evidence_binding", "common.series_binding",
    }
    if not required <= passed_ids:
        return {}, {}
    values: dict[str, int | float | str | bool] = {
        "start_month": str(summary["start_month"]), "end_month": str(summary["end_month"]),
        "row_count": int(summary["row_count"]), "empty_cell_count": int(summary["empty_cell_count"]),
        "operation": operation, "unit": str(summary["unit"]),
    }
    units = {"row_count": "count", "empty_cell_count": "count", "operation": "operator", "unit": "unit"}
    for name in ("column", "other_column", "new_column"):
        if name in summary:
            values[name] = str(summary[name]); units[name] = "column_id"
    if "base_period" in summary:
        values["base_period"] = str(summary["base_period"])
    if operation == "conditional_flag":
        output_column = str(summary["new_column"])
        matching_periods = [
            str(row.get("period") or row.get("month_start"))[:7]
            for row in verified_data.table_rows
            if row.get(output_column) is True
            or (
                isinstance(row.get(output_column), str)
                and str(row.get(output_column)).casefold() == "true"
            )
        ]
        values["matching_period_count"] = len(matching_periods)
        units["matching_period_count"] = "count"
        if matching_periods:
            values["matching_periods"] = ", ".join(matching_periods)
            units["matching_periods"] = "YYYY-MM list"
    return values, units


def append_catalog_series_values(data: object, passed_ids: frozenset[str]) -> Extracted:
    required = {"continuation.parent_preserved", "append.catalog_values", "common.evidence_binding", "common.series_binding"}
    if not required <= passed_ids:
        return {}, {}
    summary = _data(data).summary
    return {
        "start_month": str(summary["start_month"]), "end_month": str(summary["end_month"]),
        "row_count": int(summary["row_count"]), "added_count": int(summary["added_count"]),
        "added_columns": ", ".join(str(item) for item in summary["added_columns"]),
    }, {"row_count": "count", "added_count": "count", "added_columns": "column_id"}


def append_external_series_values(data: object, passed_ids: frozenset[str]) -> Extracted:
    required = {"continuation.parent_window_preserved", "append.external_values", "common.evidence_binding", "common.series_binding"}
    if not required <= passed_ids:
        return {}, {}
    summary = _data(data).summary
    values: dict[str, int | float | str | bool] = {
        name: str(summary[name]) for name in (
            "start_month", "end_month", "parent_start_month", "parent_end_month",
            "column", "unit", "measure_type", "alignment_policy",
        )
    }
    values.update(row_count=int(summary["row_count"]), dropped_count=int(summary["dropped_count"]))
    return values, {
        "row_count": "count", "dropped_count": "count", "column": "column_id",
        "unit": "unit", "measure_type": "measure_type", "alignment_policy": "alignment_policy",
    }


def change_point_values(data: object, passed_ids: frozenset[str]) -> Extracted:
    required = {
        "change_point.recompute", "change_point.parent_columns_unchanged",
        "change_point.regime_column_wellformed",
    }
    if not required <= passed_ids:
        return {}, {}
    summary = _data(data).summary
    column_unit = str(summary.get("unit", ""))
    values: dict[str, int | float | str | bool] = {
        "column": str(summary["column"]),
        "start_month": str(summary["start_month"]),
        "end_month": str(summary["end_month"]),
        "n_observations": int(summary["n_observations"]),
        "n_breakpoints": int(summary["n_breakpoints"]),
        "n_stable_breakpoints": int(summary["n_stable_breakpoints"]),
    }
    units = {"column": "column_id", "n_observations": "count", "n_breakpoints": "count", "n_stable_breakpoints": "count"}
    for index, breakpoint in enumerate(summary["breakpoints"], start=1):
        values[f"breakpoint_{index}_month"] = str(breakpoint["month"])
    for index, segment in enumerate(summary["segments"], start=1):
        name = f"segment_{index}_mean_original"
        values[name] = float(segment["mean_original"]); units[name] = column_unit
    return values, units


def anomaly_values(data: object, passed_ids: frozenset[str]) -> Extracted:
    required = {"anomaly.recompute", "anomaly.parent_columns_unchanged", "anomaly.flag_column_wellformed"}
    if not required <= passed_ids:
        return {}, {}
    summary = _data(data).summary
    values: dict[str, int | float | str | bool] = {
        "column": str(summary["column"]),
        "n_observations": int(summary["n_observations"]),
        "n_anomalies": int(summary["n_anomalies"]),
    }
    units = {"column": "column_id", "n_observations": "count", "n_anomalies": "count"}
    for index, anomaly in enumerate(summary["anomalies"], start=1):
        values[f"anomaly_{index}_month"] = str(anomaly["month"])
        values[f"anomaly_{index}_score"] = float(anomaly["score"])
        units[f"anomaly_{index}_score"] = "robust_z"
    return values, units


def lagged_association_values(data: object, passed_ids: frozenset[str]) -> Extracted:
    required = {"causality.recompute", "causality.table_unchanged", "causality.vocabulary"}
    if not required <= passed_ids:
        return {}, {}
    summary = _data(data).summary
    values: dict[str, int | float | str | bool] = {
        "cause_column": str(summary["cause_column"]),
        "effect_column": str(summary["effect_column"]),
        "n": int(summary["n"]),
        "grade": str(summary["grade"]),
        "failed_guard": str(summary.get("failed_guard") or ""),
    }
    units = {"cause_column": "column_id", "effect_column": "column_id", "n": "count", "grade": "evidence_grade", "failed_guard": "guard"}
    if summary.get("failed_guard") is None and summary.get("best_lag") is not None:
        best = summary["lags"][int(summary["best_lag"])]
        values["best_lag"] = int(summary["best_lag"]); units["best_lag"] = "months"
        values["best_lag_ccf"] = float(best["ccf"]); units["best_lag_ccf"] = "correlation"
        if best.get("granger_p") is not None:
            values["best_lag_granger_p"] = float(best["granger_p"]); units["best_lag_granger_p"] = "p_value"
    return values, units
