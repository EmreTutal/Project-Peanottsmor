"""Narrow data gate for the versioned housing handoff used by Q01 and Q02."""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path


DATASET_COLUMNS = (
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

SERIES_REQUIREMENTS: dict[str, dict[str, str]] = {
    "bddk.housing_loans.total": {
        "status": "ready",
        "stock_or_flow": "stock",
        "unit": "TRY_million",
        "target_frequency": "monthly",
        "aggregation_rule": "last_observation",
    },
    "evds.housing_loan_rate": {
        "status": "ready",
        "stock_or_flow": "rate",
        "unit": "percent",
        "target_frequency": "monthly",
        "aggregation_rule": "mean",
    },
    "evds.cpi": {
        "status": "ready",
        "stock_or_flow": "index",
        "unit": "index",
        "target_frequency": "monthly",
        "aggregation_rule": "as_is",
    },
    "evds.housing_price_index": {
        "status": "ready",
        "stock_or_flow": "index",
        "unit": "index",
        "target_frequency": "monthly",
        "aggregation_rule": "as_is",
    },
    "evds.housing_sales.total": {
        "status": "ready",
        "stock_or_flow": "flow",
        "unit": "count",
        "target_frequency": "monthly",
        "aggregation_rule": "as_is",
    },
    "evds.housing_sales.mortgaged": {
        "status": "ready",
        "stock_or_flow": "flow",
        "unit": "count",
        "target_frequency": "monthly",
        "aggregation_rule": "as_is",
    },
}


class DatasetValidationError(RuntimeError):
    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


@dataclass(frozen=True)
class ValidatedHousingDataset:
    rows: tuple[dict[str, str], ...]
    dataset_sha256: str
    first_month: str
    last_month: str


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_month(value: str) -> date:
    try:
        parsed = date.fromisoformat(f"{value}-01" if len(value) == 7 else value)
    except ValueError as exc:
        raise DatasetValidationError("arguments_invalid", f"Invalid month: {value!r}") from exc
    if parsed.day != 1:
        raise DatasetValidationError("arguments_invalid", f"Month must start on day one: {value!r}")
    return parsed


def _month_sequence(first: date, last: date) -> list[str]:
    values: list[str] = []
    year, month = first.year, first.month
    while (year, month) <= (last.year, last.month):
        values.append(date(year, month, 1).isoformat())
        month += 1
        if month == 13:
            year += 1
            month = 1
    return values


def _verify_package_checksums(repo_root: Path, handoff: Path) -> None:
    checksums = handoff / "CHECKSUMS.sha256"
    if not checksums.is_file():
        raise DatasetValidationError("data_precondition_failed", "CHECKSUMS.sha256 is missing")
    for line in checksums.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        expected, relative = line.split(None, 1)
        target = repo_root / relative.strip()
        if not target.is_file() or file_sha256(target) != expected:
            raise DatasetValidationError(
                "data_precondition_failed", f"Checksum failed for {relative.strip()}"
            )


def _verify_quality(handoff: Path) -> None:
    quality_path = handoff / "quality" / "p0_monthly_dataset_quality.json"
    quality = json.loads(quality_path.read_text(encoding="utf-8"))
    if quality.get("status") != "pass":
        raise DatasetValidationError(
            "data_precondition_failed", "Housing dataset quality status is not pass"
        )


def _verify_series(handoff: Path, required_series: tuple[str, ...]) -> None:
    with (handoff / "series_registry.csv").open(
        "r", encoding="utf-8-sig", newline=""
    ) as handle:
        registry = {row["series_id"]: row for row in csv.DictReader(handle)}
    for series_id in required_series:
        expected = SERIES_REQUIREMENTS[series_id]
        actual = registry.get(series_id)
        if actual is None:
            raise DatasetValidationError(
                "data_precondition_failed", f"Required series is missing: {series_id}"
            )
        mismatches = [
            field for field, value in expected.items() if actual.get(field) != value
        ]
        if mismatches:
            raise DatasetValidationError(
                "data_precondition_failed",
                f"Series contract failed for {series_id}: {', '.join(mismatches)}",
            )


def load_housing_dataset(
    repo_root: Path,
    *,
    required_series: tuple[str, ...],
) -> ValidatedHousingDataset:
    """Validate the reviewed handoff and load it with BOM-safe UTF-8."""

    root = repo_root.resolve()
    handoff = root / "data" / "handoff" / "day1"
    dataset_path = handoff / "p0_monthly_dataset.csv"
    _verify_package_checksums(root, handoff)
    _verify_quality(handoff)
    _verify_series(handoff, required_series)

    with dataset_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != DATASET_COLUMNS:
            raise DatasetValidationError(
                "data_precondition_failed",
                f"Unexpected dataset columns: {reader.fieldnames}",
            )
        rows = list(reader)

    if not rows:
        raise DatasetValidationError("data_precondition_failed", "Housing dataset is empty")
    months = [row["month_start"] for row in rows]
    if len(months) != len(set(months)):
        raise DatasetValidationError("data_precondition_failed", "Duplicate months found")
    if months != sorted(months):
        raise DatasetValidationError("data_precondition_failed", "Months are not sorted")
    expected_months = _month_sequence(date.fromisoformat(months[0]), date.fromisoformat(months[-1]))
    if months != expected_months:
        raise DatasetValidationError("data_precondition_failed", "Monthly coverage has gaps")
    for row_number, row in enumerate(rows, start=2):
        if any(value is None or value.strip() == "" for value in row.values()):
            raise DatasetValidationError(
                "data_precondition_failed", f"Missing value at CSV row {row_number}"
            )
        for column in DATASET_COLUMNS[2:]:
            try:
                float(row[column])
            except ValueError as exc:
                raise DatasetValidationError(
                    "data_precondition_failed",
                    f"Non-numeric {column} at CSV row {row_number}",
                ) from exc

    return ValidatedHousingDataset(
        rows=tuple(rows),
        dataset_sha256=file_sha256(dataset_path),
        first_month=months[0][:7],
        last_month=months[-1][:7],
    )


def select_period(
    dataset: ValidatedHousingDataset, start_month: str, end_month: str
) -> tuple[dict[str, str], ...]:
    start = parse_month(start_month)
    end = parse_month(end_month)
    if start > end:
        raise DatasetValidationError(
            "arguments_invalid", "start_month must not be after end_month"
        )
    if start_month < dataset.first_month or end_month > dataset.last_month:
        raise DatasetValidationError(
            "data_out_of_range",
            f"Requested period {start_month}..{end_month} is outside "
            f"{dataset.first_month}..{dataset.last_month}",
        )
    selected = tuple(
        row for row in dataset.rows if start_month <= row["month_start"][:7] <= end_month
    )
    expected = _month_sequence(parse_month(start_month), parse_month(end_month))
    if [row["month_start"] for row in selected] != expected:
        raise DatasetValidationError("data_precondition_failed", "Requested period is incomplete")
    return selected

