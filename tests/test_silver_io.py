from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest

from peanottsmor.contracts import Frequency, Observation, QualityStatus
from peanottsmor.normalization.materialize import (
    canonical_json,
    checksums_text,
    materialize_observations,
    sha256_bytes,
)
from peanottsmor.normalization.silver_io import (
    SILVER_COLUMNS,
    SILVER_OBSERVATIONS,
    TableReadError,
    parquet_rows,
    read_table_columns,
    read_table_rows,
    silver_parquet_bytes,
    silver_parquet_bytes_from_rows,
)
from peanottsmor.normalization.silver_migration import LEGACY_OBSERVATIONS, migrate


def _observation(period_end: str, value: float | None, **extra: object) -> Observation:
    return Observation(
        series_id="evds.test",
        source="evds",
        period_start=period_end[:8] + "01",
        period_end=period_end,
        frequency=Frequency.MONTHLY,
        value=value,
        unit="percent",
        snapshot_id="bronze:abc",
        source_ref=f"ing:{period_end}",
        quality_status=QualityStatus.OK,
        **extra,
    )


OBSERVATIONS = [
    _observation("2021-01-31", 1.5),
    _observation("2021-02-28", None),
    _observation("2021-03-31", 0.1 + 0.2, reported_value=1234.5, is_reset=True, quality_flags=("a", "b")),
]


def _legacy_csv(observations: list[Observation]) -> bytes:
    """The CSV Silver writer as it was before Parquet, kept here as the fixture."""

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(SILVER_COLUMNS)
    for item in observations:
        writer.writerow(
            [
                item.series_id,
                str(item.source),
                item.period_start,
                item.period_end,
                item.frequency.value,
                "" if item.reported_value is None else repr(item.reported_value),
                "" if item.value is None else repr(item.value),
                item.unit,
                item.transformation_rule,
                str(item.is_reset).lower(),
                "|".join(item.quality_flags),
                item.quality_status.value,
                item.source_ref,
            ]
        )
    return buffer.getvalue().encode("utf-8")


def _legacy_rows() -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(_legacy_csv(OBSERVATIONS).decode("utf-8"))))


def test_parquet_silver_is_deterministic_and_reads_back_as_csv_era_text() -> None:
    first = silver_parquet_bytes(OBSERVATIONS)
    assert first == silver_parquet_bytes(OBSERVATIONS)
    assert first[:4] == b"PAR1"

    columns, rows = parquet_rows(first)
    assert columns == SILVER_COLUMNS
    assert rows == _legacy_rows()
    assert rows[1]["value"] == ""  # missing stays missing, not 0
    assert rows[2]["value"] == repr(0.1 + 0.2)  # full float precision
    assert rows[2]["is_reset"] == "true"
    assert rows[2]["quality_flags"] == "a|b"


def test_rows_from_legacy_csv_rebuild_the_same_parquet_bytes() -> None:
    assert silver_parquet_bytes_from_rows(_legacy_rows()) == silver_parquet_bytes(OBSERVATIONS)


def test_read_table_rows_dispatches_on_suffix(tmp_path: Path) -> None:
    parquet = tmp_path / "t.parquet"
    parquet.write_bytes(silver_parquet_bytes(OBSERVATIONS))
    commented = tmp_path / "t.csv"
    commented.write_text("# generated\nperiod,value\n2021-01,1.5\n", encoding="utf-8")

    assert read_table_rows(parquet)[1] == _legacy_rows()
    assert read_table_columns(parquet) == SILVER_COLUMNS
    assert read_table_rows(commented) == (("period", "value"), [{"period": "2021-01", "value": "1.5"}])
    assert read_table_columns(commented) == ("period", "value")

    other = tmp_path / "t.xlsx"
    other.write_bytes(b"x")
    with pytest.raises(TableReadError, match="Desteklenmeyen"):
        read_table_rows(other)
    broken = tmp_path / "broken.parquet"
    broken.write_bytes(b"not parquet")
    with pytest.raises(TableReadError):
        read_table_rows(broken)


