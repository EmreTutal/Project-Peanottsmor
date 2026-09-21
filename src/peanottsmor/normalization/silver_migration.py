"""One-off migration: CSV-era Silver snapshots -> Parquet, and the Gold built on them.

Silver is immutable, so this is not an edit: each snapshot is rebuilt beside
itself and swapped in only after checks pass. The rebuild is exactly what
`materialize` would write today for the same observations:

* the Parquet file is built from the CSV rows and read back; every cell must
  render to the same text the CSV held, or the snapshot is left untouched;
* the manifest's ``outputs`` entry is renamed and re-hashed, nothing else in it
  changes, and ``CHECKSUMS.sha256`` is regenerated in the same format.

A Gold snapshot records its Silver's hash, so every Gold built from a migrated
Silver is re-curated with the parameters its own manifest records. Its
``observations.csv`` and ``quality.json`` must come out byte-identical; only the
lineage in ``gold_manifest.json`` may change.

Without ``--apply`` nothing is written and the plan is printed.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from .materialize import SILVER_ROOT, MedallionError, canonical_json, checksums_text, sha256_bytes
from .silver_io import SILVER_COLUMNS, SILVER_OBSERVATIONS, parquet_rows, silver_parquet_bytes_from_rows

LEGACY_OBSERVATIONS = "observations.csv"
GOLD_ROOT = Path("data") / "curated"


class MigrationError(RuntimeError):
    """A snapshot could not be migrated without changing its content."""


@dataclass
class MigrationReport:
    silver_migrated: list[str] = field(default_factory=list)
    silver_already_parquet: list[str] = field(default_factory=list)
    rebuilt_from_bronze: list[str] = field(default_factory=list)
    gold_rebuilt: list[str] = field(default_factory=list)
    failures: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        return {
            "silver_migrated": len(self.silver_migrated),
            "silver_already_parquet": len(self.silver_already_parquet),
            "rebuilt_from_bronze": self.rebuilt_from_bronze,
            "gold_rebuilt": self.gold_rebuilt,
            "failures": self.failures,
        }


def find_silver_directories(repo_root: Path) -> list[Path]:
    root = repo_root / SILVER_ROOT
    return sorted(
        path.parent
        for path in root.rglob("normalization_manifest.json")
        if not path.parent.name.endswith((".partial", ".migration", ".legacy"))
    )


def convert_silver(repo_root: Path, directory: Path) -> dict[str, bytes]:
    """The migrated file set for one CSV Silver directory, fully verified."""

    manifest = json.loads((directory / "normalization_manifest.json").read_text(encoding="utf-8"))
    outputs = dict(manifest.get("outputs") or {})
    recorded = outputs.pop(LEGACY_OBSERVATIONS, None)
    if not isinstance(recorded, dict):
        raise MigrationError("manifest bir observations.csv çıktısı kaydetmiyor")
    csv_bytes = (directory / LEGACY_OBSERVATIONS).read_bytes()
    if sha256_bytes(csv_bytes) != recorded.get("sha256"):
        raise MigrationError("observations.csv manifestteki hash ile uyuşmuyor")
    reader = csv.DictReader(io.StringIO(csv_bytes.decode("utf-8")))
    rows = list(reader)
    if tuple(reader.fieldnames or ()) != SILVER_COLUMNS:
        raise MigrationError(f"beklenmeyen Silver sütunları: {reader.fieldnames}")
    if len(rows) != recorded.get("row_count"):
        raise MigrationError("satır sayısı manifestle uyuşmuyor")

    parquet_bytes = silver_parquet_bytes_from_rows(rows)
    columns, round_trip = parquet_rows(parquet_bytes)
    if columns != SILVER_COLUMNS or round_trip != rows:
        raise MigrationError("Parquet geri okunduğunda CSV ile aynı değil")

    quality_bytes = (directory / "quality.json").read_bytes()
    outputs[SILVER_OBSERVATIONS] = {"sha256": sha256_bytes(parquet_bytes), "row_count": len(rows)}
    checked = {SILVER_OBSERVATIONS: parquet_bytes, "quality.json": quality_bytes}
    return {
        **checked,
        "normalization_manifest.json": canonical_json({**manifest, "outputs": outputs}),
        "CHECKSUMS.sha256": checksums_text(directory, checked, repo_root),
    }


def _legacy_rows(directory: Path) -> tuple[tuple[str, ...], list[dict[str, str]]]:
    reader = csv.DictReader(
        io.StringIO((directory / LEGACY_OBSERVATIONS).read_text(encoding="utf-8"))
    )
    rows = list(reader)
    return tuple(reader.fieldnames or ()), rows


def rebuild_evds_from_bronze(repo_root: Path, directory: Path) -> None:
    """Re-materialise an EVDS Silver written before the current column set.

    Such a snapshot predates ``reported_value``/``is_reset``/..., so converting
    its CSV would invent those cells. Its manifest records every parser input,
    and Bronze is kept, so the snapshot is re-parsed instead. Every column the
    old CSV had must come back with the same text, or the old one is restored.
    """

    from ..contracts import Frequency
    from .materialize import EVDS_PARSER_ID, materialize_evds_silver

    manifest = json.loads((directory / "normalization_manifest.json").read_text(encoding="utf-8"))
    if manifest.get("parser") != EVDS_PARSER_ID:
        raise MigrationError(f"eski şemalı Silver için yeniden kurulum yok: {manifest.get('parser')}")
    old_columns, old_rows = _legacy_rows(directory)
    if not set(old_columns) <= set(SILVER_COLUMNS):
        raise MigrationError(f"tanınmayan eski Silver sütunları: {old_columns}")

    legacy = directory.with_name(directory.name + ".legacy")
    if legacy.exists():
        raise MigrationError(f"önceki yarım kalmış göç dizini var: {legacy.name}")
    directory.rename(legacy)
    try:
        materialize_evds_silver(
            repo_root,
            manifest["bronze"]["ingest_id"],
            series_id=manifest["series_id"],
            series_code=manifest["series_code"],
            unit=manifest["unit"],
            frequency=Frequency(manifest["native_frequency"]),
            week_anchor=manifest.get("week_anchor", "end"),
        )
        if not directory.is_dir():
            raise MigrationError("yeniden kurulan Silver beklenen dizine yazılmadı")
        _, new_rows = parquet_rows(directory / SILVER_OBSERVATIONS)
        projected = [{name: row[name] for name in old_columns} for row in new_rows]
        if projected != old_rows:
            raise MigrationError("Bronze'dan yeniden kurulan Silver eski değerlerle aynı değil")
    except BaseException:
        if directory.exists():
            shutil.rmtree(directory)
        legacy.rename(directory)
        raise
    shutil.rmtree(legacy)


def _swap_in(directory: Path, files: dict[str, bytes]) -> None:
    staging = directory.with_name(directory.name + ".migration")
    legacy = directory.with_name(directory.name + ".legacy")
    for leftover in (staging, legacy):
        if leftover.exists():
            raise MigrationError(f"önceki yarım kalmış göç dizini var: {leftover.name}")
    staging.mkdir()
    for name, content in files.items():
        (staging / name).write_bytes(content)
    directory.rename(legacy)
    try:
        staging.rename(directory)
    except Exception:
        legacy.rename(directory)
        raise
    shutil.rmtree(legacy)


def _gold_dependents(repo_root: Path, silver_relative: set[str]) -> list[tuple[Path, dict]]:
    result = []
    for path in sorted((repo_root / GOLD_ROOT).rglob("gold_manifest.json")):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if (manifest.get("silver") or {}).get("path") in silver_relative:
            result.append((path.parent, manifest))
    return result


def rebuild_gold(repo_root: Path, directory: Path, manifest: dict) -> None:
    """Re-curate one Gold from its (now Parquet) Silver; values must not move."""

    from ..curation.monthly import CALENDAR_MONTH_MEAN, curate_calendar_month_mean

    if manifest.get("transform") != CALENDAR_MONTH_MEAN:
        raise MigrationError(f"bilinmeyen Gold dönüşümü: {manifest.get('transform')}")
    before = {
        name: (directory / name).read_bytes() for name in ("observations.csv", "quality.json")
    }
    legacy = directory.with_name(directory.name + ".legacy")
    if legacy.exists():
        raise MigrationError(f"önceki yarım kalmış göç dizini var: {legacy.name}")
    directory.rename(legacy)
    try:
        curate_calendar_month_mean(
            repo_root,
            repo_root / manifest["silver"]["path"],
            window_start=manifest["window"]["start"],
            window_end=manifest["window"]["end"],
            places=manifest["rounding"]["places"],
            value_column=manifest["value_column"],
            dataset_path=directory.parent.relative_to(repo_root / GOLD_ROOT).as_posix(),
        )
        for name, content in before.items():
            if (directory / name).read_bytes() != content:
                raise MigrationError(f"yeniden kurulan Gold {name} farklı çıktı")
    except BaseException:
        if directory.exists():
            shutil.rmtree(directory)
        legacy.rename(directory)
        raise
    shutil.rmtree(legacy)


def migrate(repo_root: Path, *, apply: bool) -> MigrationReport:
    repo_root = repo_root.resolve()
    report = MigrationReport()
    migrated: set[str] = set()
    for directory in find_silver_directories(repo_root):
        relative = directory.relative_to(repo_root).as_posix()
        if not (directory / LEGACY_OBSERVATIONS).is_file():
            if (directory / SILVER_OBSERVATIONS).is_file():
                report.silver_already_parquet.append(relative)
            continue
        try:
            columns, _ = _legacy_rows(directory)
            if columns == SILVER_COLUMNS:
                files = convert_silver(repo_root, directory)
                if apply:
                    _swap_in(directory, files)
                report.silver_migrated.append(relative)
            else:
                if apply:
                    rebuild_evds_from_bronze(repo_root, directory)
                report.rebuilt_from_bronze.append(relative)
        except (MigrationError, MedallionError, OSError, ValueError, KeyError) as exc:
            report.failures[relative] = str(exc)
            continue
        migrated.add(relative)

    for directory, manifest in _gold_dependents(repo_root, migrated):
        relative = directory.relative_to(repo_root).as_posix()
        if apply:
            try:
                rebuild_gold(repo_root, directory, manifest)
            except (MigrationError, MedallionError, OSError, KeyError) as exc:
                report.failures[relative] = str(exc)
                continue
        report.gold_rebuilt.append(relative)
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CSV Silver snapshot'larını Parquet'e taşı")
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--apply", action="store_true", help="Yaz; yoksa yalnız planı göster")
    args = parser.parse_args(argv)
    report = migrate(args.repo_root, apply=args.apply)
    print(json.dumps({"applied": args.apply, **report.as_dict()}, ensure_ascii=False, indent=2))
    return 1 if report.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
