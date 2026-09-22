from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs

import pytest

from peanottsmor.ingestion.bddk_classification import CLASSIFICATION_COLUMNS
from peanottsmor.ingestion.bddk_finturk_backfill import (
    build_finturk_plan,
    quarters,
    run_finturk_backfill,
)
from peanottsmor.ingestion.bddk_inventory import INVENTORY_COLUMNS
from peanottsmor.ingestion.bddk_weekly_backfill import (
    build_weekly_plan,
    expected_weeks,
    run_weekly_backfill,
    week_key,
)
from peanottsmor.ingestion.http import HttpResponse
from peanottsmor.normalization.silver_io import SILVER_OBSERVATIONS, read_table_rows

WEEKLY_PARTIES = "10001:Sektör|10003:Kalkınma ve yatırım"
FINTURK_PARTIES = "10001:SEKTÖR|10004:KATILIM"


def _row(**values: str) -> dict[str, str]:
    row = {column: "" for column in (*INVENTORY_COLUMNS, *CLASSIFICATION_COLUMNS)}
    row.update(
        {
            "item_role": "metric",
            "review_status": "reviewed",
            "measure_type": "stock",
            "cumulation": "none",
            "classification_revision": "fixture-v1",
        }
    )
    row.update(values)
    return row


def _write(root: Path, rows: list[dict[str, str]]) -> None:
    path = root / "data/catalog/bddk_source_classification.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys((*INVENTORY_COLUMNS, *CLASSIFICATION_COLUMNS)))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _weekly(inventory_id: str, code: str, table: str, name: str) -> dict[str, str]:
    return _row(
        inventory_id=inventory_id,
        source_family="weekly",
        table_code="1",
        table_name=table,
        item_code=code,
        item_name=name,
        unit="TRY_million",
        native_frequency="weekly",
        supported_parties=WEEKLY_PARTIES,
        available_value_columns="TP:TP|Toplam:Toplam",
    )


# ---------------------------------------------------------------- weekly


WEEKLY_ITEMS = {
    # code: (table, report name)
    "11": ("Krediler", "a) Konut"),
    "12": ("Menkul Değerler", "a) Kamu Borçlanma Senetleri"),
    "13": ("Menkul Değerler", "a) Kamu Borçlanma Senetleri"),  # same visible name
}
# 2021-01-08 .. 2021-01-29 plus a holiday week dated Thursday 2021-04-22.
WEEKLY_DATES = ["22.04.2021", "29.01.2021", "22.01.2021", "15.01.2021", "8.01.2021"]


def _weekly_html(codes: list[str], parties: list[str]) -> bytes:
    labels = {"10001": "Sektör", "10003": "Kalkınma ve Yatırım"}
    header = "<tr><th>Birim: Milyon TL</th>" + "".join(
        f"<th>{WEEKLY_ITEMS[code][0]} / {WEEKLY_ITEMS[code][1]}</th><th>&nbsp;&nbsp;</th>"
        for code in codes
    ) + "</tr>"
    columns = "<tr><th>&nbsp;&nbsp;</th>" + "<th>TP</th><th>TOPLAM</th>" * len(codes) + "</tr>"
    body = ""
    for party in parties:
        body += f"<tr><td>{labels[party]}</td></tr>"
        for index, day in enumerate(WEEKLY_DATES):
            cells = "".join(
                f"<td>{int(code) * 1000 + index}.{party[-1]},5</td><td>1.234,{index}</td>"
                for code in codes
            )
            body += f"<tr><td>{day}</td>{cells}</tr>"
    return (
        '<html><table id="TabloExcelGelismis2"><tr></tr>'
        f"{header}{columns}{body}</table></html>"
    ).encode("utf-8")


class FakeWeekly:
    def __init__(self, *, reorder: bool = False) -> None:
        self.calls: list[list[tuple[str, str]]] = []
        self.reorder = reorder

    def report(self, fields, *, timeout_seconds):
        self.calls.append(list(fields))
        codes = [value for key, value in fields if key == "Kalemler"]
        if self.reorder:
            codes = list(reversed(codes))
        parties = [value for key, value in fields if key == "Taraflar"]
        return _weekly_html(codes, parties)


def _weekly_setup(root: Path) -> None:
    _write(
        root,
        [
            _weekly("bddk.weekly.a", "11", "Krediler", "a) Konut"),
            _weekly("bddk.weekly.b", "12", "Menkul Değerler", "a) Kamu Borçlanma Senetleri"),
            _weekly(
                "bddk.weekly.c",
                "13",
                "Menkul Değerler",
                "3.0.9 - a) Kamu Borçlanma Senetleri (Sonlandırılma Tarihi= 10-09-2022 )",
            ),
        ],
    )


