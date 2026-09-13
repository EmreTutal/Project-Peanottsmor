from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd


PROJECT_DIR = Path(__file__).resolve().parents[1]
BDDK_PATH = PROJECT_DIR / "data" / "mart" / "bddk_credit_stocks_monthly.csv"
EVDS_PATH = PROJECT_DIR / "data" / "mart" / "evds_p0_monthly.csv"
OUTPUT_PATH = PROJECT_DIR / "data" / "mart" / "p0_monthly_dataset.csv"
QUALITY_PATH = PROJECT_DIR / "data" / "quality" / "p0_monthly_dataset_quality.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    bddk = pd.read_csv(BDDK_PATH)
    evds = pd.read_csv(EVDS_PATH)
    bddk["month_start"] = pd.to_datetime(bddk["month_start"], errors="raise")
    evds["month_start"] = pd.to_datetime(evds["month_start"], errors="raise")

    bddk = bddk[
        [
            "month_start",
            "observation_date",
            "consumer_loans_total_try_million",
            "housing_loans_total_try_million",
        ]
    ].rename(columns={"observation_date": "bddk_observation_date"})

    merged = evds.merge(bddk, on="month_start", how="outer", validate="one_to_one", indicator=True)
    unmatched = merged.loc[merged["_merge"] != "both", ["month_start", "_merge"]].copy()
    merged = merged.drop(columns="_merge").sort_values("month_start").reset_index(drop=True)
    merged = merged[
        [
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
    ]

    expected_months = pd.date_range("2021-01-01", "2026-06-01", freq="MS")
    actual_months = pd.DatetimeIndex(merged["month_start"])
    missing_counts = merged.isna().sum().astype(int).to_dict()
    passed = (
        len(merged) == 66
        and actual_months.equals(expected_months)
        and unmatched.empty
        and not any(missing_counts.values())
        and not merged["month_start"].duplicated().any()
    )

    quality = {
        "inputs": {
            "bddk": {"path": str(BDDK_PATH.relative_to(PROJECT_DIR)), "sha256": sha256(BDDK_PATH)},
            "evds": {"path": str(EVDS_PATH.relative_to(PROJECT_DIR)), "sha256": sha256(EVDS_PATH)},
        },
        "rows": len(merged),
        "columns": list(merged.columns),
        "first_month": merged["month_start"].min().strftime("%Y-%m"),
        "last_month": merged["month_start"].max().strftime("%Y-%m"),
        "unmatched_months": [
            {"month": row.month_start.strftime("%Y-%m"), "source": row._merge}
            for row in unmatched.itertuples(index=False)
        ],
        "missing_counts": missing_counts,
        "duplicate_months": int(merged["month_start"].duplicated().sum()),
        "status": "pass" if passed else "fail",
    }
    if not passed:
        raise ValueError(json.dumps(quality, ensure_ascii=False, indent=2))

    export = merged.copy()
    export["month_start"] = export["month_start"].dt.strftime("%Y-%m-%d")
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    QUALITY_PATH.parent.mkdir(parents=True, exist_ok=True)
    export.to_csv(OUTPUT_PATH, index=False, encoding="utf-8-sig", float_format="%.2f")
    QUALITY_PATH.write_text(json.dumps(quality, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Birleşik P0 veri: {len(export)} satır -> {OUTPUT_PATH}")
    print(f"Kalite: {quality['status'].upper()} -> {QUALITY_PATH}")


if __name__ == "__main__":
    main()
