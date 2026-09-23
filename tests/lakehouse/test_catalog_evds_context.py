"""An EVDS series carries its datagroup as context without changing its name.

The short item name ("A.AKTİF") stays `name_tr`, which is what the lexical
resolver scores; the datagroup is `description_tr`, which the semantic index
and the candidate list use. Putting the datagroup into the name made partial
name matches ("benzin fiyatı" -> "Üretici Fiyat Endeksi - ... benzeri ...")
win outright.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from peanottsmor.catalog.embedding import series_text
from peanottsmor.catalog.loader import load_core_catalog
from peanottsmor.catalog.registration import SERIES_HEADER


def _repo(root: Path) -> None:
    (root / "config/catalog").mkdir(parents=True)
    (root / "config/catalog/sources.json").write_text(
        json.dumps({"sources": [{"source_id": "evds", "labels": []}]}), encoding="utf-8"
    )
    catalog = root / "data/catalog"
    catalog.mkdir(parents=True)
    (catalog / "registries.json").write_text(
        json.dumps({"registries": [{
            "label": "base", "path": "data/catalog/base.csv",
            "default_trust": "authoritative", "required": True,
        }]}),
        encoding="utf-8",
    )
    with (catalog / "base.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SERIES_HEADER)
        writer.writeheader()
        writer.writerow({
            "series_id": "evds.TP.AB.A01", "source": "evds", "official_series_code": "TP.AB.A01",
            "series_name": "A.AKTİF", "target_frequency": "daily", "unit": "Bin TL",
            "stock_or_flow": "stock", "status": "ready", "start_date": "2021-01",
            "end_date": "2026-06", "aggregation_rule": "last_observation",
        })
    with (catalog / "evds_source_inventory.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=("inventory_id", "series_code", "series_name", "datagroup_code",
                        "datagroup_name", "catalog_frequency", "unit"),
        )
        writer.writeheader()
        writer.writerow({
            "inventory_id": "evds.TP.AB.A01", "series_code": "TP.AB.A01", "series_name": "A.AKTİF",
            "datagroup_code": "bie_abanlbil", "datagroup_name": "Merkez Bankası Analitik Bilanço",
            "catalog_frequency": "daily", "unit": "Bin TL",
        })
    audit = root / "data/manifests/evds_catalog_audit/evds_catalog_admission_v1.json"
    audit.parent.mkdir(parents=True)
    audit.write_text(json.dumps({"categories": {}}), encoding="utf-8")


def test_an_evds_series_gets_its_datagroup_as_description_not_as_name(tmp_path: Path) -> None:
    _repo(tmp_path)

    (series,) = load_core_catalog(tmp_path)

    assert series.name_tr == "A.AKTİF"
    assert series.description_tr == "Merkez Bankası Analitik Bilanço"
    assert series.datagroup_code == "bie_abanlbil"


def test_the_embedded_text_names_the_datagroup_once(tmp_path: Path) -> None:
    _repo(tmp_path)
    (series,) = load_core_catalog(tmp_path)

    text = series_text(series)
    prefixed = series.model_copy(update={"name_tr": "Merkez Bankası Analitik Bilanço - A.AKTİF"})

    assert text.startswith("Merkez Bankası Analitik Bilanço - A.AKTİF. ")
    assert series_text(prefixed) == text
