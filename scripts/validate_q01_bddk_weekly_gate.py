"""Validate Q01's live BDDK weekly housing-loan source against the handoff.

The raw HTML remains under the ignored ``data/raw`` tree.  This validator
parses the machine-readable report table, applies the declared half-up
two-decimal storage rule, recomputes each calendar month's last observation,
and writes a redacted acceptance record without embedding the raw response.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "metrics" / "housing_first_slice.json"
WEEKLY = ROOT / "data" / "handoff" / "day1" / "bddk_credit_stocks_weekly.csv"
MONTHLY = ROOT / "data" / "handoff" / "day1" / "bddk_credit_stocks_monthly.csv"
P0 = ROOT / "data" / "handoff" / "day1" / "p0_monthly_dataset.csv"
QUALITY = ROOT / "data" / "handoff" / "day1" / "quality" / "bddk_credit_history_quality.json"
DEFAULT_RECORD = ROOT / "config" / "acceptance" / "D01_Q01_BDDK_WEEKLY_ACCEPTANCE.json"

SERIES_ID = "bddk.housing_loans.total"
SOURCE_ITEM_ID = "5690"
SOURCE_URL = "https://www.bddk.org.tr/BultenHaftalik/tr/Gelismis/GelismisRaporGetir"
ROUNDING_QUANTUM = Decimal("0.01")
MAX_PRE_ROUNDING_DELTA = Decimal("0.005")
ANCHOR_MONTHS = ("2021-01", "2023-10", "2026-06")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _parse_number(value: str) -> Decimal:
    cleaned = re.sub(r"\s+", "", html.unescape(value)).replace(".", "").replace(",", ".")
    return Decimal(cleaned)


def _parse_raw(path: Path) -> list[tuple[str, Decimal]]:
    content = path.read_text(encoding="utf-8")
    if "Krediler / a) Konut" not in content or f"{SOURCE_ITEM_ID}<br" not in content:
        raise ValueError("raw response does not identify BDDK item 5690 / a) Konut")
    table_match = re.search(
        r'<table[^>]+id="TabloExcelGelismis2"[^>]*>(.*?)</table>',
        content,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if not table_match:
        raise ValueError("BDDK weekly machine-readable table was not found")

    observations: list[tuple[str, Decimal]] = []
    for row_html in re.findall(
        r"<tr[^>]*>(.*?)</tr>", table_match.group(1), flags=re.DOTALL | re.IGNORECASE
    ):
        cells = [
            re.sub(r"<[^>]+>", "", cell).strip()
            for cell in re.findall(
                r"<t[dh][^>]*>(.*?)</t[dh]>", row_html, flags=re.DOTALL | re.IGNORECASE
            )
        ]
        if len(cells) < 2 or not re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}", cells[0]):
            continue
        day, month, year = (int(part) for part in cells[0].split("."))
        observations.append(
            (f"{year:04d}-{month:02d}-{day:02d}", _parse_number(cells[1]))
        )
    if not observations:
        raise ValueError("BDDK weekly table contains no observations")
    observations.sort(key=lambda item: item[0])
    if len({date for date, _ in observations}) != len(observations):
        raise ValueError("BDDK weekly response contains duplicate dates")
    return observations


def validate(raw_path: Path) -> dict[str, object]:
    metrics = json.loads(CONFIG.read_text(encoding="utf-8"))
    period = metrics["requested_period"]
    quality = json.loads(QUALITY.read_text(encoding="utf-8"))
    source_rows = _parse_raw(raw_path)
    curated_weekly = _read_csv(WEEKLY)

    source_by_date = dict(source_rows)
    curated_by_date = {
        row["observation_date"]: Decimal(row["housing_loans_total_try_million"])
        for row in curated_weekly
    }
    if set(source_by_date) != set(curated_by_date):
        raise ValueError("live source dates differ from the packaged weekly dates")

    exact_after_rounding = 0
    pre_rounding_deltas: list[Decimal] = []
    half_up_adjustments = 0
    for date, source_value in source_rows:
        curated_value = curated_by_date[date]
        rounded = source_value.quantize(ROUNDING_QUANTUM, rounding=ROUND_HALF_UP)
        delta = abs(source_value - curated_value)
        pre_rounding_deltas.append(delta)
        exact_after_rounding += rounded == curated_value
        half_up_adjustments += delta == MAX_PRE_ROUNDING_DELTA
    if exact_after_rounding != len(source_rows):
        raise ValueError("packaged weekly values differ after declared half-up rounding")
    if max(pre_rounding_deltas) > MAX_PRE_ROUNDING_DELTA:
        raise ValueError("weekly storage difference exceeds the declared rounding bound")

    by_month: dict[str, list[tuple[str, Decimal]]] = defaultdict(list)
    for date, value in source_rows:
        by_month[date[:7]].append((date, value))
    source_monthly = {
        month: sorted(rows, key=lambda item: item[0])[-1]
        for month, rows in by_month.items()
    }
    curated_monthly = {
        row["month_start"][:7]: (
            row["observation_date"],
            Decimal(row["housing_loans_total_try_million"]),
        )
        for row in _read_csv(MONTHLY)
    }
    p0_monthly = {
        row["month_start"][:7]: (
            row["bddk_observation_date"],
            Decimal(row["housing_loans_total_try_million"]),
        )
        for row in _read_csv(P0)
    }
    expected_months = int(period["expected_months"])
    expected_keys = set(curated_monthly)
    if len(source_monthly) != expected_months or set(source_monthly) != expected_keys:
        raise ValueError("monthly reduction does not cover the configured window")
    if set(p0_monthly) != expected_keys:
        raise ValueError("P0 and BDDK monthly month keys differ")

    for month, (date, source_value) in source_monthly.items():
        expected = (
            date,
            source_value.quantize(ROUNDING_QUANTUM, rounding=ROUND_HALF_UP),
        )
        if curated_monthly[month] != expected or p0_monthly[month] != expected:
            raise ValueError(f"last-observation monthly reconciliation failed at {month}")

    anchors = []
    for month in ANCHOR_MONTHS:
        date, source_value = source_monthly[month]
        anchors.append(
            {
                "month": month,
                "source_observation_date": date,
                "raw_value_try_million": str(source_value),
                "published_value_try_million": str(curated_monthly[month][1]),
                "match_after_rounding": True,
            }
        )

    retrieved_at = datetime.fromtimestamp(raw_path.stat().st_mtime, tz=UTC).isoformat()
    return {
        "schema_version": "1.0",
        "gate_id": "D01-Q01",
        "status": "pass",
        "series_id": SERIES_ID,
        "source": "BDDK Haftalık Bülten / Gelişmiş Gösterim",
        "source_url": SOURCE_URL,
        "retrieved_at_utc": retrieved_at,
        "request": {
            "start_date": quality["first_observation"],
            "end_date": quality["last_observation"],
            "item_id": SOURCE_ITEM_ID,
            "item_label": "Krediler / a) Konut",
            "party": "10001",
            "party_label": "Sektör",
            "currency": "TL",
            "value_column": "Toplam",
        },
        "raw_sha256": _sha256(raw_path),
        "raw_size_bytes": raw_path.stat().st_size,
        "weekly_reconciliation": {
            "source_rows": len(source_rows),
            "packaged_rows": len(curated_weekly),
            "first_observation": source_rows[0][0],
            "last_observation": source_rows[-1][0],
            "rounding_rule": "decimal_quantize_0.01_round_half_up",
            "maximum_pre_rounding_delta_try_million": str(max(pre_rounding_deltas)),
            "half_quantum_adjustment_count": half_up_adjustments,
            "exact_matches_after_rounding": exact_after_rounding,
            "status": "pass",
        },
        "monthly_reconciliation": {
            "rule": "last_observation_in_calendar_month",
            "configured_start_month": period["start_month"],
            "configured_end_month": period["end_month"],
            "expected_months": expected_months,
            "source_months": len(source_monthly),
            "matches_bddk_monthly": expected_months,
            "matches_p0_monthly": expected_months,
            "status": "pass",
        },
        "curated_hashes": {
            "weekly_sha256": _sha256(WEEKLY),
            "monthly_sha256": _sha256(MONTHLY),
            "p0_sha256": _sha256(P0),
        },
        "anchor_comparisons": anchors,
        "credential_recorded": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", required=True, type=Path)
    parser.add_argument("--record", type=Path, default=DEFAULT_RECORD)
    args = parser.parse_args()
    record = validate(args.raw.resolve())
    args.record.parent.mkdir(parents=True, exist_ok=True)
    args.record.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(
        "PASS: D01-Q01, "
        f"{record['weekly_reconciliation']['source_rows']} hafta, "
        f"{record['monthly_reconciliation']['source_months']} ay, "
        f"raw_sha256={record['raw_sha256']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
