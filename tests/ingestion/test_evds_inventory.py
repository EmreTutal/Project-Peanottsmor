from __future__ import annotations

import csv
import json
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from peanottsmor.ingestion.evds_inventory import (
    InventoryError,
    build_dry_run_plan,
    build_inventory,
    expected_rows,
    parse_categories,
    parse_datagroups,
    parse_series_list,
    snapshot_evds_inventory,
)
from peanottsmor.ingestion.http import HttpResponse


API_KEY = "test-key-never-persisted"

CATEGORIES = json.dumps(
    [
        {"CATEGORY_ID": 1.0, "TOPIC_TITLE_TR": "PİYASA VERİLERİ", "TOPIC_TITLE_ENG": "MARKET DATA", "SEVIYE": 1, "UST_CATEGORY_ID": -1},
        {"CATEGORY_ID": 101.0, "TOPIC_TITLE_TR": "KURLAR", "TOPIC_TITLE_ENG": "EXCHANGE RATES", "SEVIYE": 2, "UST_CATEGORY_ID": 1},
    ],
    ensure_ascii=False,
).encode()


def _datagroup(code: str, frequency: float, label: str, **extra: object) -> dict[str, object]:
    return {
        "DATAGROUP_CODE": code,
        "CATEGORY_ID": 101.0,
        "DATAGROUP_NAME": f"{code} adı",
        "DATAGROUP_NAME_ENG": f"{code} name",
        "FREQUENCY": frequency,
        "FREQUENCY_STR": label,
        "DATASOURCE": "TCMB",
        "BIRIMI": "TL",
        "BIRIMI_EN": "TRY",
        "START_DATE": "01-01-2000",
        "END_DATE": "01-07-2026",
        "LAST_UPDATED": "12-12-2025",
        "METADATA_LINK": None,
        **extra,
    }


DATAGROUPS = json.dumps(
    [
        _datagroup("bie_daily", 1.0, "GÜNLÜK"),
        _datagroup("bie_monthly", 9.0, "AYLIK"),
        _datagroup("bie_weekly", 5.0, "HAFTALIK(CUMA)"),
    ],
    ensure_ascii=False,
).encode()


def _series(code: str, group: str, start: str, end: str, **extra: object) -> dict[str, object]:
    return {
        "SERIE_CODE": code,
        "DATAGROUP_CODE": group,
        "SERIE_NAME": f"{code}  adı",
        "SERIE_NAME_ENG": f"{code} name",
        "DEFAULT_AGG_METHOD": "avg",
        "DATASOURCE": "TCMB",
        "START_DATE": start,
        "END_DATE": end,
        "SEVIYE": 1,
        "UST_SERIE_CODE": "-1",
        **extra,
    }


SERIES = {
    "bie_daily": [_series("TP.D.A", "bie_daily", "02-01-1950", "22-09-2026")],
    "bie_monthly": [
        _series("TP.M.A", "bie_monthly", "01-01-2006", "01-06-2026"),
        _series("TP.M.B", "bie_monthly", "01-01-2006", "01-12-2019"),  # ended before 2021
        _series("TP.M.C", "bie_monthly", "01-03-2024", "01-06-2026", UST_SERIE_CODE="TP.M.A"),
    ],
    "bie_weekly": [_series("TP.W.A", "bie_weekly", "01-01-2010", "18-09-2026")],
}


def _fake_send(calls: list[str]):
    def send(request, *, timeout_seconds):
        assert request.get_header("Key") == API_KEY
        url = request.full_url
        calls.append(url)
        if url.endswith("categories/type=json"):
            content = CATEGORIES
        elif "datagroups/mode=0" in url:
            content = DATAGROUPS
        elif "serieList/" in url:
            code = url.rsplit("code=", 1)[-1]
            content = json.dumps(SERIES[code], ensure_ascii=False).encode()
        else:  # pragma: no cover - a new endpoint must be made explicit.
            raise AssertionError(url)
        return HttpResponse(content, 200, "application/json", url)

    return send


