"""A performance floor for the catalog at the scale core admission targets.

The core corpus (BDDK weekly/monthly/FinTürk + EVDS) is ~64,000 series; the
catalog held 163 before admission. `load_catalog` was uncached and
`load_datasets` read every row of every file for a coverage computation it
turned out nothing in production consumes (Phase 1.2). Both are fixed now;
this pins the fix as a real, loud assertion rather than trusting a one-off
manual measurement to stay true. A synthetic registry is used rather than
waiting for the real admission (Phase 2+) to land, so this guards the
regression from day one.
"""

from __future__ import annotations

import csv
import json
import shutil
import time
import unittest
from pathlib import Path

from peanottsmor.catalog import load_catalog
from peanottsmor.catalog.loader import load_catalog as _load_catalog_cached
from peanottsmor.lakehouse.datasets import load_datasets

ROOT = Path(__file__).resolve().parents[2]

SERIES_HEADER = (
    "series_id", "source", "official_series_code", "series_name",
    "target_frequency", "unit", "stock_or_flow", "cumulation", "reset_frequency",
    "requires_prior_period", "aggregation_rule", "status", "start_date",
    "end_date", "trust", "source_url", "notes",
)
DATASETS_HEADER = (
    "dataset_id", "relative_path", "kind", "period_encoding",
    "period_columns", "period_grain", "entity_column", "aggregate_entities",
)
BINDINGS_HEADER = (
    "series_id", "dataset_id", "column", "row_filter_column", "row_filter_value",
    "recompute_dataset_id", "recompute_column", "notes",
)

SCALE = 20_000


def _write_csv(path: Path, header: tuple[str, ...], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(header), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


class LargeSyntheticCatalog:
    """A temp repo root with `SCALE` registered series, each its own tiny file."""

    def __enter__(self) -> "LargeSyntheticCatalog":
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "config" / "catalog").mkdir(parents=True)
        shutil.copy(
            ROOT / "config" / "catalog" / "sources.json",
            self.root / "config" / "catalog" / "sources.json",
        )
        (self.root / "data" / "catalog").mkdir(parents=True)
        (self.root / "data" / "catalog" / "registries.json").write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "registries": [
                        {
                            "label": "test",
                            "path": "data/catalog/series_registry_test.csv",
                            "default_trust": "authoritative",
                            "required": True,
                        }
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        registry_rows = []
        dataset_rows = []
        binding_rows = []
        shared_dir = self.root / "data" / "test"
        shared_dir.mkdir(parents=True)
        for index in range(SCALE):
            series_id = f"test.scale.series_{index:06d}"
            dataset_id = series_id
            relative = f"data/test/series_{index:06d}.csv"
            with (self.root / relative).open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle, lineterminator="\n")
                writer.writerow(["period", "value"])
                writer.writerow(["2021-01", "1.0"])
                writer.writerow(["2021-02", "2.0"])
            registry_rows.append(
                {
                    "series_id": series_id,
                    "source": "bddk",
                    "official_series_code": str(index),
                    "series_name": f"Test series {index}",
                    "target_frequency": "monthly",
                    "unit": "unit",
                    "stock_or_flow": "stock",
                    "cumulation": "none",
                    "reset_frequency": "none",
                    "requires_prior_period": "false",
                    "aggregation_rule": "last_observation",
                    "status": "ready",
                    "start_date": "2021-01",
                    "end_date": "2021-02",
                    "trust": "authoritative",
                    "source_url": "https://example.invalid",
                    "notes": "",
                }
            )
            dataset_rows.append(
                {
                    "dataset_id": dataset_id,
                    "relative_path": relative,
                    "kind": "series",
                    "period_encoding": "iso_month",
                    "period_columns": "period",
                    "period_grain": "monthly",
                    "entity_column": "",
                    "aggregate_entities": "",
                }
            )
            binding_rows.append(
                {
                    "series_id": series_id,
                    "dataset_id": dataset_id,
                    "column": "value",
                    "row_filter_column": "",
                    "row_filter_value": "",
                    "recompute_dataset_id": "",
                    "recompute_column": "",
                    "notes": "",
                }
            )

        _write_csv(
            self.root / "data" / "catalog" / "series_registry_test.csv",
            SERIES_HEADER,
            registry_rows,
        )
        _write_csv(self.root / "data" / "catalog" / "datasets.csv", DATASETS_HEADER, dataset_rows)
        _write_csv(
            self.root / "data" / "catalog" / "series_bindings.csv", BINDINGS_HEADER, binding_rows
        )
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._tmp.cleanup()


class CatalogScaleTests(unittest.TestCase):
    def test_load_catalog_stays_fast_at_20k_series(self) -> None:
        with LargeSyntheticCatalog() as fixture:
            _load_catalog_cached.cache_clear()
            started = time.perf_counter()
            catalog = load_catalog(fixture.root)
            elapsed = time.perf_counter() - started
            self.assertEqual(len(catalog), SCALE)
            self.assertLess(
                elapsed, 2.0, f"load_catalog took {elapsed:.2f}s for {SCALE} series"
            )

    def test_load_datasets_stays_fast_at_20k_tiny_files(self) -> None:
        with LargeSyntheticCatalog() as fixture:
            load_datasets.cache_clear()
            started = time.perf_counter()
            datasets = load_datasets(fixture.root)
            elapsed = time.perf_counter() - started
            self.assertEqual(len(datasets), SCALE)
            self.assertLess(
                elapsed, 5.0, f"load_datasets took {elapsed:.2f}s for {SCALE} datasets"
            )
            # The regression this guards: load_datasets used to eagerly scan
            # every row of every file for file-level coverage nothing in
            # production reads. A dataset's coverage is no longer populated
            # there -- dataset_coverage() is the explicit opt-in.
            sample = next(iter(datasets.values()))
            self.assertIsNone(sample.coverage_start)
