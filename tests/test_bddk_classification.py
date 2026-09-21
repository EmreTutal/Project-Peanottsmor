from __future__ import annotations

import csv
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs

from peanottsmor.ingestion.bddk_classification import (
    apply_classification,
    classify_bddk_inventory,
    classify_row,
    evaluate_boundary_probe,
    load_rules,
    parse_monthly_probe,
)
from peanottsmor.ingestion.bddk_inventory import INVENTORY_COLUMNS
from peanottsmor.ingestion.http import HttpResponse


ROOT = Path(__file__).resolve().parents[1]
RULES = load_rules(ROOT / "config/catalog/bddk_semantic_rules.v1.json")


def _row(
    inventory_id: str,
    family: str,
    table_code: str,
    table_name: str,
    item_code: str,
    item_name: str,
    *,
    item_role: str = "metric",
) -> dict[str, str]:
    return {
        "inventory_id": inventory_id,
        "source_family": family,
        "table_code": table_code,
        "table_name": table_name,
        "item_code": item_code,
        "item_name": item_name,
        "item_role": item_role,
        "native_frequency": {"monthly": "monthly", "weekly": "weekly", "finturk": "quarterly"}[family],
        "unit": "unknown",
        "supported_parties": "10001:Sektör",
        "supported_currencies": "TL",
        "available_value_columns": "Toplam",
        "measure_type": "unknown" if item_role == "metric" else "not_applicable",
        "cumulation": "unknown" if item_role == "metric" else "not_applicable",
        "reset_frequency": "unknown" if item_role == "metric" else "not_applicable",
        "requires_prior_period": "unknown" if item_role == "metric" else "false",
        "review_status": "needs_review" if item_role == "metric" else "not_applicable",
        "source_url": "https://example.invalid",
        "metadata_snapshot_id": "fixture",
        "notes": "",
    }


def _probe(values: dict[str, float]) -> bytes:
    rows = []
    for period, value in values.items():
        year, month = period.split("-")
        rows.append({"cell": ["Sektör", int(year), int(month), value, 1]})
    return json.dumps(
        {
            "success": True,
            "Json": {
                "colNames": ["Banka", "Yıl", "Ay", "Toplam", "Sira"],
                "data": {"rows": rows},
            },
        },
        ensure_ascii=False,
    ).encode()


YTD_PROBE = _probe(
    {
        "2024-12": 1200,
        "2025-01": 80,
        "2025-02": 190,
        "2025-12": 1500,
        "2026-01": 100,
        "2026-02": 230,
    }
)


def test_rules_separate_ytd_stock_ratio_and_item_level_ratio() -> None:
    ytd = classify_row(_row("ytd", "monthly", "Kar Zarar", "Kar Zarar", "194,148", "Dönem Net Karı"), RULES)
    stock = classify_row(_row("stock", "monthly", "Krediler", "Krediler", "1534", "Konut Kredileri"), RULES)
    ratio = classify_row(_row("ratio", "monthly", "Rasyolar", "Rasyolar", "571", "Risk / Aktif (%)"), RULES)
    mixed_ratio = classify_row(
        _row("capital_ratio", "monthly", "Sermaye Yeterliliği", "Sermaye Yeterliliği", "1618", "Sermaye Yeterliliği Standart Rasyosu (Yüzde)"),
        RULES,
    )
    assert (ytd.measure_type, ytd.cumulation, ytd.review_status) == ("flow", "year_to_date", "needs_review")
    assert (stock.measure_type, stock.cumulation, stock.review_status) == ("stock", "none", "reviewed")
    assert (ratio.measure_type, ratio.cumulation) == ("ratio", "none")
    assert mixed_ratio.measure_type == "ratio"

    duration = classify_row(
        _row("duration", "monthly", "Rasyolar", "Rasyolar", "553", "Ağırlıklı Ortalama Vade (Gün)"),
        RULES,
    )
    sectoral = classify_row(
        _row("sectoral", "monthly", "Sektörel Kredi Dağılımı", "Sektörel Kredi Dağılımı", "1", "Enerji"),
        RULES,
    )
    assert duration.unit == "day"
    assert sectoral.unit == "TRY_thousand"


