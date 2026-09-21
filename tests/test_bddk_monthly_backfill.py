from __future__ import annotations

import csv
import json
from pathlib import Path
from urllib.parse import parse_qs

from peanottsmor.ingestion.bddk_classification import CLASSIFICATION_COLUMNS
from peanottsmor.ingestion.bddk_inventory import INVENTORY_COLUMNS
from peanottsmor.ingestion.bddk_monthly_backfill import (
    build_monthly_backfill_plan,
    run_monthly_backfill,
)
from peanottsmor.ingestion.http import HttpResponse
from peanottsmor.normalization.silver_io import read_table_rows


PARTIES = "10001:Sektör|10002:Mevduat"


def _classification_row(
    inventory_id: str,
    item_code: str,
    item_name: str,
    *,
    measure_type: str = "stock",
    cumulation: str = "none",
    reset_frequency: str = "none",
    review_status: str = "reviewed",
) -> dict[str, str]:
    row = {column: "" for column in (*INVENTORY_COLUMNS, *CLASSIFICATION_COLUMNS)}
    row.update(
        {
            "inventory_id": inventory_id,
            "source_family": "monthly",
            "table_code": "fixture",
            "table_name": "Fixture Table",
            "item_code": item_code,
            "item_name": item_name,
            "item_role": "metric",
            "native_frequency": "monthly",
            "unit": "TRY_million",
            "measure_type": measure_type,
            "cumulation": cumulation,
            "reset_frequency": reset_frequency,
            "requires_prior_period": "false",
            "review_status": review_status,
            "source_url": "https://www.bddk.org.tr/BultenAylik/tr/Home/Gelismis",
            "classification_revision": "fixture-v1",
            "supported_parties": PARTIES,
        }
    )
    return row


def _write_classification(root: Path, rows: list[dict[str, str]]) -> None:
    path = root / "data/catalog/bddk_source_classification.csv"
    path.parent.mkdir(parents=True)
    fields = list(dict.fromkeys((*INVENTORY_COLUMNS, *CLASSIFICATION_COLUMNS)))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _payload(rows: list[list[object]], columns: list[str], parties=("Sektör", "Mevduat")) -> bytes:
    """Rows repeat once per party, as BDDK returns them for `taraf[]`.

    A row whose first element is a string names its own party instead.
    """

    cells = []
    for row in rows:
        if isinstance(row[0], str):
            cells.append(list(row))
        else:
            cells.extend([party, *row] for party in parties)
    return json.dumps(
        {
            "success": True,
            "Json": {
                "colNames": ["Banka", "Yıl", "Ay", *columns, "Sira"],
                "data": {
                    "rows": [
                        {"cell": [*cell, index]} for index, cell in enumerate(cells, 1)
                    ]
                },
            },
        },
        ensure_ascii=False,
    ).encode()


def test_plan_excludes_needs_review_and_non_monthly_rows(tmp_path: Path) -> None:
    rows = [
        _classification_row("bddk.monthly.stock", "100", "Stock"),
        _classification_row("bddk.monthly.held", "101", "Held", review_status="needs_review"),
    ]
    weekly = _classification_row("bddk.weekly.stock", "102", "Weekly")
    weekly["source_family"] = "weekly"
    rows.append(weekly)
    _write_classification(tmp_path, rows)

    plan = build_monthly_backfill_plan(
        tmp_path, fetch_start="2020-12", output_start="2021-01", output_end="2021-02"
    )
    assert [item.inventory_id for item in plan.items] == ["bddk.monthly.stock"]


def test_backfill_merges_code_eras_decumulates_and_is_resumable(tmp_path: Path) -> None:
    _write_classification(
        tmp_path,
        [
            _classification_row("bddk.monthly.stock", "100,99", "Stock"),
            _classification_row(
                "bddk.monthly.flow",
                "200",
                "Flow",
                measure_type="flow",
                cumulation="year_to_date",
                reset_frequency="yearly",
            ),
        ],
    )
    calls: list[str] = []

    def fake_send(request, *, timeout_seconds):
        form = parse_qs(request.data.decode("ascii"))
        assert form["taraf[]"] == ["10001", "10002"]
        code = form["kalemSutun"][0]
        calls.append(code)
        if code == "100":
            content = _payload([[2021, 2, 21, 121]], ["TP", "Toplam"])
        elif code == "99":
            content = _payload(
                [[2020, 12, 9, 90], [2021, 1, 10, 100], [2021, 2, 999, 999]],
                ["TP", "Toplam"],
            )
        elif code == "200":
            content = _payload(
                [[2020, 12, 900], [2021, 1, 100], [2021, 2, 250]],
                ["Toplam"],
            )
        else:  # pragma: no cover
            raise AssertionError(code)
        return HttpResponse(content, 200, "application/json", request.full_url)

    first = run_monthly_backfill(
        tmp_path,
        fetch_start="2020-12",
        output_start="2021-01",
        output_end="2021-02",
        workers=2,
        register_catalog=False,
        http_send=fake_send,
    )
    assert sorted(calls) == ["100", "200", "99"]
    assert {item.status for item in first.item_results} == {"ready"}
    # (stock: TP, Toplam) + (flow: Toplam), each for Sektör and Mevduat.
    assert sum(len(item.registrations) for item in first.item_results) == 6

    stock_total = next(
        registration
        for item in first.item_results
        for registration in item.registrations
        if registration.series_id == "bddk.monthly.stock.sektor.toplam"
    )
    _, stock_rows = read_table_rows(tmp_path / stock_total.observations_relative_path)
    assert [float(row["value"]) for row in stock_rows] == [100.0, 121.0]

    flow = next(
        registration
        for item in first.item_results
        for registration in item.registrations
        if registration.series_id == "bddk.monthly.flow.sektor.toplam"
    )
    _, flow_rows = read_table_rows(tmp_path / flow.observations_relative_path)
    assert [(row["reported_value"], row["value"]) for row in flow_rows] == [
        ("100.0", "100.0"),
        ("250.0", "150.0"),
    ]

    calls.clear()
    repeated = run_monthly_backfill(
        tmp_path,
        fetch_start="2020-12",
        output_start="2021-01",
        output_end="2021-02",
        workers=2,
        register_catalog=False,
        http_send=fake_send,
    )
    assert calls == []
    assert repeated.plan.plan_id == first.plan.plan_id


