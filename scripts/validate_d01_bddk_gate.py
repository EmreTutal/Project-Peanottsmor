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
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "data" / "handoff" / "agent_questions_full_v1"
DEFAULT_RECORD = ROOT / "docs" / "analysis" / "D01_BDDK_ACCEPTANCE.json"
ANCHOR_MONTHS = ("2021-01", "2023-10", "2026-06")
ROUNDING_TOLERANCE = Decimal("1")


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
    for wrapped in rows:
        cells = wrapped.get("cell") if isinstance(wrapped, dict) else None
        if not isinstance(cells, list) or len(cells) != len(expected_names):
            raise ValueError("BDDK row does not match the recorded column layout")
        month = f"{int(cells[1]):04d}-{int(cells[2]):02d}"
        if month in observed:
            raise ValueError(f"duplicate BDDK month: {month}")
        tp, yp, total = (Decimal(str(cells[index])) for index in (3, 4, 5))
        delta = abs(tp + yp - total)
        maximum_delta = max(maximum_delta, delta)
        if delta > ROUNDING_TOLERANCE:
            raise ValueError(f"TP + YP != Toplam for {month}: delta={delta}")
        observed[month] = {"tp": tp, "yp": yp, "total": total}

    expected = _month_keys("2021-01", "2026-06")
    if tuple(sorted(observed)) != expected:
        raise ValueError("BDDK response does not cover all 66 expected months")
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

    return {
        "schema_version": "1.0",
        "gate_id": "D01",
        "status": "pass",
        "source": "BDDK Aylık Bülten / Gelişmiş Gösterim",
        "source_url": request["url"],
        "retrieved_at_utc": manifest["completed_at_utc"],
        "request": {
            "start_month": "2021-01",
            "end_month": "2026-06",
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
