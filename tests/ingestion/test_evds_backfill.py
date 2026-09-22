from __future__ import annotations

import csv
import json
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote

import pytest

from peanottsmor.contracts import Frequency
from peanottsmor.ingestion.evds_backfill import (
    BackfillError,
    _silver,
    load_plan,
    request_ingest_id,
    run_backfill,
)
from peanottsmor.ingestion.common import StoredResponse
from peanottsmor.ingestion.evds_inventory import (
    INVENTORY_COLUMNS,
    INVENTORY_PATH,
    build_dry_run_plan,
)
from peanottsmor.ingestion.http import HttpResponse
from peanottsmor.normalization.parsers.common import ParseError, parse_source_date
from peanottsmor.normalization.parsers.evds import SeriesSpec, parse_multi_series_response
from peanottsmor.normalization.silver_io import SILVER_OBSERVATIONS, read_table_rows

API_KEY = "backfill-test-key"


def test_daily_response_capped_at_1000_dates_is_not_published(tmp_path: Path) -> None:
    first = date(2023, 1, 1)
    items = [
        {"Tarih": (first + timedelta(days=offset)).strftime("%d-%m-%Y"), "TP_D_A": "1"}
        for offset in range(1000)
    ]
    raw_path = tmp_path / "response.json"
    raw_path.write_text(json.dumps({"items": items}), encoding="utf-8")
    bronze = StoredResponse("evdsb_test", raw_path, tmp_path / "manifest.json", "0" * 64, 0)
    request = {
        "request_id": "daily-test", "datagroup_code": "bie_d", "native_frequency": "daily",
        "series_codes": ["TP.D.A"], "start_date": "01-01-2021", "end_date": "31-12-2025",
    }
    inventory = {"TP.D.A": {"inventory_id": "evds.TP.D.A", "unit": "Adet",
                            "coverage_start": "2021-01-01"}}

    status, rows, reason = _silver(tmp_path, request, bronze, inventory)
    assert status == "quarantined"
    assert rows == 0
    assert "1.000" in reason

SERIES = {
    # code: (datagroup, native frequency, unit, coverage start, coverage end)
    "TP.M.A": ("bie_m", "monthly", "bin TL", "2006-01-01", "2021-03-01"),
    "TP.M.B": ("bie_m", "monthly", "", "2006-01-01", "2021-03-01"),
    "TP.Q.A": ("bie_q", "quarterly", "Yüzde", "2006-01-01", "2021-06-30"),
    "TP.Y.A": ("bie_y", "yearly", "Adet", "2006-01-01", "2021-12-31"),
}

ITEMS = {
    "bie_m": [
        {"Tarih": "2021-1", "TP_M_A": "10.50000000", "TP_M_B": None},
        {"Tarih": "2021-2", "TP_M_A": "11.00000000", "TP_M_B": None},
        {"Tarih": "2021-3", "TP_M_A": None, "TP_M_B": None},
    ],
    "bie_q": [
        {"Tarih": "2021-Q1", "TP_Q_A": "3248.10000000"},
        {"Tarih": "2021-Q2", "TP_Q_A": "3427.90000000"},
    ],
    "bie_y": [{"Tarih": 2021, "TP_Y_A": "521.56600000"}],
}


def _write_inventory(root: Path) -> None:
    path = root / INVENTORY_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=INVENTORY_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for code, (group, native, unit, start, end) in SERIES.items():
            writer.writerow(
                {
                    **{name: "" for name in INVENTORY_COLUMNS},
                    "inventory_id": f"evds.{code}",
                    "series_code": code,
                    "datagroup_code": group,
                    "category_path": "TEST",
                    "native_frequency": native,
                    "unit": unit,
                    "coverage_start": start,
                    "coverage_end": end,
                    "review_status": "needs_review",
                    "metadata_snapshot_id": "evds_inventory_test",
                }
            )


