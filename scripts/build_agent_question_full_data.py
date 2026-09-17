"""Build the official BDDK data slices required by the 21-question suite.

The script intentionally keeps source-specific tables separate.  It archives raw
responses under the ignored ``data/raw`` tree and writes only compact, reviewed
CSV files plus provenance metadata to ``data/handoff/agent_questions_full_v1``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import time
import unicodedata
from http.cookiejar import CookieJar
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "data" / "agent_question_sources_v1.json"
PACKAGE_DIR = ROOT / "data" / "handoff" / "agent_questions_full_v1"
RAW_DIR = ROOT / "data" / "raw" / "agent_questions_full_v1"

BDDK_MONTHLY_URL = (
    "https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisRaporGetir"
)
FINTURK_URL = "https://www.bddk.org.tr/BultenFinturk/tr/Home/VeriGetir"
BDDK_WEEKLY_LANDING_URL = "https://www.bddk.org.tr/BultenHaftalik/tr/Gelismis"
BDDK_WEEKLY_REPORT_URL = (
    "https://www.bddk.org.tr/BultenHaftalik/tr/Gelismis/GelismisRaporGetir"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--stage",
        choices=("bddk-monthly", "bddk-weekly", "finturk", "finalize", "all"),
        default="all",
    )
    parser.add_argument("--workers", type=int, default=6)
    return parser.parse_args()


def post_json(url: str, fields: list[tuple[str, str]], retries: int = 3) -> dict:
    body = urlencode(fields).encode("utf-8")
    request = Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "Accept": "application/json",
            "User-Agent": "Project-Peanottsmor/0.1 (+traceable-ingestion)",
        },
    )
    for attempt in range(retries):
        try:
            with urlopen(request, timeout=120) as response:
                payload = json.loads(response.read())
            if payload.get("success") is not True:
                raise ValueError(f"source returned success=false: {payload.get('error')}")
            return payload
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
            if attempt + 1 == retries:
                raise RuntimeError(f"request failed after {retries} attempts: {url}") from exc
            time.sleep(1.5 * (attempt + 1))
    raise AssertionError("unreachable")


def ascii_slug(value: str) -> str:
    value = value.replace("İ", "I").replace("ı", "i")
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def write_raw(source: str, key: str, payload: dict) -> tuple[Path, str]:
    target = RAW_DIR / source / f"{key}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    target.write_bytes(data)
    return target, hashlib.sha256(data).hexdigest()


def write_raw_bytes(source: str, key: str, data: bytes, extension: str) -> tuple[Path, str]:
    target = RAW_DIR / source / f"{key}{extension}"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return target, hashlib.sha256(data).hexdigest()


def write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=fieldnames,
            extrasaction="ignore",
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)


def month_keys(start: str, end: str) -> list[str]:
    start_year, start_month = map(int, start.split("-"))
    end_year, end_month = map(int, end.split("-"))
    result = []
    year, month = start_year, start_month
    while (year, month) <= (end_year, end_month):
        result.append(f"{year:04d}-{month:02d}-01")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return result


def quarter_keys(start: str, end: str) -> list[str]:
    start_year, start_month = map(int, start.split("-"))
    end_year, end_month = map(int, end.split("-"))
    result = []
    year, month = start_year, start_month
    while (year, month) <= (end_year, end_month):
        result.append(f"{year:04d}-{month:02d}")
        month += 3
        if month > 12:
            year, month = year + 1, month - 12
    return result


def fetch_monthly_candidate(series_id: str, period: dict) -> tuple[str, dict, Path, str]:
    fields = [
        ("baslangicYil", period["monthly_start"][:4]),
        ("baslangicAy", str(int(period["monthly_start"][5:]))),
        ("bitisYil", period["monthly_end"][:4]),
        ("bitisAy", str(int(period["monthly_end"][5:]))),
        ("periyot", "1"),
        ("paraBirimi", "TL"),
        ("taraf", "10001"),
        ("kalemSutun", series_id),
        ("gosterimTuru", "grid"),
    ]
    payload = post_json(BDDK_MONTHLY_URL, fields)
    raw_path, digest = write_raw("bddk_monthly", series_id, payload)
    return series_id, payload, raw_path, digest


def select_column_index(col_names: list[str], selector: str) -> int:
    candidates = []
    for index, name in enumerate(col_names):
        slug = ascii_slug(str(name))
        if selector == "yp" and (slug == "yp" or slug.endswith("_yp")):
            candidates.append(index)
        if selector == "total" and (
            slug == "toplam" or slug.endswith("_toplam") or slug.endswith("_total")
        ):
            candidates.append(index)
        if selector not in {"total", "yp"} and selector in slug:
            candidates.append(index)
    if not candidates:
        raise ValueError(f"column selector {selector!r} not found in {col_names!r}")
    return candidates[-1]


def build_bddk_monthly(config: dict, workers: int) -> dict:
    candidates = sorted(
        {series_id for metric in config["bddk_monthly"] for series_id in metric["series_ids"]}
    )
    fetched: dict[str, dict] = {}
    provenance = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(fetch_monthly_candidate, series_id, config["period"]): series_id
            for series_id in candidates
        }
        for future in as_completed(futures):
            series_id, payload, raw_path, digest = future.result()
            fetched[series_id] = payload
            provenance.append(
                {
                    "series_id": series_id,
                    "raw_path": raw_path.relative_to(ROOT).as_posix(),
                    "sha256": digest,
                    "rows": len(payload["Json"]["data"]["rows"]),
                }
            )

    expected = month_keys(
        config["period"]["monthly_start"], config["period"]["monthly_end"]
    )
    output: dict[str, dict] = {month: {"month_start": month} for month in expected}
    metric_coverage = {}
    for metric in config["bddk_monthly"]:
        values: dict[str, tuple[int, float]] = {}
        for priority, series_id in reversed(list(enumerate(metric["series_ids"]))):
            payload = fetched[series_id]
            source_rows = payload["Json"]["data"]["rows"]
            if not source_rows:
                continue
            names = payload["Json"]["colNames"]
            value_index = select_column_index(names, metric["value_column"])
            for wrapped in source_rows:
                cells = wrapped["cell"]
                month = f"{int(cells[1]):04d}-{int(cells[2]):02d}-01"
                if month in output and cells[value_index] is not None:
                    values[month] = (priority, cells[value_index])
        missing = [month for month in expected if month not in values]
        for month, (_, value) in values.items():
            output[month][metric["metric"]] = value
        metric_coverage[metric["metric"]] = {
            "rows": len(values),
            "missing_months": missing,
            "series_ids": metric["series_ids"],
            "value_column": metric["value_column"],
        }

    rows = [output[month] for month in expected]
    fields = ["month_start"] + [item["metric"] for item in config["bddk_monthly"]]
    write_csv(PACKAGE_DIR / "bddk_monthly.csv", rows, fields)
    return {
        "file": "bddk_monthly.csv",
        "rows": len(rows),
        "metrics": metric_coverage,
        "raw_responses": sorted(provenance, key=lambda item: int(item["series_id"])),
    }


def fetch_weekly_candidate(series_id: str) -> tuple[str, bytes, Path, str]:
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    landing_request = Request(
        BDDK_WEEKLY_LANDING_URL,
        headers={"User-Agent": "Project-Peanottsmor/0.1 (+traceable-ingestion)"},
    )
    with opener.open(landing_request, timeout=120) as response:
        landing = response.read().decode("utf-8")
    token_match = re.search(
        r'name="__RequestVerificationToken" type="hidden" value="([^"]+)"', landing
    )
    if not token_match:
        raise ValueError("BDDK weekly anti-forgery token was not found")
    fields = [
        ("__RequestVerificationToken", token_match.group(1)),
        ("BaslangicTarihi", "8.01.2021 00:00:00"),
        ("BitisTarihi", "26.06.2026 00:00:00"),
        ("dil", "tr"),
        ("Kalemler", series_id),
        ("Taraflar", "10001"),
        ("SeciliParalar", "TL"),
        ("kalemSutun", "Toplam"),
    ]
    request = Request(
        BDDK_WEEKLY_REPORT_URL,
        data=urlencode(fields).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "User-Agent": "Project-Peanottsmor/0.1 (+traceable-ingestion)",
        },
    )
    with opener.open(request, timeout=180) as response:
        content = response.read()
    raw_path, digest = write_raw_bytes("bddk_weekly", series_id, content, ".html")
    return series_id, content, raw_path, digest


def parse_tr_number(value: str) -> float:
    cleaned = re.sub(r"\s+", "", value).replace(".", "").replace(",", ".")
    return float(cleaned)


def parse_weekly_html(content: bytes) -> list[dict]:
    html = content.decode("utf-8")
    table_match = re.search(
        r'<table[^>]+id="TabloExcelGelismis2"[^>]*>(.*?)</table>',
        html,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if not table_match:
        raise ValueError("BDDK weekly machine-readable table was not found")
    rows = []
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
        day, month, year = map(int, cells[0].split("."))
        try:
            value = parse_tr_number(cells[1])
        except ValueError:
            continue
        rows.append(
            {
                "observation_date": f"{year:04d}-{month:02d}-{day:02d}",
                "value": value,
            }
        )
    if not rows:
        raise ValueError("BDDK weekly table contained no observations")
    return rows


def build_bddk_weekly(config: dict, workers: int) -> dict:
    candidates = sorted(
        {series_id for metric in config["bddk_weekly"] for series_id in metric["series_ids"]}
    )
    fetched = {}
    provenance = []
    with ThreadPoolExecutor(max_workers=min(workers, len(candidates))) as pool:
        futures = {pool.submit(fetch_weekly_candidate, item): item for item in candidates}
        for future in as_completed(futures):
            series_id, content, raw_path, digest = future.result()
            rows = parse_weekly_html(content)
            fetched[series_id] = rows
            provenance.append(
                {
                    "series_id": series_id,
                    "raw_path": raw_path.relative_to(ROOT).as_posix(),
                    "sha256": digest,
                    "rows": len(rows),
                }
            )
    all_dates = sorted({row["observation_date"] for rows in fetched.values() for row in rows})
    output = {date: {"observation_date": date} for date in all_dates}
    coverage = {}
    for metric in config["bddk_weekly"]:
        values = {}
        for series_id in reversed(metric["series_ids"]):
            for row in fetched[series_id]:
                values[row["observation_date"]] = row["value"]
        for date, value in values.items():
            output[date][metric["metric"]] = value
        coverage[metric["metric"]] = {
            "rows": len(values),
            "first": min(values),
            "last": max(values),
            "series_ids": metric["series_ids"],
        }
    fields = ["observation_date"] + [item["metric"] for item in config["bddk_weekly"]]
    write_csv(PACKAGE_DIR / "bddk_weekly.csv", [output[date] for date in all_dates], fields)
    return {
        "file": "bddk_weekly.csv",
        "rows": len(all_dates),
        "metrics": coverage,
        "raw_responses": sorted(provenance, key=lambda item: int(item["series_id"])),
    }


def fetch_finturk(table_id: str, period: str) -> tuple[str, str, dict, Path, str]:
    fields = [
        ("tabloNo", table_id),
        ("donem", period),
        ("tarafList[0]", "10001"),
        ("sehirList[0]", "HEPSİ"),
    ]
    payload = post_json(FINTURK_URL, fields)
    raw_path, digest = write_raw("finturk", f"table_{table_id}_{period}", payload)
    return table_id, period, payload, raw_path, digest


def build_finturk(config: dict, workers: int) -> dict:
    periods = quarter_keys(
        config["period"]["quarterly_start"], config["period"]["quarterly_end"]
    )
    requests = [
        (table["table_id"], period)
        for table in config["bddk_finturk"]
        for period in periods
    ]
    fetched: dict[tuple[str, str], dict] = {}
    provenance = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(fetch_finturk, table_id, period): (table_id, period)
            for table_id, period in requests
        }
        for future in as_completed(futures):
            table_id, period, payload, raw_path, digest = future.result()
            fetched[(table_id, period)] = payload
            provenance.append(
                {
                    "table_id": table_id,
                    "period": period,
                    "raw_path": raw_path.relative_to(ROOT).as_posix(),
                    "sha256": digest,
                    "rows": len(payload["Json"]["data"]["rows"]),
                }
            )

    tables = {}
    for table in config["bddk_finturk"]:
        table_id = table["table_id"]
        rows = []
        ordered_fields: list[str] = []
        period_counts = {}
        for period in periods:
            payload = fetched[(table_id, period)]
            names = [ascii_slug(str(name)) for name in payload["Json"]["colNames"]]
            for name in names:
                if name not in ordered_fields:
                    ordered_fields.append(name)
            source_rows = payload["Json"]["data"]["rows"]
            period_counts[period] = len(source_rows)
            for wrapped in source_rows:
                rows.append(dict(zip(names, wrapped["cell"], strict=True)))
        write_csv(PACKAGE_DIR / table["file"], rows, ordered_fields)
        tables[table_id] = {
            "file": table["file"],
            "title": table["title"],
            "rows": len(rows),
            "period_row_counts": period_counts,
            "columns": ordered_fields,
        }
    return {
        "periods": periods,
        "tables": tables,
        "raw_responses": sorted(
            provenance, key=lambda item: (int(item["table_id"]), item["period"])
        ),
    }


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def csv_metadata(path: Path) -> dict:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
    return {
        "file": path.name,
        "rows": len(rows),
        "columns": reader.fieldnames or [],
        "sha256": sha256(path),
    }


def main() -> int:
    args = parse_args()
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    PACKAGE_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = PACKAGE_DIR / "source_manifest.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.exists()
        else {
            "schema_version": "1.0",
            "package_id": "agent_questions_full_v1",
            "official_sources": {
                "bddk_monthly": BDDK_MONTHLY_URL,
                "bddk_weekly": BDDK_WEEKLY_REPORT_URL,
                "bddk_finturk": FINTURK_URL,
                "evds": "https://evds3.tcmb.gov.tr/",
                "tcmb_one_week_repo": "https://www.tcmb.gov.tr/wps/wcm/connect/TR/TCMB%20TR/Main%20Menu/Temel%20Faaliyetler/Para%20Politikasi/Merkez%20Bankasi%20Faiz%20Oranlari/1%20Hafta%20Repo",
                "bist_gold_pdf": "https://www.borsaistanbul.com/dosyalar/kmtp/veriler/kmp_au.pdf",
            },
        }
    )
    if args.stage in {"bddk-monthly", "all"}:
        manifest["bddk_monthly"] = build_bddk_monthly(config, args.workers)
    if args.stage in {"bddk-weekly", "all"}:
        manifest["bddk_weekly"] = build_bddk_weekly(config, args.workers)
    if args.stage in {"finturk", "all"}:
        manifest["bddk_finturk"] = build_finturk(config, args.workers)
    manifest["built_at_utc"] = datetime.now(UTC).isoformat()
    manifest["config"] = {
        "path": CONFIG_PATH.relative_to(ROOT).as_posix(),
        "sha256": sha256(CONFIG_PATH),
    }
    manifest["reviewed_package_files"] = [
        csv_metadata(path) for path in sorted(PACKAGE_DIR.glob("*.csv"))
    ]
    manifest["manual_source_notes"] = {
        "evds_monthly.csv": "EVDS3 web export; monthly, level, 2021-01 through 2026-06",
        "evds_usd_weekly.csv": "EVDS3 web export; weekly, Bitiş conversion; exact BDDK Friday window",
        "tcmb_policy_rate_monthly.csv": "Derived from official decision table using the rate effective at each month end",
        "bist_gold_transactions_latest.csv": "Extracted from page 1 of the official one-page PDF; last non-zero month is 2026-08",
        "bist_gold_transactions_2026_monthly.csv": "Monthly rows extracted from page 1 of the same official PDF",
        "evds_bist_gold_monthly_latest.csv": "EVDS3 TP.ALTINPIYASA.KAP05; monthly arithmetic mean for the latest PDF comparison window",
        "official_web_context_registry.csv": "Allow-listed official entry points for Q11 runtime event enrichment",
    }
    q17_raw = RAW_DIR / "bddk_monthly" / "q17_housing_2024.xlsx"
    q18_raw = RAW_DIR / "bist" / "kmp_au_2026-09-14.pdf"
    q19_fixture = ROOT / "tests" / "fixtures" / "web" / "q19_total_credit.png"
    manifest["external_evidence"] = {
        "Q17": {
            "url": "https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisExceleAktar?baslangicYil=2024&baslangicAy=1&bitisYil=2024&bitisAy=12&periyot=1&paraBirimi=TL&taraf=10001&kalemSutun=1534",
            "download_verified": q17_raw.exists(),
            "raw_sha256": sha256(q17_raw) if q17_raw.exists() else None,
        },
        "Q18": {
            "url": "https://www.borsaistanbul.com/dosyalar/kmtp/veriler/kmp_au.pdf",
            "retrieved_date": "2026-09-14",
            "page": 1,
            "raw_sha256": sha256(q18_raw) if q18_raw.exists() else None,
        },
        "Q19": {
            "path": q19_fixture.relative_to(ROOT).as_posix(),
            "sha256": sha256(q19_fixture),
            "source_rows": ["2025-12-01", "2026-06-01"],
            "delivery_url": "https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/main/q19_total_credit.png",
            "serve_command": "python scripts/serve_agent_question_fixtures.py",
        },
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    data_files = sorted(PACKAGE_DIR.glob("*.csv"))
    checksums = "".join(
        f"{sha256(path)}  {path.relative_to(ROOT).as_posix()}\n" for path in data_files
    )
    (PACKAGE_DIR / "checksums.sha256").write_text(
        checksums,
        encoding="utf-8",
        newline="\n",
    )
    print(json.dumps({"package": str(PACKAGE_DIR), "files": len(data_files)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
