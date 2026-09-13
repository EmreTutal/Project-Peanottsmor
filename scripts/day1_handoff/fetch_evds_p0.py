"""Fetch and normalize the first EVDS data package.

The API key is read from EVDS_API_KEY or requested with a masked prompt. It is
never written to disk. Raw responses are immutable timestamped JSON files.
"""

from __future__ import annotations

import csv
import getpass
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parents[1]
REGISTRY_PATH = PROJECT_DIR / "data" / "catalog" / "series_registry.csv"
RAW_DIR = PROJECT_DIR / "data" / "raw" / "evds"
CLEAN_DIR = PROJECT_DIR / "data" / "clean" / "evds"
QUALITY_DIR = PROJECT_DIR / "data" / "quality"
API_BASE = "https://evds2.tcmb.gov.tr/service/evds"
START_DATE_API = "01-01-2021"
END_DATE_API = "30-06-2026"
START_DATE_ISO = "2021-01-01"
END_DATE_ISO = "2026-06-30"
MISSING_MARKERS = {"", "-", "NA", "N/A", "ND", "NC", "NULL", "NONE"}


def load_registry() -> list[dict[str, str]]:
    with REGISTRY_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    selected = [
        row
        for row in rows
        if row["source"] == "TCMB EVDS"
        and row["priority"] == "P0"
        and row["status"] == "ready"
        and row["official_series_code"]
    ]
    if not selected:
        raise RuntimeError("Katalogda çekime hazır P0 EVDS serisi bulunamadı.")
    return selected


def get_api_key() -> str:
    key = os.environ.get("EVDS_API_KEY", "").strip()
    if not key:
        key = getpass.getpass("EVDS API anahtarı (ekranda görünmez): ").strip()
    if not key:
        raise RuntimeError("EVDS API anahtarı boş bırakılamaz.")
    return key


def safe_group_name(source_url: str, index: int) -> str:
    match = re.search(r"/([^/]+)(?:/[^/]*)?$", source_url.rstrip("/"))
    token = match.group(1) if match else f"group_{index:02d}"
    return re.sub(r"[^A-Za-z0-9_-]+", "_", token).strip("_").lower()


def request_group(api_key: str, codes: list[str]) -> dict:
    series = "-".join(codes)
    url = (
        f"{API_BASE}/series={series}"
        f"&startDate={START_DATE_API}&endDate={END_DATE_API}&type=json"
    )
    request = urllib.request.Request(
        url,
        headers={"key": api_key, "Accept": "application/json", "User-Agent": "hackathon-evds-pipeline/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            body = response.read().decode("utf-8-sig")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"EVDS HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"EVDS bağlantısı kurulamadı: {exc.reason}") from exc
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"EVDS JSON yerine beklenmeyen yanıt döndürdü: {body[:300]}") from exc
    if isinstance(payload, dict) and payload.get("error"):
        raise RuntimeError(f"EVDS hata döndürdü: {payload['error']}")
    return payload


