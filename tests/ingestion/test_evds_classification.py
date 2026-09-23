"""EVDS classification derives measure_type/cumulation/aggregation_rule from
TCMB's own `default_aggregation` + `unit`, never guesses, and never lets a
rule-file decision out-vote `config/policy/frequency.v1.json`.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from peanottsmor.ingestion.evds_classification import (
    ClassificationError,
    classify_evds_inventory,
    fold_unit,
    load_rules,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
RULES_PATH = REPO_ROOT / "config" / "catalog" / "evds_semantic_rules.v1.json"

INVENTORY_HEADER = (
    "inventory_id", "series_code", "series_name", "series_name_eng",
    "datagroup_code", "datagroup_name", "category_id", "category_path",
    "category_path_eng", "native_frequency", "catalog_frequency",
    "source_frequency_code", "source_frequency_label", "unit", "unit_eng",
    "default_aggregation", "datasource", "parent_series_code", "series_level",
    "coverage_start", "coverage_end", "datagroup_last_updated", "measure_type",
    "cumulation", "reset_frequency", "requires_prior_period", "review_status",
    "metadata_link", "metadata_snapshot_id", "notes",
)


def _row(
    inventory_id: str,
    *,
    series_name: str = "Test Serisi",
    unit: str = "Bin TL",
    default_aggregation: str = "last",
    native_frequency: str = "monthly",
    category_path: str = "PARASAL VE FİNANSAL İSTATİSTİKLER",
) -> dict[str, str]:
    row = {name: "" for name in INVENTORY_HEADER}
    row.update(
        {
            "inventory_id": inventory_id,
            "series_code": inventory_id.split(".")[-1],
            "series_name": series_name,
            "unit": unit,
            "default_aggregation": default_aggregation,
            "native_frequency": native_frequency,
            "catalog_frequency": native_frequency,
            "category_path": category_path,
            "measure_type": "unknown",
            "cumulation": "unknown",
            "reset_frequency": "unknown",
            "requires_prior_period": "unknown",
            "review_status": "needs_review",
        }
    )
    return row


def _write_inventory(root: Path, rows: list[dict[str, str]]) -> None:
    path = root / "data" / "catalog" / "evds_source_inventory.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(INVENTORY_HEADER))
        writer.writeheader()
        writer.writerows(rows)


def _write_rules(root: Path) -> None:
    path = root / "config" / "catalog" / "evds_semantic_rules.v1.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(RULES_PATH.read_bytes())


def _write_policy(root: Path) -> None:
    path = root / "config" / "policy" / "frequency.v1.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((REPO_ROOT / "config" / "policy" / "frequency.v1.json").read_bytes())


def _classify(tmp_path: Path, rows: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    _write_inventory(tmp_path, rows)
    _write_rules(tmp_path)
    _write_policy(tmp_path)
    snapshot = classify_evds_inventory(tmp_path)
    with snapshot.output_path.open("r", encoding="utf-8", newline="") as handle:
        return {row["inventory_id"]: row for row in csv.DictReader(handle)}


def test_the_real_rules_file_loads(tmp_path: Path) -> None:
    rules = load_rules(RULES_PATH)
    assert rules["classification_revision"]


def test_fold_unit_matches_turkish_dotted_i_correctly() -> None:
    assert fold_unit("İşlem") == "işlem"
    assert fold_unit("Yüzde") == "yüzde"
    assert fold_unit("TL/ABD Doları") == "tl/abd doları"


def test_last_currency_becomes_a_reviewed_stock(tmp_path: Path) -> None:
    rows = [_row("evds.TP.X1", unit="Bin TL", default_aggregation="last")]
    result = _classify(tmp_path, rows)
    row = result["evds.TP.X1"]
    assert row["measure_type"] == "stock"
    assert row["cumulation"] == "none"
    assert row["aggregation_rule"] == "last_observation"
    assert row["review_status"] == "reviewed"
    assert row["policy_check"] == "passed"


def test_sum_currency_becomes_a_reviewed_flow(tmp_path: Path) -> None:
    rows = [_row("evds.TP.X2", unit="Milyon ABD Doları", default_aggregation="sum")]
    result = _classify(tmp_path, rows)
    row = result["evds.TP.X2"]
    assert row["measure_type"] == "flow"
    assert row["aggregation_rule"] == "sum"
    assert row["review_status"] == "reviewed"


def test_percent_becomes_a_reviewed_rate_regardless_of_aggregation(tmp_path: Path) -> None:
    for aggregation in ("last", "avg"):
        rows = [_row(f"evds.TP.PCT.{aggregation}", unit="Yüzde", default_aggregation=aggregation)]
        result = _classify(tmp_path, rows)
        row = result[f"evds.TP.PCT.{aggregation}"]
        assert row["measure_type"] == "rate"
        assert row["review_status"] == "reviewed"


def test_year_equals_100_unit_is_a_reviewed_index(tmp_path: Path) -> None:
    rows = [_row("evds.TP.IDX", unit="2021=100", default_aggregation="avg")]
    result = _classify(tmp_path, rows)
    row = result["evds.TP.IDX"]
    assert row["measure_type"] == "index"
    assert row["review_status"] == "reviewed"
    assert row["semantic_rule_id"] == "evds.index_rebased"


def test_empty_unit_is_needs_review_never_guessed(tmp_path: Path) -> None:
    rows = [_row("evds.TP.EMPTY", unit="", default_aggregation="last")]
    result = _classify(tmp_path, rows)
    row = result["evds.TP.EMPTY"]
    assert row["measure_type"] == "unknown"
    assert row["review_status"] == "needs_review"
    assert row["semantic_rule_id"] == "evds.unit_unpublished"
    assert row["policy_check"] == "not_applicable"


def test_min_max_aggregation_has_no_method_and_is_needs_review(tmp_path: Path) -> None:
    for aggregation in ("min", "max"):
        rows = [_row(f"evds.TP.MM.{aggregation}", unit="Bin TL", default_aggregation=aggregation)]
        result = _classify(tmp_path, rows)
        row = result[f"evds.TP.MM.{aggregation}"]
        assert row["review_status"] == "needs_review"
        assert row["semantic_rule_id"] == "evds.unsupported_aggregation"
        assert row["aggregation_rule"] == "as_is"


def test_unrecognized_unit_string_is_needs_review_not_guessed(tmp_path: Path) -> None:
    rows = [_row("evds.TP.WEIRD", unit="Ağırlıklı ortalama", default_aggregation="avg")]
    result = _classify(tmp_path, rows)
    row = result["evds.TP.WEIRD"]
    assert row["measure_type"] == "unknown"
    assert row["review_status"] == "needs_review"
    assert row["semantic_rule_id"] == "evds.unit_unclassified"


def test_policy_refuses_averaging_a_count_the_rule_file_would_otherwise_allow(tmp_path: Path) -> None:
    # "adet" (count) only declares last/sum in unit_classes -- avg has no
    # measure_type_by_aggregation entry, so this must be unmatched, not
    # silently defaulted to stock/flow and then rejected by policy.
    rows = [_row("evds.TP.CNT.avg", unit="Adet", default_aggregation="avg")]
    result = _classify(tmp_path, rows)
    row = result["evds.TP.CNT.avg"]
    assert row["review_status"] == "needs_review"
    assert row["semantic_rule_id"] == "evds.unit_aggregation_unsupported"


def test_a_cumulative_name_term_is_flagged_but_never_auto_reviewed(tmp_path: Path) -> None:
    rows = [
        _row(
            "evds.TP.YTD",
            unit="Bin TL",
            default_aggregation="sum",
            series_name="Bütçe Giderleri (Kümülatif)",
        )
    ]
    result = _classify(tmp_path, rows)
    row = result["evds.TP.YTD"]
    assert row["cumulation"] == "year_to_date"
    assert row["reset_frequency"] == "yearly"
    assert row["requires_prior_period"] == "true"
    # Never auto-approved -- no EVDS metadata proves a January reset.
    assert row["review_status"] == "needs_review"
    assert row["semantic_rule_id"] == "evds.cumulative_name_match"


def test_archive_category_is_needs_review_even_when_otherwise_classifiable(tmp_path: Path) -> None:
    rows = [
        _row(
            "evds.TP.ARC",
            unit="Bin TL",
            default_aggregation="last",
            category_path="ARŞİV > MERKEZ BANKASI BİLANÇO VE PİYASA VERİLERİ (ARŞİV)",
        )
    ]
    result = _classify(tmp_path, rows)
    row = result["evds.TP.ARC"]
    assert row["measure_type"] == "stock"  # semantic classification still succeeded
    assert row["policy_check"] == "passed"  # ...and the policy agrees...
    assert row["review_status"] == "needs_review"  # ...but archive still holds it back
    assert "arşiv" in row["notes"].lower()


def test_unsupported_native_frequency_is_needs_review(tmp_path: Path) -> None:
    # semimonthly/semiannual have no lossless Frequency enum mapping.
    rows = [_row("evds.TP.SEMI", unit="Bin TL", default_aggregation="last", native_frequency="semimonthly")]
    result = _classify(tmp_path, rows)
    row = result["evds.TP.SEMI"]
    assert row["review_status"] == "needs_review"
    assert row["semantic_rule_id"] == "evds.unsupported_frequency"


def test_classification_is_deterministic(tmp_path: Path) -> None:
    rows = [_row("evds.TP.DET", unit="Bin TL", default_aggregation="last")]
    _write_inventory(tmp_path, rows)
    _write_rules(tmp_path)
    _write_policy(tmp_path)
    snapshot_a = classify_evds_inventory(tmp_path)
    snapshot_b = classify_evds_inventory(tmp_path)
    assert snapshot_a.snapshot_id == snapshot_b.snapshot_id


def test_manifest_counts_match_the_output_csv(tmp_path: Path) -> None:
    rows = [
        _row("evds.TP.A", unit="Bin TL", default_aggregation="last"),
        _row("evds.TP.B", unit="", default_aggregation="last"),
        _row("evds.TP.C", unit="Yüzde", default_aggregation="avg"),
    ]
    _write_inventory(tmp_path, rows)
    _write_rules(tmp_path)
    _write_policy(tmp_path)
    snapshot = classify_evds_inventory(tmp_path)
    manifest = json.loads(snapshot.manifest_path.read_text(encoding="utf-8"))
    assert manifest["row_count"] == 3
    assert sum(manifest["review_status_counts"].values()) == 3
    assert sum(manifest["measure_type_counts"].values()) == 3
    assert sum(manifest["policy_check_counts"].values()) == 3
    assert manifest["review_status_counts"] == snapshot.review_status_counts


def test_empty_inventory_is_refused(tmp_path: Path) -> None:
    _write_inventory(tmp_path, [])
    _write_rules(tmp_path)
    _write_policy(tmp_path)
    with pytest.raises(ClassificationError):
        classify_evds_inventory(tmp_path)