def _setup(root: Path) -> Path:
    _write_inventory(root)
    return build_dry_run_plan(
        root, window_start=date(2021, 1, 1), window_end=date(2021, 12, 31)
    ).path


class FakeEvds:
    def __init__(self, *, fail_groups: set[str] = frozenset(), drop_column: str = "") -> None:
        self.calls: list[str] = []
        self.fail_groups = set(fail_groups)
        self.drop_column = drop_column

    def __call__(self, request, *, timeout_seconds):
        assert request.get_header("Key") == API_KEY
        url = unquote(request.full_url)
        self.calls.append(url)
        codes = url.split("series=", 1)[1].split("&", 1)[0].split("-")
        group = SERIES[codes[0]][0]
        if group in self.fail_groups:
            raise OSError("bağlantı koptu")
        columns = {code.replace(".", "_") for code in codes} - {self.drop_column}
        items = [
            {key: value for key, value in item.items() if key == "Tarih" or key in columns}
            for item in ITEMS[group]
        ]
        content = json.dumps({"totalCount": len(items), "items": items}).encode()
        return HttpResponse(content, 200, "application/json", request.full_url)


def _run(root: Path, send: FakeEvds, **options):
    return run_backfill(
        root,
        api_key=API_KEY,
        base_url="https://evds.example/igmevdsms-dis",
        workers=2,
        calls_per_minute=6000,
        http_send=send,
        **options,
    )


def test_parser_reads_quarter_labels_and_numeric_years() -> None:
    assert parse_source_date("2021-Q3") == (date(2021, 7, 1), "quarter")
    assert parse_source_date(2021) == (date(2021, 1, 1), "year")
    with pytest.raises(ParseError):
        parse_source_date(True)

    content = json.dumps({"items": ITEMS["bie_q"]}).encode()
    rows = parse_multi_series_response(
        content=content,
        ingest_id="ing",
        snapshot_id="bronze:x",
        series=[SeriesSpec("evds.TP.Q.A", "TP.Q.A", "Yüzde")],
        frequency=Frequency.QUARTERLY,
    )
    assert [(row.period_start, row.period_end) for row in rows] == [
        ("2021-01-01", "2021-03-31"),
        ("2021-04-01", "2021-06-30"),
    ]


def test_multi_series_parse_refuses_the_whole_response_on_one_bad_column() -> None:
    content = json.dumps({"items": [{"Tarih": "2021-1", "TP_M_A": "1"}]}).encode()
    with pytest.raises(ParseError, match="TP_M_B"):
        parse_multi_series_response(
            content=content,
            ingest_id="ing",
            snapshot_id="bronze:x",
            series=[
                SeriesSpec("evds.TP.M.A", "TP.M.A", ""),
                SeriesSpec("evds.TP.M.B", "TP.M.B", ""),
            ],
            frequency=Frequency.MONTHLY,
        )


def test_backfill_writes_bronze_and_long_parquet_silver_per_request(tmp_path: Path) -> None:
    _setup(tmp_path)
    send = FakeEvds()
    outcome = _run(tmp_path, send)

    assert outcome.counts == {"complete": 3}
    assert len(send.calls) == 3  # one request per data group
    by_group = {item.request_id.split(".b")[0]: item for item in outcome.results}

    monthly = by_group["bie_m"]
    assert monthly.series_count == 2 and monthly.row_count == 6
    _, rows = read_table_rows(tmp_path / monthly.silver_path / SILVER_OBSERVATIONS)
    assert {row["series_id"] for row in rows} == {"evds.TP.M.A", "evds.TP.M.B"}
    assert [row["value"] for row in rows if row["series_id"] == "evds.TP.M.A"] == ["10.5", "11.0", ""]
    quality = json.loads((tmp_path / monthly.silver_path / "quality.json").read_text("utf-8"))
    assert quality["status"] == "pass"
    assert quality["series_without_values"] == ["TP.M.B"]
    assert quality["series_without_unit"] == ["TP.M.B"]
    manifest = json.loads(
        (tmp_path / monthly.silver_path / "normalization_manifest.json").read_text("utf-8")
    )
    assert manifest["bronze"]["ingest_id"] == monthly.ingest_id
    assert manifest["week_anchor"] is None

    _, yearly = read_table_rows(tmp_path / by_group["bie_y"].silver_path / SILVER_OBSERVATIONS)
    assert [(row["period_start"], row["period_end"]) for row in yearly] == [("2021-01-01", "2021-12-31")]

    report = json.loads(outcome.report_path.read_text("utf-8"))
    assert report["status_counts"] == {"complete": 3}
    assert report["silver_rows"] == 6 + 2 + 1
    written = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert all(API_KEY.encode() not in path.read_bytes() for path in written)
    assert not (tmp_path / "data" / "catalog" / "acquired").exists()  # nothing admitted