def test_incomplete_coverage_is_materialized_but_not_catalog_eligible(tmp_path: Path) -> None:
    _write_classification(
        tmp_path,
        [_classification_row("bddk.monthly.short", "300", "Short")],
    )

    def fake_send(request, *, timeout_seconds):
        content = _payload([[2021, 2, 12]], ["Toplam"])
        return HttpResponse(content, 200, "application/json", request.full_url)

    result = run_monthly_backfill(
        tmp_path,
        output_start="2021-01",
        output_end="2021-02",
        workers=1,
        register_catalog=False,
        http_send=fake_send,
    )
    item = result.item_results[0]
    assert item.status == "partial"
    assert item.registrations == ()
    quality_files = list((tmp_path / "data/normalized/bddk/monthly_backfill").rglob("quality.json"))
    assert len(quality_files) == 2  # one per party
    quality = json.loads(quality_files[0].read_text(encoding="utf-8"))
    assert quality["status"] == "insufficient_coverage"
    assert quality["missing_periods"] == ["2021-01"]


def test_parties_are_separate_series_with_their_own_coverage(tmp_path: Path) -> None:
    _write_classification(
        tmp_path,
        [_classification_row("bddk.monthly.stock", "100,99", "Stock")],
    )
    # Code 100 has Sektör for both months but Mevduat only for 2021-02, so the
    # older code 99 must still be fetched to fill Mevduat's 2021-01.
    responses = {
        "100": _payload(
            [["Sektör", 2021, 1, 50], ["Sektör", 2021, 2, 60], ["Mevduat", 2021, 2, 40]],
            ["Toplam"],
        ),
        "99": _payload([["Mevduat", 2021, 1, 30], ["Mevduat", 2021, 2, 999]], ["Toplam"]),
    }
    calls: list[str] = []

    def fake_send(request, *, timeout_seconds):
        code = parse_qs(request.data.decode("ascii"))["kalemSutun"][0]
        calls.append(code)
        return HttpResponse(responses[code], 200, "application/json", request.full_url)

    result = run_monthly_backfill(
        tmp_path,
        fetch_start="2020-12",
        output_start="2021-01",
        output_end="2021-02",
        workers=1,
        register_catalog=False,
        http_send=fake_send,
    )
    assert calls == ["100", "99"]
    item = result.item_results[0]
    assert item.status == "ready"
    assert sorted(item.silver_series_ids) == [
        "bddk.monthly.stock.mevduat.toplam",
        "bddk.monthly.stock.sektor.toplam",
    ]
    by_id = {registration.series_id: registration for registration in item.registrations}
    _, sector = read_table_rows(tmp_path / by_id["bddk.monthly.stock.sektor.toplam"].observations_relative_path)
    _, deposit = read_table_rows(tmp_path / by_id["bddk.monthly.stock.mevduat.toplam"].observations_relative_path)
    assert [float(row["value"]) for row in sector] == [50.0, 60.0]
    # The newer code era wins where both publish a month.
    assert [float(row["value"]) for row in deposit] == [30.0, 40.0]
    assert "Mevduat" in by_id["bddk.monthly.stock.mevduat.toplam"].series_name


def test_a_party_the_source_never_publishes_is_skipped_not_failed(tmp_path: Path) -> None:
    _write_classification(tmp_path, [_classification_row("bddk.monthly.stock", "100", "Stock")])

    def fake_send(request, *, timeout_seconds):
        content = _payload([[2021, 1, 5], [2021, 2, 6]], ["Toplam"], parties=("Sektör",))
        return HttpResponse(content, 200, "application/json", request.full_url)

    result = run_monthly_backfill(
        tmp_path,
        output_start="2021-01",
        output_end="2021-02",
        workers=1,
        register_catalog=False,
        http_send=fake_send,
    )
    item = result.item_results[0]
    assert item.status == "ready"
    assert item.silver_series_ids == ("bddk.monthly.stock.sektor.toplam",)


def test_reviewed_item_without_parties_is_refused(tmp_path: Path) -> None:
    row = _classification_row("bddk.monthly.stock", "100", "Stock")
    row["supported_parties"] = ""
    _write_classification(tmp_path, [row])
    import pytest

    from peanottsmor.ingestion.bddk_monthly_backfill import BackfillError

    with pytest.raises(BackfillError, match="no supported parties"):
        build_monthly_backfill_plan(tmp_path)