def extract_items(payload: object) -> list[dict]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("items", "data", "results"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
    raise RuntimeError("EVDS yanıtında gözlem listesi bulunamadı.")


def normalize_token(value: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", value.upper()).strip("_")


def find_date_key(item: dict) -> str:
    candidates = {normalize_token(str(key)): str(key) for key in item}
    for candidate in ("TARIH", "DATE", "OBSERVATION_DATE"):
        if candidate in candidates:
            return candidates[candidate]
    raise RuntimeError(f"EVDS gözleminde tarih alanı bulunamadı: {list(item)[:8]}")


def find_series_key(item: dict, code: str) -> str:
    target = normalize_token(code)
    normalized = {normalize_token(str(key)): str(key) for key in item}
    if target in normalized:
        return normalized[target]
    matches = [original for token, original in normalized.items() if token.startswith(target + "_")]
    if len(matches) == 1:
        return matches[0]
    raise RuntimeError(f"{code} için EVDS değer alanı bulunamadı. Alanlar: {list(item)[:12]}")


def parse_date(value: object) -> str:
    text = str(value).strip()
    for pattern in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            pass
    raise RuntimeError(f"Tanınmayan EVDS tarih biçimi: {text}")


def parse_number(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value).strip()
    if text.upper() in MISSING_MARKERS:
        return ""
    text = text.replace("\u00a0", "").replace(" ", "")
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        return format(Decimal(text), "f")
    except InvalidOperation as exc:
        raise RuntimeError(f"Sayısal olmayan EVDS değeri: {value!r}") from exc


def main() -> int:
    registry = load_registry()
    api_key = get_api_key()
    retrieved_at = datetime.now(timezone.utc)
    run_stamp = retrieved_at.strftime("%Y%m%dT%H%M%SZ")
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    QUALITY_DIR.mkdir(parents=True, exist_ok=True)

    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in registry:
        grouped[row["source_url"]].append(row)

    raw_records: list[tuple[dict[str, str], list[dict]]] = []
    manifest_groups = []
    for index, (source_url, rows) in enumerate(grouped.items(), start=1):
        codes = [row["official_series_code"] for row in rows]
        payload = request_group(api_key, codes)
        items = extract_items(payload)
        group_name = safe_group_name(source_url, index)
        raw_path = RAW_DIR / f"{run_stamp}_{group_name}.json"
        raw_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        manifest_groups.append({"group": group_name, "series": codes, "rows": len(items), "file": raw_path.name})
        for row in rows:
            raw_records.append((row, items))

    clean_rows: list[dict[str, str]] = []
    quality_series = []
    for registry_row, items in raw_records:
        code = registry_row["official_series_code"]
        parsed = []
        for item in items:
            date_key = find_date_key(item)
            series_key = find_series_key(item, code)
            observation_date = parse_date(item[date_key])
            if START_DATE_ISO <= observation_date <= END_DATE_ISO:
                parsed.append((observation_date, parse_number(item.get(series_key))))
        parsed.sort(key=lambda pair: pair[0])
        duplicate_dates = sorted({date for date, _ in parsed if sum(1 for d, _ in parsed if d == date) > 1})
        non_missing = [(date, value) for date, value in parsed if value != ""]
        quality_series.append(
            {
                "series_id": registry_row["series_id"],
                "official_series_code": code,
                "observations": len(parsed),
                "non_missing": len(non_missing),
                "missing": len(parsed) - len(non_missing),
                "first_observation": parsed[0][0] if parsed else None,
                "last_observation": parsed[-1][0] if parsed else None,
                "duplicate_dates": duplicate_dates,
            }
        )
        for observation_date, value in parsed:
            clean_rows.append(
                {
                    "observation_date": observation_date,
                    "series_id": registry_row["series_id"],
                    "official_series_code": code,
                    "value": value,
                    "unit": registry_row["unit"],
                    "original_frequency": registry_row["original_frequency"],
                    "aggregation_rule": registry_row["aggregation_rule"],
                    "source": registry_row["source"],
                    "retrieved_at_utc": retrieved_at.isoformat().replace("+00:00", "Z"),
                }
            )

    clean_rows.sort(key=lambda row: (row["series_id"], row["observation_date"]))
    clean_path = CLEAN_DIR / "evds_p0_long.csv"
    fieldnames = [
        "observation_date", "series_id", "official_series_code", "value", "unit",
        "original_frequency", "aggregation_rule", "source", "retrieved_at_utc",
    ]
    with clean_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(clean_rows)

    failures = [
        item["series_id"]
        for item in quality_series
        if item["non_missing"] == 0 or item["duplicate_dates"]
    ]
    quality = {
        "run_at_utc": retrieved_at.isoformat().replace("+00:00", "Z"),
        "requested_period": {"start": START_DATE_ISO, "end": END_DATE_ISO},
        "series": quality_series,
        "critical_failures": failures,
    }
    quality_path = QUALITY_DIR / "evds_p0_quality.json"
    quality_path.write_text(json.dumps(quality, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest = {
        "run_at_utc": retrieved_at.isoformat().replace("+00:00", "Z"),
        "requested_period": {"start": START_DATE_ISO, "end": END_DATE_ISO},
        "groups": manifest_groups,
        "clean_file": str(clean_path.relative_to(PROJECT_DIR)),
        "quality_file": str(quality_path.relative_to(PROJECT_DIR)),
    }
    (RAW_DIR / f"{run_stamp}_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"Tamam: {len(registry)} seri, {len(clean_rows)} temiz gözlem.")
    print(f"Temiz veri: {clean_path}")
    print(f"Kalite raporu: {quality_path}")
    if failures:
        print("Kontrol gerekli: " + ", ".join(failures), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nİşlem iptal edildi.", file=sys.stderr)
        raise SystemExit(130)
    except Exception as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        raise SystemExit(1)