def test_rerun_reuses_bronze_and_silver_without_calling_evds(tmp_path: Path) -> None:
    _setup(tmp_path)
    first = _run(tmp_path, FakeEvds())
    before = {
        item.request_id: (tmp_path / item.silver_path / SILVER_OBSERVATIONS).read_bytes()
        for item in first.results
    }
    send = FakeEvds()
    second = _run(tmp_path, send)
    assert send.calls == []
    assert second.counts == {"complete": 3}
    assert not any(item.fetched for item in second.results)
    for item in second.results:
        assert (tmp_path / item.silver_path / SILVER_OBSERVATIONS).read_bytes() == before[item.request_id]


def test_torn_bronze_write_is_cleared_and_refetched(tmp_path: Path) -> None:
    plan_path = _setup(tmp_path)
    request = json.loads(plan_path.read_text("utf-8"))["requests"][0]
    orphan = tmp_path / "data" / "raw" / "evds" / request_ingest_id(request) / "part-0001.json"
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b'{"half":')

    outcome = _run(tmp_path, FakeEvds())
    assert outcome.counts == {"complete": 3}
    assert json.loads(orphan.read_bytes())["items"]


def test_fetch_failure_is_reported_and_the_rest_continue(tmp_path: Path) -> None:
    _setup(tmp_path)
    outcome = _run(tmp_path, FakeEvds(fail_groups={"bie_q"}))
    assert outcome.counts == {"complete": 2, "fetch_failed": 1}
    failed = next(item for item in outcome.results if item.status == "fetch_failed")
    assert "bağlantı koptu" in failed.error

    retry = _run(tmp_path, FakeEvds())
    assert retry.counts == {"complete": 3}


def test_unparseable_response_is_quarantined_not_published(tmp_path: Path) -> None:
    _setup(tmp_path)
    outcome = _run(tmp_path, FakeEvds(drop_column="TP_M_B"))
    assert outcome.counts == {"complete": 2, "quarantined": 1}
    bad = next(item for item in outcome.results if item.status == "quarantined")
    assert "TP_M_B" in bad.error
    assert (tmp_path / "data" / "quarantine" / "evds" / bad.ingest_id / "silver.json").is_file()
    assert not (tmp_path / "data" / "normalized" / "evds" / "backfill" / bad.ingest_id).exists()


def test_plan_from_an_older_inventory_is_refused(tmp_path: Path) -> None:
    plan_path = _setup(tmp_path)
    inventory = tmp_path / INVENTORY_PATH
    inventory.write_bytes(inventory.read_bytes() + b"\n")
    with pytest.raises(BackfillError, match="güncel envantere"):
        load_plan(tmp_path, plan_path)


def test_limit_runs_only_the_first_requests(tmp_path: Path) -> None:
    _setup(tmp_path)
    send = FakeEvds()
    outcome = _run(tmp_path, send, limit=1)
    assert len(outcome.results) == 1 and len(send.calls) == 1
