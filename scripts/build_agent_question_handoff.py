"""Build the narrow, versioned data package for the locked v1 agent questions."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import shutil
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE_DATASET = ROOT / "data" / "handoff" / "day1" / "p0_monthly_dataset.csv"
QUESTION_SUITE = ROOT / "tests" / "fixtures" / "agent_questions_v1.json"
PACKAGE_DIR = ROOT / "data" / "handoff" / "agent_questions_v1"
PACKAGE_README = PACKAGE_DIR / "README.md"
EXPECTED_SOURCE_SHA256 = (
    "27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5"
)
START_MONTH = "2021-01-01"
END_MONTH = "2025-12-01"
REAL_REFERENCE_MONTH = "2025-12"

OUTPUT_COLUMNS = [
    "month_start",
    "bddk_observation_date",
    "housing_loans_total_try_million",
    "housing_loan_rate_percent",
    "housing_credit_delta_try_million",
    "housing_credit_change_percent",
    "housing_rate_delta_percentage_point",
    "rate_decreased",
    "rate_down_credit_not_increased",
    "cpi_2025_100",
    "housing_loans_real_2025_12_try_million",
    "housing_price_index",
    "housing_sales_total_count",
    "housing_sales_mortgaged_count",
    "mortgaged_sales_share_percent",
    "mortgaged_sales_share_change_percentage_point",
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sha256_lf_text(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _quantized(value: Decimal, places: str) -> str:
    return format(value.quantize(Decimal(places)), "f")


def _month_sequence(start_year: int, start_month: int, count: int) -> list[str]:
    result: list[str] = []
    year, month = start_year, start_month
    for _ in range(count):
        result.append(date(year, month, 1).isoformat())
        month += 1
        if month == 13:
            month = 1
            year += 1
    return result


def _load_source_rows() -> list[dict[str, str]]:
    source_bytes = SOURCE_DATASET.read_bytes()
    observed_hash = hashlib.sha256(source_bytes).hexdigest()
    if observed_hash != EXPECTED_SOURCE_SHA256:
        normalized_bytes = source_bytes.replace(b"\r\n", b"\n")
        normalized_hash = hashlib.sha256(normalized_bytes).hexdigest()
        if normalized_hash != EXPECTED_SOURCE_SHA256:
            raise ValueError(
                "Canonical Day 1 dataset content changed: "
                f"expected {EXPECTED_SOURCE_SHA256}, observed {observed_hash}, "
                f"LF-normalized {normalized_hash}"
            )
        source_bytes = normalized_bytes
        print(
            "WARNING: old checkout contains CRLF-converted Day 1 bytes; "
            "canonical LF content was verified against the pinned hash.",
            file=sys.stderr,
        )
    with io.StringIO(source_bytes.decode("utf-8-sig"), newline="") as handle:
        rows = list(csv.DictReader(handle))
    selected = [
        row for row in rows if START_MONTH <= row["month_start"] <= END_MONTH
    ]
    expected_months = _month_sequence(2021, 1, 60)
    actual_months = [row["month_start"] for row in selected]
    if actual_months != expected_months:
        raise ValueError("Source does not contain the complete ordered 60-month window")
    return selected


def _build_rows(source_rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], dict]:
    cpi_by_month = {
        row["month_start"][:7]: Decimal(row["cpi_2025_100"]) for row in source_rows
    }
    reference_cpi = cpi_by_month[REAL_REFERENCE_MONTH]
    output: list[dict[str, str]] = []
    previous_credit: Decimal | None = None
    previous_rate: Decimal | None = None
    previous_share: Decimal | None = None
    rate_down_count = 0
    exceptions: list[str] = []

    for source in source_rows:
        month = source["month_start"][:7]
        credit = Decimal(source["housing_loans_total_try_million"])
        rate = Decimal(source["housing_loan_rate_percent"])
        cpi = Decimal(source["cpi_2025_100"])
        total_sales = Decimal(source["housing_sales_total_count"])
        mortgaged_sales = Decimal(source["housing_sales_mortgaged_count"])
        if total_sales <= 0:
            raise ValueError(f"Non-positive housing-sales denominator at {month}")
        if mortgaged_sales > total_sales:
            raise ValueError(f"Mortgaged sales exceed total sales at {month}")

        share = mortgaged_sales / total_sales * Decimal("100")
        real_credit = credit * reference_cpi / cpi
        if previous_credit is None or previous_rate is None or previous_share is None:
            credit_delta = ""
            credit_change = ""
            rate_delta = ""
            rate_decreased = False
            exception = False
            share_change = ""
        else:
            raw_credit_delta = credit - previous_credit
            raw_rate_delta = rate - previous_rate
            credit_delta = _quantized(raw_credit_delta, "0.01")
            credit_change = _quantized(
                raw_credit_delta / previous_credit * Decimal("100"), "0.0001"
            )
            rate_delta = _quantized(raw_rate_delta, "0.01")
            rate_decreased = raw_rate_delta < 0
            exception = rate_decreased and raw_credit_delta <= 0
            share_change = _quantized(share - previous_share, "0.0001")
            if rate_decreased:
                rate_down_count += 1
            if exception:
                exceptions.append(month)

        output.append(
            {
                "month_start": source["month_start"],
                "bddk_observation_date": source["bddk_observation_date"],
                "housing_loans_total_try_million": _quantized(credit, "0.01"),
                "housing_loan_rate_percent": _quantized(rate, "0.01"),
                "housing_credit_delta_try_million": credit_delta,
                "housing_credit_change_percent": credit_change,
                "housing_rate_delta_percentage_point": rate_delta,
                "rate_decreased": str(rate_decreased).lower(),
                "rate_down_credit_not_increased": str(exception).lower(),
                "cpi_2025_100": _quantized(cpi, "0.01"),
                "housing_loans_real_2025_12_try_million": _quantized(
                    real_credit, "0.01"
                ),
                "housing_price_index": _quantized(
                    Decimal(source["housing_price_index"]), "0.01"
                ),
                "housing_sales_total_count": _quantized(total_sales, "0.00"),
                "housing_sales_mortgaged_count": _quantized(
                    mortgaged_sales, "0.00"
                ),
                "mortgaged_sales_share_percent": _quantized(share, "0.0001"),
                "mortgaged_sales_share_change_percentage_point": share_change,
            }
        )
        previous_credit, previous_rate, previous_share = credit, rate, share

    summary = {
        "rate_decreased_month_count": rate_down_count,
        "rate_down_credit_not_increased_month_count": len(exceptions),
        "rate_down_credit_not_increased_months": exceptions,
        "deflation_reference_month": REAL_REFERENCE_MONTH,
        "deflation_reference_cpi": _quantized(reference_cpi, "0.01"),
    }
    return output, summary


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def build_package(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    if output_dir.resolve() != PACKAGE_DIR.resolve():
        shutil.copyfile(PACKAGE_README, output_dir / "README.md")
    elif not (output_dir / "README.md").is_file():
        raise FileNotFoundError("Package README must exist before building checksums")

    source_rows = _load_source_rows()
    rows, summary = _build_rows(source_rows)
    csv_path = output_dir / "locked_housing_demo_2021_2025.csv"
    manifest_path = output_dir / "question_data_manifest.json"
    checksum_path = output_dir / "CHECKSUMS.sha256"
    _write_csv(csv_path, rows)

    suite = json.loads(QUESTION_SUITE.read_text(encoding="utf-8"))
    locked_ids = suite["scope_lock"]["locked_ids"]
    if locked_ids != ["Q01", "Q02", "Q20", "Q21"]:
        raise ValueError(f"Unexpected locked question set: {locked_ids}")

    manifest = {
        "schema_version": "1.0",
        "package_id": "agent_questions_v1_locked_data",
        "created_on": "2026-09-14",
        "source": {
            "path": "data/handoff/day1/p0_monthly_dataset.csv",
            "sha256": EXPECTED_SOURCE_SHA256,
        },
        "question_suite": {
            "path": "tests/fixtures/agent_questions_v1.json",
            "sha256": sha256_lf_text(QUESTION_SUITE),
            "locked_ids": locked_ids,
            "gated_ids": suite["scope_lock"]["gated_ids"],
        },
        "dataset": {
            "path": "data/handoff/agent_questions_v1/locked_housing_demo_2021_2025.csv",
            "sha256": sha256(csv_path),
            "rows": len(rows),
            "columns": OUTPUT_COLUMNS,
            "period": {"start": START_MONTH, "end": END_MONTH},
        },
        "question_coverage": {
            "Q01": {
                "status": "data_ready",
                "source_series": [
                    "bddk.housing_loans.total",
                    "evds.housing_loan_rate",
                ],
                "derived_fields": [
                    "housing_credit_delta_try_million",
                    "housing_credit_change_percent",
                    "housing_rate_delta_percentage_point",
                    "rate_decreased",
                    "rate_down_credit_not_increased",
                ],
            },
            "Q02": {
                "status": "data_ready",
                "source_series": ["evds.cpi"],
                "derived_fields": ["housing_loans_real_2025_12_try_million"],
            },
            "Q20": {
                "status": "no_dataset_required",
                "reason": "The locked behavior is to clarify the BIST 100 versus XTUMY conflict, then report the unavailable series.",
            },
            "Q21": {
                "status": "data_ready",
                "source_series": [
                    "evds.housing_sales.total",
                    "evds.housing_sales.mortgaged",
                ],
                "derived_fields": [
                    "mortgaged_sales_share_percent",
                    "mortgaged_sales_share_change_percentage_point",
                ],
            },
            "Q03": {
                "status": "gated",
                "available_input": "housing_price_index",
                "note": "The input is preserved because it already exists; no Q03 inference or gold answer is asserted by this package.",
            },
        },
        "transformations": {
            "monthly_rate": "mean of weekly EVDS housing-loan flow rates, inherited from Day 1",
            "monthly_credit_stock": "last BDDK weekly observation in each calendar month, inherited from Day 1",
            "rate_decreased": "housing_rate_delta_percentage_point < 0",
            "rate_down_credit_not_increased": "rate_decreased and housing_credit_delta_try_million <= 0",
            "real_credit": "nominal_t * CPI_2025_12 / CPI_t",
            "mortgaged_sales_share_percent": "100 * mortgaged_sales_count / total_sales_count",
        },
        "quality": {
            "status": "pass",
            "complete_ordered_months": True,
            "duplicate_months": 0,
            "missing_source_values": 0,
            "expected_first_row_delta_blanks": True,
            **summary,
        },
    }
    # newline is not decoration here: without it `write_text` applies the
    # platform line ending, so this manifest lands as CRLF on Windows and LF
    # elsewhere. The package is checksummed byte for byte, so that difference
    # alone makes identical input produce a different CHECKSUMS file.
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    checksum_entries = [
        output_dir / "README.md",
        csv_path,
        manifest_path,
    ]
    checksum_path.write_text(
        "".join(
            f"{sha256(path)}  data/handoff/agent_questions_v1/{path.name}\n"
            for path in checksum_entries
        ),
        encoding="utf-8",
        newline="\n",
    )
    print(
        "PASS: "
        f"{len(rows)} rows, {START_MONTH[:7]} through {END_MONTH[:7]}, "
        f"Q01/Q02/Q21 data ready -> {csv_path}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=PACKAGE_DIR)
    args = parser.parse_args()
    build_package(args.output_dir.resolve())


if __name__ == "__main__":
    main()
