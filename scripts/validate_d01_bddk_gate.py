"""Validate D01 against one real BDDK monthly response and write its evidence.

The raw response stays under the ignored ``data/raw`` tree.  The generated
acceptance record contains only the request metadata, hashes and aggregate
checks needed by another reviewer; it contains no credential or full response.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "data" / "handoff" / "agent_questions_full_v1"
DEFAULT_RECORD = ROOT / "config" / "acceptance" / "D01_BDDK_ACCEPTANCE.json"
METRICS_CONFIG = ROOT / "config" / "metrics" / "housing_first_slice.json"
ANCHOR_MONTHS = ("2021-01", "2023-10", "2026-06")
ROUNDING_TOLERANCE = Decimal("1")
SERIES_ID = "bddk.housing_loans.month_end"
UNCOVERED_Q01_SERIES_ID = "bddk.housing_loans.total"


def _month_keys(start: str, end: str) -> tuple[str, ...]:
    year, month = (int(part) for part in start.split("-"))
    end_year, end_month = (int(part) for part in end.split("-"))
    result: list[str] = []
    while (year, month) <= (end_year, end_month):
        result.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return tuple(result)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(manifest_path: Path) -> dict[str, object]:
    metrics = json.loads(METRICS_CONFIG.read_text(encoding="utf-8"))
    requested_period = metrics["requested_period"]
    expected_start = str(requested_period["start_month"])
    expected_end = str(requested_period["end_month"])
    expected_months = int(requested_period["expected_months"])

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status") != "complete":
        raise ValueError("ingestion manifest status is not complete")
    request = manifest.get("request", {})
    response = manifest.get("response", {})
    files = manifest.get("files", [])
    if request.get("url") != "https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisRaporGetir":
        raise ValueError("unexpected BDDK source URL")
    if request.get("credentials_included") is not False:
        raise ValueError("manifest must state that it carries no credential")
    if response.get("http_status") != 200:
        raise ValueError("BDDK response was not HTTP 200")
    if len(files) != 1 or files[0].get("role") != "raw_response":
        raise ValueError("manifest must point to exactly one raw response")

    raw_path = ROOT / str(files[0]["path"])
    raw_sha256 = _sha256(raw_path)
    if raw_sha256 != response.get("sha256") or raw_sha256 != files[0].get("sha256"):
        raise ValueError("raw response hash does not match its manifest")
    payload = json.loads(raw_path.read_text(encoding="utf-8"))
    if payload.get("success") is not True:
        raise ValueError("BDDK payload success is not true")
    table = payload.get("Json", {})
    names = table.get("colNames")
    expected_names = ["Banka", "Yıl", "Ay", "TP", "YP", "Toplam", "Sira"]
    if names != expected_names:
        raise ValueError(f"unexpected BDDK columns: {names!r}")
    rows = table.get("data", {}).get("rows")
    if not isinstance(rows, list):
        raise ValueError("BDDK payload has no row list")

    observed: dict[str, dict[str, Decimal]] = {}
    maximum_delta = Decimal("0")
    signed_deltas: Counter[Decimal] = Counter()
    for wrapped in rows:
        cells = wrapped.get("cell") if isinstance(wrapped, dict) else None
        if not isinstance(cells, list) or len(cells) != len(expected_names):
            raise ValueError("BDDK row does not match the recorded column layout")
        month = f"{int(cells[1]):04d}-{int(cells[2]):02d}"
        if month in observed:
            raise ValueError(f"duplicate BDDK month: {month}")
        tp, yp, total = (Decimal(str(cells[index])) for index in (3, 4, 5))
        signed_delta = tp + yp - total
        absolute_delta = abs(signed_delta)
        signed_deltas[signed_delta] += 1
        maximum_delta = max(maximum_delta, absolute_delta)
        if absolute_delta > ROUNDING_TOLERANCE:
            raise ValueError(
                f"TP + YP != Toplam for {month}: delta={signed_delta}"
            )
        observed[month] = {"tp": tp, "yp": yp, "total": total}

    expected = _month_keys(expected_start, expected_end)
    if len(expected) != expected_months:
        raise ValueError("configured period does not match expected_months")
    if tuple(sorted(observed)) != expected:
        raise ValueError(
            f"BDDK response does not cover all {expected_months} expected months"
        )
    if int(response.get("validated_row_count", -1)) != len(expected):
        raise ValueError("manifest row count does not match the response")

    with (PACKAGE / "bddk_monthly.csv").open(
        "r", encoding="utf-8-sig", newline=""
    ) as handle:
        curated = {
            row["month_start"][:7]: Decimal(row["housing_loans_try_million"])
            for row in csv.DictReader(handle)
        }
    anchors: list[dict[str, object]] = []
    for month in ANCHOR_MONTHS:
        source = observed[month]
        curated_total = curated.get(month)
        if curated_total != source["total"]:
            raise ValueError(
                f"curated housing total differs from raw BDDK at {month}: "
                f"{curated_total} != {source['total']}"
            )
        anchors.append(
            {
                "month": month,
                "tp": str(source["tp"]),
                "yp": str(source["yp"]),
                "total": str(source["total"]),
                "curated_total": str(curated_total),
                "match": True,
            }
        )

    nonzero_signs = {delta.compare(Decimal("0")) for delta in signed_deltas if delta}
    zero_is_mode = signed_deltas[Decimal("0")] == max(signed_deltas.values())
    both_nonzero_signs_present = nonzero_signs == {Decimal("-1"), Decimal("1")}
    sign_balance_pass = zero_is_mode and (
        not nonzero_signs or both_nonzero_signs_present
    )
    if not sign_balance_pass:
        raise ValueError(
            "TP + YP - Toplam signed differences indicate a systematic bias"
        )

    return {
        "schema_version": "1.0",
        "gate_id": "D01",
        "status": "pass",
        "series_id": SERIES_ID,
        "scope": {
            "verified_series_ids": [SERIES_ID],
            "not_verified_series_ids": [UNCOVERED_Q01_SERIES_ID],
            "note": (
                "This acceptance proves the BDDK monthly-bulletin month-end series; "
                "it does not prove Q01's weekly-bulletin last-observation series."
            ),
        },
        "source": "BDDK Aylık Bülten / Gelişmiş Gösterim",
        "source_url": request["url"],
        "retrieved_at_utc": manifest["completed_at_utc"],
        "request": {
            "start_month": expected_start,
            "end_month": expected_end,
            "item_column": "1534",
            "party": "10001",
            "currency": "TL",
        },
        "raw_sha256": raw_sha256,
        "raw_size_bytes": int(response["size_bytes"]),
        "response_success": True,
        "row_count": len(observed),
        "unique_month_count": len(observed),
        "coverage": {"start": expected[0], "end": expected[-1]},
        "tp_yp_total": {
            "checked_months": len(observed),
            "rounding_tolerance_try_million": str(ROUNDING_TOLERANCE),
            "maximum_absolute_delta_try_million": str(maximum_delta),
            "signed_delta_counts": {
                "minus_one": signed_deltas[Decimal("-1")],
                "zero": signed_deltas[Decimal("0")],
                "plus_one": signed_deltas[Decimal("1")],
            },
            "sign_balance_rule": (
                "zero_is_modal_and_both_nonzero_signs_are_present_when_any_"
                "nonzero_rounding_delta_exists"
            ),
            "zero_is_mode": zero_is_mode,
            "both_nonzero_signs_present": both_nonzero_signs_present,
            "sign_balance_status": "pass",
            "status": "pass",
        },
        "anchor_comparisons": anchors,
        "credential_recorded": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--record", type=Path, default=DEFAULT_RECORD)
    args = parser.parse_args()
    record = validate(args.manifest.resolve())
    args.record.parent.mkdir(parents=True, exist_ok=True)
    args.record.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(
        "PASS: D01, "
        f"{record['row_count']} ay, raw_sha256={record['raw_sha256']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
