"""An acquired bundle published before schema 1.1 (`row_filter_column`/
`row_filter_value` added to `series_bindings.csv`) must still load.

`_publish_bundle` bumped `manifest["schema_version"]` from `"1.0"` to `"1.1"`
when the two row-selector columns were added, but nothing validates that
version number on read -- forward compatibility has to come from
`csv.DictReader` tolerating a header the code now expects two more columns
than a stored file has, not from a version gate. This pins that: a
6-column `series_bindings.csv`, exactly what an old bundle wrote, loads
with both new fields defaulting to empty strings, matching a single-series
binding's normal (unfiltered) shape.
"""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from peanottsmor.lakehouse.binding import load_bindings

# The pre-1.1 header, byte-for-byte: no row_filter_column/row_filter_value.
_OLD_HEADER = ("series_id", "dataset_id", "column", "recompute_dataset_id", "recompute_column", "notes")


class OldSchemaBindingsFixture:
    def __enter__(self) -> "OldSchemaBindingsFixture":
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        path = self.root / "data" / "catalog" / "series_bindings.csv"
        path.parent.mkdir(parents=True)
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(_OLD_HEADER), lineterminator="\n")
            writer.writeheader()
            writer.writerow(
                {
                    "series_id": "test.old.series",
                    "dataset_id": "test.old.dataset",
                    "column": "value",
                    "recompute_dataset_id": "",
                    "recompute_column": "",
                    "notes": "pre-1.1 bundle",
                }
            )
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._tmp.cleanup()


class OldSchemaBundleLoadsTests(unittest.TestCase):
    def test_a_six_column_bindings_file_loads_with_empty_selectors(self) -> None:
        load_bindings.cache_clear()
        with OldSchemaBindingsFixture() as fixture:
            bindings = load_bindings(fixture.root)
            binding = bindings["test.old.series"]
            self.assertEqual(binding.dataset_id, "test.old.dataset")
            self.assertEqual(binding.column, "value")
            self.assertEqual(binding.row_filter_column, "")
            self.assertEqual(binding.row_filter_value, "")
            self.assertFalse(binding.has_row_filter)
        load_bindings.cache_clear()
