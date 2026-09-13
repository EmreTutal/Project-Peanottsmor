"""Validate the small, versioned Day 1 team handoff without extra dependencies."""

from __future__ import annotations

import csv
import hashlib
import json
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HANDOFF = ROOT / "data" / "handoff" / "day1"
DATASET = HANDOFF / "p0_monthly_dataset.csv"
MANIFEST = HANDOFF / "input_manifest.json"
CHECKSUMS = HANDOFF / "CHECKSUMS.sha256"
QUALITY_DIR = HANDOFF / "quality"

EXPECTED_COLUMNS = [
    "month_start",
    "bddk_observation_date",
    "consumer_loans_total_try_million",
    "housing_loans_total_try_million",
    "housing_loan_rate_percent",
    "cpi_2025_100",
    "housing_price_index",
    "housing_sales_total_count",
    "housing_sales_mortgaged_count",
]
NUMERIC_COLUMNS = EXPECTED_COLUMNS[2:]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_checksums() -> list[tuple[str, str]]:
    entries = []
    for line in CHECKSUMS.read_text(encoding="utf-8").splitlines():
        if line.strip():
            digest, relative_path = line.split(None, 1)
            entries.append((digest, relative_path.strip()))
    return entries


def month_sequence(start_year: int, start_month: int, count: int) -> list[str]:
    result = []
    year, month = start_year, start_month
    for _ in range(count):
        result.append(date(year, month, 1).isoformat())
        month += 1
        if month == 13:
            month = 1
            year += 1
    return result


def main() -> None:
    errors: list[str] = []
    with DATASET.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        if reader.fieldnames != EXPECTED_COLUMNS:
            errors.append(f"unexpected columns: {reader.fieldnames}")

    expected_months = month_sequence(2021, 1, 66)
    actual_months = [row.get("month_start", "") for row in rows]
    if len(rows) != 66:
        errors.append(f"expected 66 rows, got {len(rows)}")
    if actual_months != expected_months:
        errors.append("month_start is not the complete ordered 2021-01 to 2026-06 sequence")
    if len(set(actual_months)) != len(actual_months):
        errors.append("duplicate month_start values found")

    for row_number, row in enumerate(rows, start=2):
        if any(value is None or value.strip() == "" for value in row.values()):
            errors.append(f"missing value at CSV row {row_number}")
            continue
        try:
            values = {column: float(row[column]) for column in NUMERIC_COLUMNS}
        except ValueError:
            errors.append(f"non-numeric value at CSV row {row_number}")
            continue
        if any(value <= 0 for value in values.values()):
            errors.append(f"non-positive value at CSV row {row_number}")
        if values["housing_sales_mortgaged_count"] > values["housing_sales_total_count"]:
            errors.append(f"mortgaged sales exceed total sales at CSV row {row_number}")
        if values["housing_loans_total_try_million"] > values["consumer_loans_total_try_million"]:
            errors.append(f"housing loans exceed consumer loans at CSV row {row_number}")

    # CHECKSUMS.sha256 covers the versioned package itself. input_manifest.json records the
    # upstream data/mart artifact of the original run, so its hash is not checked against
    # these copies.
    for recorded_hash, relative_path in read_checksums():
        target = ROOT / relative_path
        if not target.is_file():
            errors.append(f"missing package file: {relative_path}")
            continue
        if sha256(target) != recorded_hash:
            errors.append(f"hash mismatch: {relative_path}")

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if manifest["integrity_checks"]["status"] != "pass":
        errors.append("manifest integrity_checks status is not pass")
    observed_hash = sha256(DATASET)

    for quality_path in sorted(QUALITY_DIR.glob("*.json")):
        quality = json.loads(quality_path.read_text(encoding="utf-8"))
        if quality.get("status") != "pass":
            errors.append(f"quality report is not pass: {quality_path.name}")

    if errors:
        raise SystemExit("FAIL\n- " + "\n- ".join(errors))
    print(f"PASS: {len(rows)} rows, 2021-01 through 2026-06, sha256={observed_hash}")


if __name__ == "__main__":
    main()