def _snapshot(root: Path, calls: list[str] | None = None):
    return snapshot_evds_inventory(
        root,
        api_key=API_KEY,
        base_url="https://evds.example/igmevdsms-dis",
        workers=2,
        calls_per_minute=6000,
        http_send=_fake_send(calls if calls is not None else []),
        generated_at=datetime(2026, 9, 21, tzinfo=timezone.utc),
    )


def test_parsers_map_frequencies_and_category_paths() -> None:
    categories = parse_categories(CATEGORIES)
    datagroups = parse_datagroups(DATAGROUPS)
    assert datagroups["bie_weekly"].native_frequency == "weekly_friday"
    assert datagroups["bie_weekly"].catalog_frequency == "weekly"
    assert datagroups["bie_monthly"].end_date == "2026-07-01"

    rows = build_inventory(
        categories=categories,
        datagroups=datagroups,
        series_lists={
            code: parse_series_list(json.dumps(items).encode(), datagroup_code=code)
            for code, items in SERIES.items()
        },
    )
    by_code = {row.series_code: row for row in rows}
    assert by_code["TP.M.A"].category_path == "PİYASA VERİLERİ > KURLAR"
    assert by_code["TP.M.A"].series_name == "TP.M.A adı"
    assert by_code["TP.M.A"].unit == "TL"
    assert by_code["TP.M.C"].parent_series_code == "TP.M.A"
    assert by_code["TP.M.A"].parent_series_code == ""
    assert by_code["TP.D.A"].coverage_start == "1950-01-02"


def test_every_series_starts_needs_review_with_unknown_semantics() -> None:
    rows = build_inventory(
        categories=parse_categories(CATEGORIES),
        datagroups=parse_datagroups(DATAGROUPS),
        series_lists=SERIES,
    )
    assert {row.review_status for row in rows} == {"needs_review"}
    assert {row.measure_type for row in rows} == {"unknown"}
    assert {row.cumulation for row in rows} == {"unknown"}


def test_unknown_frequency_is_refused_instead_of_guessed() -> None:
    content = json.dumps([_datagroup("bie_x", 99.0, "YENİ")]).encode()
    with pytest.raises(InventoryError, match="frekans kodu: 99"):
        parse_datagroups(content)
    weekly = json.dumps([_datagroup("bie_x", 5.0, "HAFTALIK(PAZAR)")]).encode()
    with pytest.raises(InventoryError, match="haftalık"):
        parse_datagroups(weekly)


def test_series_listed_under_another_group_is_refused() -> None:
    content = json.dumps([_series("TP.X", "bie_other", "01-01-2020", "01-01-2021")]).encode()
    with pytest.raises(InventoryError, match="başka bir veri grubuna"):
        parse_series_list(content, datagroup_code="bie_monthly")


def test_series_code_in_two_groups_is_refused() -> None:
    series = {
        **SERIES,
        "bie_weekly": [_series("TP.M.A", "bie_weekly", "01-01-2010", "18-09-2026")],
    }
    with pytest.raises(InventoryError, match="iki veri grubunda"):
        build_inventory(
            categories=parse_categories(CATEGORIES),
            datagroups=parse_datagroups(DATAGROUPS),
            series_lists=series,
        )


def test_snapshot_preserves_raw_metadata_without_the_key() -> None:
    calls: list[str] = []
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        snapshot = _snapshot(root, calls)
        assert snapshot.row_count == 5
        assert snapshot.datagroup_count == 3
        assert snapshot.frequency_counts == {"daily": 1, "monthly": 3, "weekly_friday": 1}
        assert len(calls) == 5  # categories + datagroups + one serieList per group
        assert (snapshot.raw_directory / "categories.json").read_bytes() == CATEGORIES
        assert (snapshot.raw_directory / "serielist_bie_weekly.json").is_file()

        written = [path for path in root.rglob("*") if path.is_file()]
        assert all(API_KEY.encode() not in path.read_bytes() for path in written)

        with snapshot.inventory_path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        assert {row["metadata_snapshot_id"] for row in rows} == {snapshot.snapshot_id}
        manifest = json.loads(snapshot.manifest_path.read_text(encoding="utf-8"))
        assert manifest["scope"].startswith("source metadata only")
        assert manifest["review_status_counts"] == {"needs_review": 5}
        assert manifest["raw_snapshot"]["file_count"] == 5

        again = _snapshot(root)
        assert again.snapshot_id == snapshot.snapshot_id


