from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


PROJECT_DIR = Path(__file__).resolve().parents[1]
RAW_PATH = PROJECT_DIR / "data" / "raw" / "evds" / "20260911_evds_p0_web.csv"
OUTPUT_PATH = PROJECT_DIR / "data" / "mart" / "evds_p0_monthly.csv"
QUALITY_PATH = PROJECT_DIR / "data" / "quality" / "evds_p0_quality.json"

VALUE_COLUMNS = [
    "housing_loan_rate_percent",
    "cpi_2025_100",
    "housing_price_index",
    "housing_sales_total_count",
    "housing_sales_mortgaged_count",
]


def main() -> None:
    frame = pd.read_csv(RAW_PATH)
    frame["month_start"] = pd.to_datetime(frame["month_start"], errors="raise")
    for column in VALUE_COLUMNS:
        frame[column] = pd.to_numeric(frame[column], errors="raise")
    frame = frame.sort_values("month_start").reset_index(drop=True)

    expected_months = pd.date_range("2021-01-01", "2026-06-01", freq="MS")
    actual_months = pd.DatetimeIndex(frame["month_start"])
    missing_months = expected_months.difference(actual_months).strftime("%Y-%m").tolist()
    extra_months = actual_months.difference(expected_months).strftime("%Y-%m").tolist()
    missing_counts = frame.isna().sum().astype(int).to_dict()
    duplicate_months = frame.loc[frame["month_start"].duplicated(), "month_start"].dt.strftime("%Y-%m").tolist()
    nonpositive_counts = {column: int((frame[column] <= 0).sum()) for column in VALUE_COLUMNS}
    mortgaged_above_total = int(
        (frame["housing_sales_mortgaged_count"] > frame["housing_sales_total_count"]).sum()
    )

    passed = (
        len(frame) == 66
        and not missing_months
        and not extra_months
        and not duplicate_months
        and not any(missing_counts.values())
        and not any(nonpositive_counts.values())
        and mortgaged_above_total == 0
    )

    quality = {
        "source_file": str(RAW_PATH.relative_to(PROJECT_DIR)),
        "source_url": "https://evds3.tcmb.gov.tr/tumSeriler/450501/bie_kt100h",
        "series_codes": {
            "housing_loan_rate_percent": "TP.KTF12",
            "cpi_2025_100": "TP.TUKFIY2025.GENEL",
            "housing_price_index": "TP.KFE.TR",
            "housing_sales_total_count": "TP.AKONUTSAT1.KTRTOPLAM",
            "housing_sales_mortgaged_count": "TP.AKONUTSAT2.KTRTOPLAM",
        },
        "rows": len(frame),
        "first_month": frame["month_start"].min().strftime("%Y-%m"),
        "last_month": frame["month_start"].max().strftime("%Y-%m"),
        "missing_months": missing_months,
        "extra_months": extra_months,
        "duplicate_months": duplicate_months,
        "missing_counts": missing_counts,
        "nonpositive_counts": nonpositive_counts,
        "mortgaged_sales_above_total_count": mortgaged_above_total,
        "status": "pass" if passed else "fail",
    }
    if not passed:
        raise ValueError(json.dumps(quality, ensure_ascii=False, indent=2))

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    QUALITY_PATH.parent.mkdir(parents=True, exist_ok=True)
    export = frame.copy()
    export["month_start"] = export["month_start"].dt.strftime("%Y-%m-%d")
    export.to_csv(OUTPUT_PATH, index=False, encoding="utf-8-sig", float_format="%.2f")
    QUALITY_PATH.write_text(json.dumps(quality, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"EVDS aylık veri: {len(export)} satır -> {OUTPUT_PATH}")
    print(f"Kalite: {quality['status'].upper()} -> {QUALITY_PATH}")


if __name__ == "__main__":
    main()
