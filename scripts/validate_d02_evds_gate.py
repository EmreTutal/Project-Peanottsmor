"""Validate one live TP.KTF12 EVDS response and write redacted D02 evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RECORD = ROOT / "config" / "acceptance" / "D02_EVDS_ACCEPTANCE.json"
SERIES_CODE = "TP.KTF12"
REQUESTED_START = "2021-01-01"
REQUESTED_END = "2026-06-30"
MONTHLY_REDUCTION_POLICY = "calendar_month_mean"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _iso_date(value: object) -> str:
    return datetime.strptime(str(value), "%d-%m-%Y").date().isoformat()


def validate(manifest_path: Path) -> dict[str, object]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    request = manifest.get("request", {})
    response = manifest.get("response", {})
    files = manifest.get("files", [])
    if manifest.get("status") != "complete" or manifest.get("source") != "evds":
        raise ValueError("manifest is not a completed EVDS ingestion")
    if request.get("method") != "GET":
        raise ValueError("EVDS request was not GET")
    if request.get("credential_transport") != "key request header":
        raise ValueError("EVDS credential was not declared as header-only")
    if request.get("credentials_included_in_manifest") is not False:
        raise ValueError("EVDS manifest must not contain credentials")
    url = unquote(str(request.get("url", "")))
    if not url.startswith("https://evds3.tcmb.gov.tr/igmevdsms-dis/"):
        raise ValueError("request did not use the EVDS3 service URL")
    if "series=TP.KTF12" not in url or "key=" in url.lower():
        raise ValueError("EVDS URL either lacks TP.KTF12 or contains a credential")
    if request.get("parameters") != {
        "series": [SERIES_CODE],
        "start_date": "01-01-2021",
        "end_date": "30-06-2026",
        "type": "json",
    }:
        raise ValueError("EVDS request parameters do not match D02")
    if response.get("http_status") != 200:
        raise ValueError("EVDS response was not HTTP 200")
    if len(files) != 1 or files[0].get("role") != "raw_response":
        raise ValueError("manifest must point to exactly one raw response")

    raw_path = ROOT / str(files[0]["path"])
    raw_sha256 = _sha256(raw_path)
    if raw_sha256 != response.get("sha256") or raw_sha256 != files[0].get("sha256"):
        raise ValueError("EVDS response hash does not match its manifest")
    payload = json.loads(raw_path.read_text(encoding="utf-8"))
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("EVDS response contains no observations")
    if payload.get("totalCount") != len(items):
        raise ValueError("EVDS totalCount differs from its observation list")

    dates = [_iso_date(item.get("Tarih")) for item in items]
    if len(set(dates)) != len(dates):
        raise ValueError("EVDS response contains duplicate observation dates")
    if dates != sorted(dates):
        raise ValueError("EVDS response is not sorted by observation date")
    values = [item.get("TP_KTF12") for item in items]
    nonempty = sum(value not in (None, "") for value in values)
    if nonempty != len(items):
        raise ValueError("TP.KTF12 has missing values in the requested range")
    if dates[0] > REQUESTED_START or dates[-1] < REQUESTED_END:
        raise ValueError("EVDS observations do not cover the requested period")
    overflow_dates = [date for date in dates if date > REQUESTED_END]

    return {
        "schema_version": "1.0",
        "gate_id": "D02",
        "status": "pass",
        "source": "TCMB EVDS3",
        "source_url": "https://evds3.tcmb.gov.tr/igmevdsms-dis/",
        "retrieved_at_utc": manifest["completed_at_utc"],
        "series_code": SERIES_CODE,
        "request_period": {"start": REQUESTED_START, "end": REQUESTED_END},
        "observed_period": {"start": dates[0], "end": dates[-1]},
        "boundary_extension": {
            "present": bool(overflow_dates),
            "reason": (
                "EVDS labels the weekly observation interval containing the "
                "requested month-end with its following Friday date."
            ),
            "overflow_observation_count": len(overflow_dates),
            "overflow_dates": overflow_dates,
            "monthly_reduction_policy": MONTHLY_REDUCTION_POLICY,
            "drop_after_requested_end_before_grouping": True,
            "requested_window_guard": (
                "discard observations dated after request_period.end before "
                "calendar-month grouping"
            ),
        },
        "observation_count": len(items),
        "unique_observation_count": len(set(dates)),
        "nonempty_value_count": nonempty,
        "raw_sha256": raw_sha256,
        "raw_size_bytes": int(response["size_bytes"]),
        "http_status": 200,
        "credential_transport": "request_header",
        "credential_in_url": False,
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
        "PASS: D02, "
        f"{record['observation_count']} gözlem, raw_sha256={record['raw_sha256']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
