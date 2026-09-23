"""A FinTürk-shaped file packs several quarterly series across many cities
into one physical file -- each `(period, city)` pair legitimately repeats
once per series. The panel-key uniqueness check (`datasets._validate_panel_keys`)
must reject a genuinely duplicated key within one series' own rows, while
accepting the repetition that comes only from other series sharing the file.

This is the FinTürk sibling of `test_multi_series_dataset_binding.py`: same
row-selector mechanism, but exercised through the panel path
(`build_panel_table` -> `_read_once` -> `filter_rows` with
`snapshot.kind is DatasetKind.PANEL`), which runs the uniqueness check
`filter_rows` performs after selecting one series' rows.
"""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from peanottsmor.contracts import CatalogStatus, SeriesMeta
from peanottsmor.contracts.common import CumulationType, Frequency, MeasureType, TrustLevel
from peanottsmor.lakehouse import LakehouseError, bind_series, build_panel_table
from peanottsmor.validation.dataset import file_sha256

ROOT = Path(__file__).resolve().parents[2]

_CITIES = ("ADANA", "ANKARA", "IZMIR")
_QUARTERS = ("2021-01", "2021-04", "2021-07", "2021-10")


def _rows(series_id: str, base_value: float) -> list[tuple[str, str, str, str]]:
    return [
        (series_id, quarter, city, str(base_value + city_index * 10 + quarter_index))
        for quarter_index, quarter in enumerate(_QUARTERS)
        for city_index, city in enumerate(_CITIES)
    ]


def _write_dataset_csv(path: Path, *, duplicate: bool, sparse: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = _rows("finturk.test.credits", 100.0) + _rows("finturk.test.deposits", 900.0)
    if sparse:
        rows = [
            row for row in rows
            if not (row[1] == "2021-10" and row[2] == "IZMIR")
        ]
    if duplicate:
        # A genuine data-quality defect: the same series repeats one
        # (period, city) key against itself. Must still be caught after
        # filtering to that series' own rows.
        rows.append(("finturk.test.credits", "2021-01", "ADANA", "999"))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["series_id", "period", "sehir", "value"])
        writer.writerows(rows)


def _write_datasets_csv(root: Path, relative: str) -> None:
    path = root / "data" / "catalog" / "datasets.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "dataset_id", "relative_path", "kind", "period_encoding",
                "period_columns", "period_grain", "entity_column", "aggregate_entities",
            ],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerow(
            {
                "dataset_id": "test.finturk_shared",
                "relative_path": relative,
                "kind": "panel",
                "period_encoding": "iso_month",
                "period_columns": "period",
                "period_grain": "quarterly",
                "entity_column": "sehir",
                "aggregate_entities": "",
            }
        )


def _write_bindings_csv(root: Path, series_ids: tuple[str, ...]) -> None:
    path = root / "data" / "catalog" / "series_bindings.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "series_id", "dataset_id", "column", "row_filter_column",
                "row_filter_value", "recompute_dataset_id", "recompute_column", "notes",
            ],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(
            {
                "series_id": series_id,
                "dataset_id": "test.finturk_shared",
                "column": "value",
                "row_filter_column": "series_id",
                "row_filter_value": series_id,
                "recompute_dataset_id": "",
                "recompute_column": "",
                "notes": "",
            }
            for series_id in series_ids
        )


def _meta(series_id: str) -> SeriesMeta:
    return SeriesMeta(
        series_id=series_id,
        source="bddk",
        source_series_code="TEST",
        name_tr=series_id,
        frequency=Frequency.QUARTERLY,
        native_frequency=Frequency.QUARTERLY,
        measure_type=MeasureType.STOCK,
        cumulation=CumulationType.NONE,
        unit="unit",
        coverage_start="2021-01",
        coverage_end="2021-10",
        status=CatalogStatus.READY,
        aggregation_rule="as_is",
        catalog_revision="test@1",
        trust=TrustLevel.AUTHORITATIVE,
    )