def test_snapshot_requires_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EVDS_API_KEY", raising=False)
    calls: list[str] = []
    with tempfile.TemporaryDirectory() as directory:
        with pytest.raises(InventoryError, match="EVDS_API_KEY"):
            snapshot_evds_inventory(Path(directory), http_send=_fake_send(calls))
    assert calls == []


@pytest.mark.parametrize(
    ("frequency", "start", "end", "rows"),
    [
        ("daily", date(2021, 1, 1), date(2021, 12, 31), 365),
        ("business_daily", date(2026, 9, 14), date(2026, 9, 20), 5),
        ("weekly_friday", date(2021, 1, 1), date(2021, 1, 31), 5),
        ("weekly_wednesday", date(2021, 1, 1), date(2021, 1, 31), 4),
        ("semimonthly", date(2021, 1, 1), date(2021, 3, 31), 6),
        ("monthly", date(2021, 1, 1), date(2026, 6, 1), 66),
        ("quarterly", date(2021, 1, 1), date(2026, 6, 30), 22),
        ("semiannual", date(2021, 1, 1), date(2026, 12, 31), 12),
        ("yearly", date(2021, 1, 1), date(2026, 1, 1), 6),
        ("monthly", date(2022, 1, 1), date(2021, 1, 1), 0),
    ],
)
def test_expected_rows_counts_periods_per_frequency(frequency, start, end, rows) -> None:
    assert expected_rows(start, end, frequency) == rows


def test_dry_run_clips_coverage_batches_series_and_counts_cells() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        _snapshot(root)
        plan = build_dry_run_plan(
            root,
            window_start=date(2021, 1, 1),
            window_end=date(2026, 12, 31),
            max_series_per_request=1,
        )
        payload = json.loads(plan.path.read_text(encoding="utf-8"))

    assert payload["scope"] == "dry run; nothing is fetched"
    assert payload["excluded_series"]["ends_before_window"] == 1  # TP.M.B
    assert plan.series_in_window == 4
    # One series per request, one date chunk: one request per series in window.
    assert plan.request_count == 4
    cells = {code: request["expected_cells"] for request in payload["requests"] for code in request["series_codes"]}
    assert cells["TP.M.A"] == 66  # 2021-01..2026-06
    assert cells["TP.M.C"] == 28  # 2024-03..2026-06, clipped to own coverage
    assert cells["TP.D.A"] == (date(2026, 9, 22) - date(2021, 1, 1)).days + 1
    assert plan.expected_cells == sum(cells.values())
    assert payload["by_frequency"]["monthly"] == {"series": 3 - 1, "expected_cells": 94, "requests": 2}


def test_dry_run_groups_series_by_datagroup_and_splits_long_windows() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        _snapshot(root)
        plan = build_dry_run_plan(root, max_series_per_request=50, max_range_months=36)
        payload = json.loads(plan.path.read_text(encoding="utf-8"))
        again = build_dry_run_plan(root, max_series_per_request=50, max_range_months=36)

    monthly = [request for request in payload["requests"] if request["datagroup_code"] == "bie_monthly"]
    assert [request["start_date"] for request in monthly] == ["01-01-2021", "01-01-2024"]
    assert monthly[0]["series_codes"] == ["TP.M.A"]  # TP.M.C has no cells before 2024
    assert monthly[1]["series_codes"] == ["TP.M.A", "TP.M.C"]
    assert payload["date_chunks"] == 2
    assert again.plan_id == plan.plan_id


def test_dry_run_without_inventory_is_refused() -> None:
    with tempfile.TemporaryDirectory() as directory:
        with pytest.raises(InventoryError, match="önce snapshot"):
            build_dry_run_plan(Path(directory))
