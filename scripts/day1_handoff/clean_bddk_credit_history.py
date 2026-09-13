"""Normalize the BDDK advanced weekly credit report and create monthly stocks."""

from __future__ import annotations

import json
from io import StringIO
from pathlib import Path

import pandas as pd


PROJECT_DIR = Path(__file__).resolve().parents[1]
RAW_PATH = PROJECT_DIR / "data" / "raw" / "bddk" / "20260911T211828_HaftalikBulten_GelismisGosterim.xls"
CLEAN_DIR = PROJECT_DIR / "data" / "clean" / "bddk"
MART_DIR = PROJECT_DIR / "data" / "mart"
QUALITY_PATH = PROJECT_DIR / "data" / "quality" / "bddk_credit_history_quality.json"


def parse_tr_number(value: object) -> float:
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return float("nan")
    return float(text.replace(".", "").replace(",", "."))


def main() -> None:
    html = RAW_PATH.read_text(encoding="utf-8-sig")
    raw_table = pd.read_html(StringIO(html), header=None, keep_default_na=False)[0]

    weekly = raw_table.iloc[3:, :3].copy()
    weekly.columns = [
        "observation_date",
        "consumer_loans_total_try_million",
        "housing_loans_total_try_million",
    ]
    weekly["observation_date"] = pd.to_datetime(
        weekly["observation_date"].astype(str).str.strip(), format="%d.%m.%Y", errors="raise"
    )
    for column in weekly.columns[1:]:
        weekly[column] = weekly[column].map(parse_tr_number)

    weekly = weekly.sort_values("observation_date").reset_index(drop=True)
    duplicate_dates = weekly.loc[weekly["observation_date"].duplicated(), "observation_date"]
    missing_counts = weekly.isna().sum().to_dict()
    nonpositive_counts = {
        column: int((weekly[column] <= 0).sum()) for column in weekly.columns[1:]
    }
    housing_above_consumer = int(
        (weekly["housing_loans_total_try_million"] > weekly["consumer_loans_total_try_million"]).sum()
    )

    weekly["source"] = "BDDK Haftalık Bülten - Gelişmiş Gösterim"
    weekly["unit"] = "TRY_million"
    weekly["observation_date"] = weekly["observation_date"].dt.strftime("%Y-%m-%d")

    dated = weekly.copy()
    dated["observation_date"] = pd.to_datetime(dated["observation_date"])
    dated["month"] = dated["observation_date"].dt.to_period("M").astype(str)
    monthly = (
        dated.sort_values("observation_date")
        .groupby("month", as_index=False)
        .tail(1)
        .sort_values("month")
        .reset_index(drop=True)
    )
    monthly.insert(1, "month_start", pd.to_datetime(monthly["month"] + "-01").dt.strftime("%Y-%m-%d"))
    monthly["observation_date"] = monthly["observation_date"].dt.strftime("%Y-%m-%d")
    monthly["aggregation_rule"] = "last_observation_in_month"

    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    MART_DIR.mkdir(parents=True, exist_ok=True)
    QUALITY_PATH.parent.mkdir(parents=True, exist_ok=True)
    weekly_path = CLEAN_DIR / "bddk_credit_stocks_weekly.csv"
    monthly_path = MART_DIR / "bddk_credit_stocks_monthly.csv"
    weekly.to_csv(weekly_path, index=False, encoding="utf-8-sig", float_format="%.2f")
    monthly.to_csv(monthly_path, index=False, encoding="utf-8-sig", float_format="%.2f")

    checks = {
        "source_file": str(RAW_PATH.relative_to(PROJECT_DIR)),
        "source_definition": {
            "consumer_loans": "Tüketici Kredileri (4+5+6), kredi kartları hariç",
            "housing_loans": "a) Konut",
            "unit": "Milyon TL",
            "party": "Sektör",
            "currency_column": "Toplam (TL)",
        },
        "weekly_rows": int(len(weekly)),
        "monthly_rows": int(len(monthly)),
        "first_observation": weekly["observation_date"].min(),
        "last_observation": weekly["observation_date"].max(),
        "first_month": monthly["month"].min(),
        "last_month": monthly["month"].max(),
        "duplicate_dates": [value.strftime("%Y-%m-%d") for value in duplicate_dates],
        "missing_counts": {key: int(value) for key, value in missing_counts.items()},
        "nonpositive_counts": nonpositive_counts,
        "housing_above_consumer_count": housing_above_consumer,
        "status": "pass",
    }
    expected = {
        "first_observation": "2021-01-08",
        "last_observation": "2026-06-26",
        "first_month": "2021-01",
        "last_month": "2026-06",
        "monthly_rows": 66,
    }
    for key, value in expected.items():
        if checks[key] != value:
            checks["status"] = "fail"
    if checks["duplicate_dates"] or any(missing_counts.values()) or any(nonpositive_counts.values()) or housing_above_consumer:
        checks["status"] = "fail"

    QUALITY_PATH.write_text(json.dumps(checks, ensure_ascii=False, indent=2), encoding="utf-8")
    if checks["status"] != "pass":
        raise RuntimeError(f"BDDK kalite kontrolleri başarısız: {QUALITY_PATH}")

    print(f"Haftalık veri: {len(weekly)} satır -> {weekly_path}")
    print(f"Aylık veri: {len(monthly)} satır -> {monthly_path}")
    print(f"Kalite: PASS -> {QUALITY_PATH}")


if __name__ == "__main__":
    main()