def test_week_key_maps_holiday_dates_to_their_friday() -> None:
    assert week_key("2021-04-22") == "2021-04-23"
    assert week_key("2021-04-23") == "2021-04-23"
    # 2021-01-01 is a Friday whose week began in 2020: not a full window week.
    assert "2021-01-01" not in expected_weeks("2021-01-01", "2021-01-31")
    assert len(expected_weeks("2021-01-01", "2021-01-31")) == 4


def test_weekly_plan_splits_items_the_report_would_name_alike(tmp_path: Path) -> None:
    _weekly_setup(tmp_path)
    plan = build_weekly_plan(tmp_path, window_start=date(2021, 1, 1), window_end=date(2021, 4, 30))
    batches = [[item.item_code for item in batch.items] for batch in plan.batches]
    assert sorted(map(sorted, batches)) == [["11", "12"], ["13"]]
    discontinued = next(item for batch in plan.batches for item in batch.items if item.item_code == "13")
    assert discontinued.label == "Menkul Değerler / a) Kamu Borçlanma Senetleri"


def test_weekly_backfill_writes_one_series_per_item_party_column(tmp_path: Path) -> None:
    _weekly_setup(tmp_path)
    plan = build_weekly_plan(tmp_path, window_start=date(2021, 1, 1), window_end=date(2021, 4, 30))
    client = FakeWeekly()
    _, report_path, results = run_weekly_backfill(tmp_path, plan=plan, client=client, calls_per_minute=6000)

    assert {item.status for item in results} == {"complete"}
    first = client.calls[0]
    assert [value for key, value in first if key == "Taraflar"] == ["10001", "10003"]
    assert [value for key, value in first if key == "kalemSutun"] == ["TP", "Toplam"]
    assert ("BaslangicTarihi", "1.01.2021 00:00:00") in first

    pair = next(item for item in results if item.item_count == 2)
    _, rows = read_table_rows(tmp_path / pair.silver_path / SILVER_OBSERVATIONS)
    assert pair.series_count == 2 * 2 * 2  # items x parties x columns
    series = {row["series_id"] for row in rows}
    assert "bddk.weekly.a.kalkinma_ve_yatirim.toplam" in series
    konut = [row for row in rows if row["series_id"] == "bddk.weekly.a.sektor.tp"]
    assert [row["period_end"] for row in konut][0] == "2021-04-22"  # holiday Thursday kept as published
    assert konut[1]["value"] == "110011.5"  # "11001.1,5": dot groups thousands, comma is decimal
    assert konut[1]["period_start"] == "2021-01-23"

    quality = json.loads((tmp_path / pair.silver_path / "quality.json").read_text("utf-8"))
    assert quality["status"] == "pass"
    # Feb-Mar weeks are absent from the fixture, so every series reports them.
    assert set(quality["series_missing_weeks"].values()) == {len(expected_weeks("2021-01-01", "2021-04-30")) - 5}

    report = json.loads(report_path.read_text("utf-8"))
    assert report["status_counts"] == {"complete": 2}

    again = FakeWeekly()
    _, _, repeated = run_weekly_backfill(tmp_path, plan=plan, client=again, calls_per_minute=6000)
    assert again.calls == [] and not any(item.fetched for item in repeated)


def test_weekly_response_in_another_order_is_quarantined(tmp_path: Path) -> None:
    _weekly_setup(tmp_path)
    plan = build_weekly_plan(tmp_path, window_start=date(2021, 1, 1), window_end=date(2021, 4, 30))
    _, _, results = run_weekly_backfill(
        tmp_path, plan=plan, client=FakeWeekly(reorder=True), calls_per_minute=6000
    )
    pair = next(item for item in results if item.item_count == 2)
    assert pair.status == "quarantined"
    assert "uyuşmuyor" in pair.error
    assert not (tmp_path / "data/normalized/bddk/weekly_backfill" / pair.ingest_id).exists()


def test_weekly_cumulative_item_is_refused(tmp_path: Path) -> None:
    row = _weekly("bddk.weekly.a", "11", "Krediler", "a) Konut")
    row["cumulation"] = "year_to_date"
    _write(tmp_path, [row])
    from peanottsmor.ingestion.bddk_monthly_backfill import BackfillError

    with pytest.raises(BackfillError, match="decumulation"):
        build_weekly_plan(tmp_path)


# ---------------------------------------------------------------- FinTürk


def _finturk(inventory_id: str, code: str, unit: str = "TRY_thousand") -> dict[str, str]:
    return _row(
        inventory_id=inventory_id,
        source_family="finturk",
        table_code="1",
        table_name="Krediler (Bin TL)",
        item_code=code,
        item_name=code,
        unit=unit,
        native_frequency="quarterly",
        supported_parties=FINTURK_PARTIES,
    )


