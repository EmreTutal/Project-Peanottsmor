"""Point active acquired catalog bindings at their native-frequency Gold snapshots."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from peanottsmor.catalog import rebind_acquired_series_to_gold  # noqa: E402
from peanottsmor.catalog.acquired import BINDINGS_NAME, DATASETS_NAME, active_acquired_paths  # noqa: E402
from peanottsmor.curation import native_dataset_path  # noqa: E402


def _gold_bindings(repo_root: Path) -> dict[str, str]:
    """`series_id -> Gold path` for every series whose Silver file has a Gold twin.

    Keyed by series, not dataset: an EVDS datagroup dataset
    (`evds.backfill.<ingest>`) is shared by many series.
    """

    paths = active_acquired_paths(repo_root)
    with paths[DATASETS_NAME].open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    gold_by_dataset: dict[str, str] = {}
    for row in rows:
        relative = row["relative_path"]
        source = repo_root / relative
        if "data/normalized/" not in relative or not source.is_file():
            continue
        gold_dir = repo_root / "data" / "curated" / native_dataset_path(repo_root, source.parent)
        output = gold_dir / source.name
        if output.is_file():
            gold_by_dataset[row["dataset_id"]] = output.relative_to(repo_root).as_posix()
    with paths[BINDINGS_NAME].open("r", encoding="utf-8-sig", newline="") as handle:
        bindings = list(csv.DictReader(handle))
    return {
        row["series_id"]: gold_by_dataset[row["dataset_id"]]
        for row in bindings
        if row.get("dataset_id") in gold_by_dataset
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    mapping = _gold_bindings(ROOT)
    if not args.apply:
        print(json.dumps({"eligible_acquired_bindings": len(mapping), "apply": False}, ensure_ascii=False))
        return 0
    published = rebind_acquired_series_to_gold(ROOT, mapping)
    print(json.dumps({"eligible_acquired_bindings": len(mapping), "rebound": len(published), "apply": True}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
