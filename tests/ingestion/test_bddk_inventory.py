from __future__ import annotations

import csv
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from peanottsmor.ingestion.bddk_inventory import (
    build_inventory,
    parse_finturk_landing,
    parse_finturk_schema,
    parse_monthly_columns,
    parse_monthly_landing,
    parse_weekly_landing,
    snapshot_bddk_inventory,
)
from peanottsmor.ingestion.http import HttpResponse


MONTHLY_HTML = """
<select id="ddlTabloKalem" name="TabloKalemSelectListModel.TypeId">
  <optgroup label="Krediler">
    <option value="1534">Krediler-Konut Kredileri</option>
  </optgroup>
</select>
<select id="ddlTaraf"><option value="10001">Sektör</option></select>
<select id="ddlParaBirimi"><option value="TL">TL</option></select>
<select id="ddlPeriyot"><option value="1">1 Aylık</option></select>
""".encode()

MONTHLY_COLUMNS = json.dumps(
    [
        {
            "id": "1534",
            "text": "Krediler - Konut Kredileri",
            "items": [
                {"id": "1534?Tp", "text": "TP"},
                {"id": "1534?Yp", "text": "YP"},
                {"id": "1534?Toplam", "text": "Toplam"},
            ],
        }
    ],
    ensure_ascii=False,
).encode()

WEEKLY_HTML = """
<div id="Kalemler-289" class="Kalemler">
  <h4>Krediler Tablosuna Ait Kalemler</h4>
  <table><tr><td id="Kalem-5690" onclick="KalemToggle(5690, 'a) Konut')">
    <span class="text">a) Konut</span>
  </td></tr></table>
</div>
<div id="divFavorites">
  <table><tr><td id="Taraf-10001"><span class="text">Sektör</span></td></tr></table>
</div>
<select id="CokluPara"><option value="TL">TL</option></select>
<select id="kalemSutunSec"><option value="Toplam">Toplam</option></select>
""".encode()

FINTURK_HTML = """
<select id="ddlTablo"><option value="1">Krediler (Bin TL)</option></select>
<select id="ddlDonem"><option value="2026-6">2026-6</option></select>
<select id="ddlTaraf"><option value="10001">SEKTÖR</option></select>
<select id="ddlSehir"><option value="HEPSİ">HEPSİ</option></select>
""".encode()

FINTURK_SCHEMA = json.dumps(
    {
        "Json": {
            "colNames": ["Yıl", "Şehir", "Toplam Nakdi Krediler"],
            "colModels": [
                {"name": "Yil"},
                {"name": "Sehir"},
                {"name": "ToplamNakdiKrediler", "formatter": "integer"},
            ],
            "data": {"rows": []},
        }
    },
    ensure_ascii=False,
).encode()


def test_source_specific_parsers_keep_ids_hierarchy_and_columns() -> None:
    monthly = parse_monthly_landing(MONTHLY_HTML)
    assert monthly["items"][0].value == "1534"
    assert monthly["items"][0].group == "Krediler"
    assert parse_monthly_columns(MONTHLY_COLUMNS)["1534"] == (
        "TP",
        "YP",
        "Toplam",
    )

    weekly = parse_weekly_landing(WEEKLY_HTML)
    assert weekly["tables"] == [
        {
            "code": "289",
            "name": "Krediler",
            "items": [{"code": "5690", "name": "a) Konut"}],
        }
    ]
    assert weekly["parties"] == [{"code": "10001", "name": "Sektör"}]

    finturk = parse_finturk_landing(FINTURK_HTML)
    assert finturk["tables"][0].value == "1"
    schema = parse_finturk_schema(FINTURK_SCHEMA)
    assert schema[-1]["code"] == "ToplamNakdiKrediler"


def test_discovered_metrics_remain_needs_review() -> None:
    rows = build_inventory(
        monthly=parse_monthly_landing(MONTHLY_HTML),
        monthly_columns=parse_monthly_columns(MONTHLY_COLUMNS),
        weekly=parse_weekly_landing(WEEKLY_HTML),
        finturk=parse_finturk_landing(FINTURK_HTML),
        finturk_schemas={"1": parse_finturk_schema(FINTURK_SCHEMA)},
    )
    metrics = [row for row in rows if row.item_role == "metric"]
    assert metrics
    assert all(row.measure_type == "unknown" for row in metrics)
    assert all(row.cumulation == "unknown" for row in metrics)
    assert all(row.review_status == "needs_review" for row in metrics)
    dimensions = [row for row in rows if row.item_role == "dimension"]
    assert {row.item_code for row in dimensions} == {"Yil", "Sehir"}
    assert all(row.review_status == "not_applicable" for row in dimensions)


def test_snapshot_preserves_raw_metadata_and_emits_machine_readable_inventory() -> None:
    def fake_send(request, *, timeout_seconds):
        url = request.full_url
        if "KalemSutunGetir" in url:
            content = MONTHLY_COLUMNS
            content_type = "application/json"
        elif "BultenAylik" in url:
            content = MONTHLY_HTML
            content_type = "text/html"
        elif "BultenHaftalik" in url:
            content = WEEKLY_HTML
            content_type = "text/html"
        elif "VeriGetir" in url:
            content = FINTURK_SCHEMA
            content_type = "application/json"
        elif "BultenFinturk" in url:
            content = FINTURK_HTML
            content_type = "text/html"
        else:  # pragma: no cover - a new endpoint must be made explicit.
            raise AssertionError(url)
        return HttpResponse(content, 200, content_type, url)

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        snapshot = snapshot_bddk_inventory(
            root,
            workers=2,
            http_send=fake_send,
            generated_at=datetime(2026, 9, 21, tzinfo=timezone.utc),
        )
        assert snapshot.row_count == 5
        assert snapshot.family_counts == {"monthly": 1, "weekly": 1, "finturk": 3}
        assert (snapshot.raw_directory / "monthly.html").read_bytes() == MONTHLY_HTML
        assert (snapshot.raw_directory / "weekly.html").read_bytes() == WEEKLY_HTML

        with snapshot.inventory_path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        assert len(rows) == 5
        assert {row["metadata_snapshot_id"] for row in rows} == {snapshot.snapshot_id}
        metric = next(row for row in rows if row["item_code"] == "1534")
        assert metric["available_value_columns"] == "TP|YP|Toplam"
        assert metric["review_status"] == "needs_review"

        manifest = json.loads(snapshot.manifest_path.read_text(encoding="utf-8"))
        assert manifest["scope"].startswith("source metadata only")
        assert manifest["source_controls"]["finturk"]["latest_schema_probe_period"] == "2026-6"
        assert manifest["inventory"]["sha256"]