def _finturk_response(table: str, period: str, *, wrong_period: bool = False) -> bytes:
    year, month = (int(part) for part in period.split("-"))
    if wrong_period:
        month = 12 if month != 12 else 9
    # Value columns deliberately after the keys and in a different order than
    # the inventory lists them: binding must go by colModels name.
    models = ["EftKodu", "Yil", "Ay", "Sehir", "Grup", "NakdiKrediler", "ToplamNakdiKrediler"]
    rows = []
    for party, label in (("10001", "SEKTÖR"), ("10004", "KATILIM")):
        for city_index, city in enumerate(("ADANA", "İSTANBUL")):
            base = int(party[-1]) * 100 + city_index * 10 + month
            rows.append({"cell": [int(party), year, month, city, label, base, base + 1]})
    return json.dumps(
        {
            "success": True,
            "Json": {
                "colNames": models,
                "colModels": [{"name": name} for name in models],
                "data": {"rows": rows},
            },
        },
        ensure_ascii=False,
    ).encode()


def _finturk_setup(root: Path) -> None:
    _write(
        root,
        [
            _finturk("bddk.finturk.toplam", "ToplamNakdiKrediler"),
            _finturk("bddk.finturk.nakdi", "NakdiKrediler"),
        ],
    )


def test_quarters_follow_finturk_spelling() -> None:
    assert quarters(date(2021, 1, 1), date(2021, 12, 31)) == ("2021-3", "2021-6", "2021-9", "2021-12")
    assert len(quarters(date(2021, 1, 1), date(2026, 6, 30))) == 22


def test_finturk_backfill_keeps_the_province_panel(tmp_path: Path) -> None:
    _finturk_setup(tmp_path)
    plan = build_finturk_plan(tmp_path, window_start=date(2021, 1, 1), window_end=date(2021, 6, 30))
    calls: list[dict[str, list[str]]] = []

    def fake_send(request, *, timeout_seconds):
        form = parse_qs(request.data.decode("utf-8"))
        calls.append(form)
        return HttpResponse(
            _finturk_response(form["tabloNo"][0], form["donem"][0]), 200, "application/json", request.full_url
        )

    _, report_path, results = run_finturk_backfill(
        tmp_path, plan=plan, http_send=fake_send, calls_per_minute=6000
    )
    assert [item.status for item in results] == ["complete"]
    assert len(calls) == 2  # one table x two quarters
    assert calls[0]["tarafList[0]"] == ["10001"] and calls[0]["tarafList[1]"] == ["10004"]
    assert calls[0]["sehirList[0]"] == ["HEPSİ"]

    table = results[0]
    assert table.series_count == 2 * 2  # items x parties
    columns, rows = read_table_rows(tmp_path / table.silver_path / SILVER_OBSERVATIONS)
    assert columns[-1] == "dim_city"
    assert table.row_count == len(rows) == 2 * 2 * 2 * 2  # items x parties x cities x quarters
    istanbul = [
        row for row in rows
        if row["series_id"] == "bddk.finturk.toplam.katilim" and row["dim_city"] == "İSTANBUL"
    ]
    assert [(row["period_start"], row["period_end"], row["value"]) for row in istanbul] == [
        ("2021-01-01", "2021-03-31", "414.0"),
        ("2021-04-01", "2021-06-30", "417.0"),
    ]
    quality = json.loads((tmp_path / table.silver_path / "quality.json").read_text("utf-8"))
    assert quality["status"] == "pass" and quality["cities_per_quarter"] == {"2021-3": 2, "2021-6": 2}

    again_calls: list[object] = []
    _, _, repeated = run_finturk_backfill(
        tmp_path, plan=plan, http_send=lambda *a, **k: again_calls.append(a), calls_per_minute=6000
    )
    assert again_calls == [] and repeated[0].fetched_now == 0
    assert json.loads(report_path.read_text("utf-8"))["silver_series"] == 4


def test_finturk_rows_from_another_quarter_are_quarantined(tmp_path: Path) -> None:
    _finturk_setup(tmp_path)
    plan = build_finturk_plan(tmp_path, window_start=date(2021, 1, 1), window_end=date(2021, 3, 31))

    def fake_send(request, *, timeout_seconds):
        form = parse_qs(request.data.decode("utf-8"))
        return HttpResponse(
            _finturk_response(form["tabloNo"][0], form["donem"][0], wrong_period=True),
            200, "application/json", request.full_url,
        )

    _, _, results = run_finturk_backfill(tmp_path, plan=plan, http_send=fake_send, calls_per_minute=6000)
    assert results[0].status == "quarantined"
    assert "istenen dönemde değil" in results[0].error