class MultiSeriesPanelFixture:
    def __init__(self, *, duplicate: bool = False, sparse: bool = False) -> None:
        self._duplicate = duplicate
        self._sparse = sparse

    def __enter__(self) -> "MultiSeriesPanelFixture":
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        relative = "data/test/finturk_shared.csv"
        _write_dataset_csv(
            self.root / relative, duplicate=self._duplicate, sparse=self._sparse
        )
        (self.root / "data" / "test" / "CHECKSUMS.sha256").write_text(
            f"{file_sha256(self.root / relative)}  {relative}\n", encoding="utf-8"
        )
        _write_datasets_csv(self.root, relative)
        series_ids = ("finturk.test.credits", "finturk.test.deposits")
        _write_bindings_csv(self.root, series_ids)
        self.catalog = tuple(_meta(series_id) for series_id in series_ids)
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._tmp.cleanup()


class MultiSeriesPanelUniquenessTests(unittest.TestCase):
    def test_sparse_panel_does_not_invent_unobserved_entity_period_pairs(self) -> None:
        with MultiSeriesPanelFixture(sparse=True) as fixture:
            panel = build_panel_table(
                ("finturk.test.credits", "finturk.test.deposits"),
                catalog=fixture.catalog,
                repo_root=fixture.root,
                start_period="2021-01",
                end_period="2021-10",
            )

            self.assertEqual(len(panel.rows), 11)
            self.assertFalse(
                any(
                    row["sehir"] == "IZMIR" and row["period"] == "2021-10"
                    for row in panel.rows
                )
            )

    def test_two_series_sharing_one_file_each_produce_a_clean_panel(self) -> None:
        with MultiSeriesPanelFixture() as fixture:
            panel = build_panel_table(
                ("finturk.test.credits",),
                catalog=fixture.catalog,
                repo_root=fixture.root,
                start_period="2021-01",
                end_period="2021-10",
            )
            self.assertEqual(sorted(panel.entities), sorted(_CITIES))
            self.assertEqual(panel.periods, _QUARTERS)
            row = next(
                r for r in panel.rows if r["sehir"] == "ADANA" and r["period"] == "2021-01"
            )
            column = [c.name for c in panel.columns if c.series_id == "finturk.test.credits"][0]
            self.assertEqual(row[column], 100.0)

    def test_the_second_series_does_not_leak_into_the_first(self) -> None:
        with MultiSeriesPanelFixture() as fixture:
            panel = build_panel_table(
                ("finturk.test.credits",),
                catalog=fixture.catalog,
                repo_root=fixture.root,
                start_period="2021-01",
                end_period="2021-10",
            )
            # 3 cities x 4 quarters = 12 rows -- not 24, which is what a
            # missing row selector would have produced by mixing both series.
            self.assertEqual(len(panel.rows), len(_CITIES) * len(_QUARTERS))

    def test_a_genuine_duplicate_key_within_one_series_still_fails_closed(self) -> None:
        with MultiSeriesPanelFixture(duplicate=True) as fixture:
            with self.assertRaises(LakehouseError) as caught:
                build_panel_table(
                    ("finturk.test.credits",),
                    catalog=fixture.catalog,
                    repo_root=fixture.root,
                    start_period="2021-01",
                    end_period="2021-10",
                )
            self.assertEqual(caught.exception.error_code, "data_precondition_failed")
            self.assertIn("yinelenen panel anahtari", str(caught.exception))

    def test_bind_series_refuses_a_selector_less_binding_onto_the_shared_panel(self) -> None:
        with MultiSeriesPanelFixture() as fixture:
            # Rebind the first series with an empty selector to simulate the
            # historical bug shape directly against `bind_series`.
            import csv as _csv

            bindings_path = fixture.root / "data" / "catalog" / "series_bindings.csv"
            with bindings_path.open("r", encoding="utf-8", newline="") as handle:
                rows = list(_csv.DictReader(handle))
            for row in rows:
                if row["series_id"] == "finturk.test.credits":
                    row["row_filter_column"] = ""
                    row["row_filter_value"] = ""
            with bindings_path.open("w", encoding="utf-8", newline="") as handle:
                writer = _csv.DictWriter(handle, fieldnames=rows[0].keys(), lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)

            with self.assertRaises(LakehouseError) as caught:
                bind_series(
                    ("finturk.test.credits",),
                    catalog=fixture.catalog,
                    repo_root=fixture.root,
                )
            self.assertEqual(caught.exception.error_code, "data_precondition_failed")
            self.assertIn("satır seçicisi yok", str(caught.exception))
