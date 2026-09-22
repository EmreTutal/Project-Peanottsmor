"""Verify BDDK default columns against the sum of their parts (T04.2).

A table's default column (`toplam`) may settle a tie between an item's columns
only if it really is the sum of the others: `toplam = tp + yp`, and in
`Krediler` also `toplam = kisa_toplam + orta_uzun_toplam` and each maturity's
total against its currencies. This script reads the Silver observations of
every series of the tables in `config/catalog/bddk_columns.v1.json` from the
active acquired bundle, checks them with `check_column_sums`, and prints the
largest relative difference per table.

With `--write` it records the result in the config: a table within
`relative_tolerance` gets `verified`, one outside it `verification_failed`
(and no default). The bundle revision is part of the record; a run during
which the bundle is republished writes nothing.

Usage:
    python scripts/verify_bddk_column_defaults.py [--write]
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path

import pyarrow.parquet as pq

from peanottsmor.catalog import load_catalog
from peanottsmor.catalog.acquired import (
    ACQUIRED_POINTER_RELATIVE,
    DATASETS_NAME,
    active_acquired_paths,
)
from peanottsmor.catalog.bddk_structure import (
    BDDK_COLUMNS_RELATIVE,
    check_column_sums,
    load_bddk_structure,
)
from peanottsmor.lakehouse.binding import load_bindings

ROOT = Path(__file__).resolve().parents[1]


def _pointer() -> dict[str, str] | None:
    path = ROOT / ACQUIRED_POINTER_RELATIVE
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _dataset_paths() -> dict[str, str]:
    paths: dict[str, str] = {}
    for source in (ROOT / "data" / "catalog" / "datasets.csv", active_acquired_paths(ROOT).get(DATASETS_NAME)):
        if source is None or not Path(source).is_file():
            continue
        with Path(source).open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(line for line in handle if not line.startswith("#")):
                if row.get("dataset_id") and row.get("relative_path"):
                    paths[row["dataset_id"]] = row["relative_path"]
    return paths


def _values(relative_path: str, column: str) -> dict[str, float]:
    table = pq.read_table(ROOT / relative_path)
    names = table.column_names
    period = "period_end" if "period_end" in names else names[0]
    out: dict[str, float] = {}
    for when, value in zip(table.column(period).to_pylist(), table.column(column).to_pylist()):
        if value is None:
            continue
        out[str(when)[:7]] = float(value)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help="sonucu config'e yaz")
    args = parser.parse_args(argv)

    before = _pointer()
    if before is None:
        print("Acquired katalog yok; once `python scripts/data_bundle.py fetch`.", file=sys.stderr)
        return 1
    structure = load_bddk_structure(ROOT)
    document = structure.document
    catalog = load_catalog(ROOT)
    bindings = load_bindings(ROOT)
    datasets = _dataset_paths()

    by_table: dict[str, dict[str, dict[str, float]]] = {table: {} for table in document.tables}
    for series in catalog:
        variant = structure.variant(series.series_id)
        if variant is None or variant.table_name not in by_table or not variant.axes:
            continue
        binding = bindings.get(series.series_id)
        relative = datasets.get(binding.dataset_id) if binding else None
        if binding is None or relative is None:
            print(f"{series.series_id}: veri baglantisi yok, atlandi", file=sys.stderr)
            continue
        by_table[variant.table_name][series.series_id] = _values(relative, binding.column)

    results = {table: check_column_sums(structure, table, values) for table, values in by_table.items()}
    if _pointer() != before:
        print("Dogrulama sirasinda bundle yeniden yayimlandi; sonuc yazilmadi.", file=sys.stderr)
        return 2

    tolerance = document.relative_tolerance
    for table, check in results.items():
        verdict = "gecti" if check.points and check.max_rel_diff <= tolerance else "gecmedi"
        print(
            f"{table}: {verdict}  max_rel_diff={check.max_rel_diff:.6g}  "
            f"nokta={check.points}  en_buyuk={check.worst}"
        )

    if not args.write:
        return 0
    path = ROOT / BDDK_COLUMNS_RELATIVE
    raw = json.loads(path.read_text(encoding="utf-8"))
    today = date.today().isoformat()
    for table, check in results.items():
        entry = raw["tables"][table]
        entry.pop("verified", None)
        entry.pop("verification_failed", None)
        if not check.points:
            continue
        record = {
            "bundle": before["revision"],
            "date": today,
            "max_rel_diff": round(check.max_rel_diff, 9),
            "points": check.points,
        }
        entry["verified" if check.max_rel_diff <= tolerance else "verification_failed"] = record
    path.write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"-> {path.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