def test_materialize_publishes_parquet_and_checksums_it(tmp_path: Path) -> None:
    directory = tmp_path / "data" / "normalized" / "evds" / "ing"
    silver = materialize_observations(
        tmp_path,
        directory=directory,
        ingest_id="ing",
        observations=OBSERVATIONS,
        frequency=Frequency.MONTHLY,
        manifest_metadata={"fixture": True},
    )
    content = (directory / SILVER_OBSERVATIONS).read_bytes()
    assert silver.observations_sha256 == sha256_bytes(content)
    assert not (directory / LEGACY_OBSERVATIONS).exists()
    manifest = json.loads((directory / "normalization_manifest.json").read_text(encoding="utf-8"))
    assert manifest["outputs"][SILVER_OBSERVATIONS] == {"sha256": sha256_bytes(content), "row_count": 3}
    checksums = (directory / "CHECKSUMS.sha256").read_text(encoding="utf-8")
    assert f"{sha256_bytes(content)}  data/normalized/evds/ing/{SILVER_OBSERVATIONS}" in checksums


def _write_legacy_silver(root: Path, name: str) -> Path:
    """A Silver directory exactly as the CSV-era materializer wrote it."""

    directory = root / "data" / "normalized" / "evds" / name
    directory.mkdir(parents=True)
    csv_bytes = _legacy_csv(OBSERVATIONS)
    quality_bytes = canonical_json({"layer": "silver", "status": "pass", "row_count": 3})
    manifest = {
        "layer": "silver",
        "series_id": "evds.test",
        "native_frequency": "monthly",
        "outputs": {
            LEGACY_OBSERVATIONS: {"sha256": sha256_bytes(csv_bytes), "row_count": 3},
            "quality.json": {"sha256": sha256_bytes(quality_bytes)},
        },
    }
    checked = {LEGACY_OBSERVATIONS: csv_bytes, "quality.json": quality_bytes}
    files = {
        **checked,
        "normalization_manifest.json": canonical_json(manifest),
        "CHECKSUMS.sha256": checksums_text(directory, checked, root),
    }
    for file_name, content in files.items():
        (directory / file_name).write_bytes(content)
    return directory


def test_migration_matches_a_fresh_parquet_materialization(tmp_path: Path) -> None:
    legacy = _write_legacy_silver(tmp_path, "ing")

    planned = migrate(tmp_path, apply=False)
    assert planned.silver_migrated == ["data/normalized/evds/ing"]
    assert (legacy / LEGACY_OBSERVATIONS).exists()  # a plan writes nothing

    applied = migrate(tmp_path, apply=True)
    assert applied.failures == {}
    assert not (legacy / LEGACY_OBSERVATIONS).exists()
    assert sorted(path.name for path in legacy.parent.iterdir()) == ["ing"]

    fresh = tmp_path / "fresh"
    materialize_observations(
        fresh,
        directory=fresh / "data" / "normalized" / "evds" / "ing",
        ingest_id="ing",
        observations=OBSERVATIONS,
        frequency=Frequency.MONTHLY,
        manifest_metadata={"layer": "silver", "series_id": "evds.test", "native_frequency": "monthly"},
    )
    expected = fresh / "data" / "normalized" / "evds" / "ing"
    assert (legacy / SILVER_OBSERVATIONS).read_bytes() == (expected / SILVER_OBSERVATIONS).read_bytes()
    manifest = json.loads((legacy / "normalization_manifest.json").read_text(encoding="utf-8"))
    assert set(manifest["outputs"]) == {SILVER_OBSERVATIONS, "quality.json"}

    again = migrate(tmp_path, apply=True)
    assert again.silver_migrated == []
    assert again.silver_already_parquet == ["data/normalized/evds/ing"]


def test_migration_leaves_a_tampered_snapshot_untouched(tmp_path: Path) -> None:
    legacy = _write_legacy_silver(tmp_path, "ing")
    csv_path = legacy / LEGACY_OBSERVATIONS
    csv_path.write_bytes(csv_path.read_bytes().replace(b"1.5", b"9.9"))

    report = migrate(tmp_path, apply=True)
    assert "hash" in report.failures["data/normalized/evds/ing"]
    assert csv_path.exists()
    assert not (legacy / SILVER_OBSERVATIONS).exists()