def test_finturk_mixed_table_is_classified_per_item() -> None:
    branch = classify_row(_row("branch", "finturk", "6", "Şubeler", "SubeSayisi", "Yurtiçi Şube Sayısı"), RULES)
    per_capita = classify_row(_row("pc", "finturk", "6", "Şubeler", "KisiBasiNakdiKredi", "Kişi Başı Nakdi Kredi"), RULES)
    assert (branch.measure_type, branch.unit) == ("stock", "count")
    assert (per_capita.measure_type, per_capita.unit) == ("ratio", "TRY_per_person")


def test_boundary_probe_requires_both_year_transitions() -> None:
    observations = parse_monthly_probe(YTD_PROBE)
    status, evidence = evaluate_boundary_probe(observations, max_ratio=0.5, required_transitions=2)
    assert status == "supports_yearly_reset"
    assert len(json.loads(evidence)) == 2

    no_reset = parse_monthly_probe(
        _probe(
            {
                "2024-12": 1000,
                "2025-01": 1010,
                "2025-02": 1020,
                "2025-12": 1200,
                "2026-01": 1210,
                "2026-02": 1220,
            }
        )
    )
    status, _ = evaluate_boundary_probe(no_reset, max_ratio=0.5, required_transitions=2)
    assert status == "does_not_support_yearly_reset"


def test_ytd_is_reviewed_only_when_probe_supports_two_resets() -> None:
    row = _row("ytd", "monthly", "Kar Zarar", "Kar Zarar", "194,148", "Dönem Net Karı")
    reviewed = apply_classification([row], RULES, {"ytd": YTD_PROBE})[0]
    assert reviewed["review_status"] == "reviewed"
    assert reviewed["cumulation"] == "year_to_date"
    assert reviewed["reset_frequency"] == "yearly"
    assert reviewed["probe_status"] == "supports_yearly_reset"

    held_back = apply_classification([row], RULES, {})[0]
    assert held_back["review_status"] == "needs_review"
    assert "insufficient" not in held_back["notes"]
    assert held_back["probe_status"] == "not_applicable"


def test_snapshot_writes_classification_and_keeps_dimensions_not_applicable() -> None:
    rows = [
        _row("ytd", "monthly", "Kar Zarar", "Kar Zarar", "194,148", "Dönem Net Karı"),
        _row("stock", "weekly", "289", "Krediler", "5690", "Konut"),
        _row("dimension", "finturk", "1", "Krediler", "Yil", "Yıl", item_role="dimension"),
    ]

    def fake_send(request, *, timeout_seconds):
        form = parse_qs(request.data.decode("ascii"))
        assert form["kalemSutun"] == ["194"]
        return HttpResponse(YTD_PROBE, 200, "application/json", request.full_url)

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "config/catalog").mkdir(parents=True)
        (root / "data/catalog").mkdir(parents=True)
        (root / "config/catalog/bddk_semantic_rules.v1.json").write_bytes(
            (ROOT / "config/catalog/bddk_semantic_rules.v1.json").read_bytes()
        )
        with (root / "data/catalog/bddk_source_inventory.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=INVENTORY_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)

        result = classify_bddk_inventory(
            root,
            workers=1,
            http_send=fake_send,
            generated_at=datetime(2026, 9, 21, tzinfo=timezone.utc),
        )
        assert result.row_count == 3
        assert result.review_status_counts == {"not_applicable": 1, "reviewed": 2}
        with result.output_path.open(encoding="utf-8", newline="") as handle:
            classified = {row["inventory_id"]: row for row in csv.DictReader(handle)}
        assert classified["ytd"]["cumulation"] == "year_to_date"
        assert classified["stock"]["measure_type"] == "stock"
        assert classified["dimension"]["probe_status"] == "not_applicable"
        raw_probe = result.raw_directory / "monthly_boundary_probes.json"
        assert raw_probe.is_file()

        def must_not_fetch(request, *, timeout_seconds):  # pragma: no cover - failure helper
            raise AssertionError("reuse must not call the network")

        reused = classify_bddk_inventory(
            root,
            workers=1,
            http_send=must_not_fetch,
            raw_probe_path=raw_probe,
            generated_at=datetime(2026, 9, 21, tzinfo=timezone.utc),
        )
        assert reused.review_status_counts == result.review_status_counts
