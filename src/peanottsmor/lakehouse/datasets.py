"""Read the dataset registry and pin each file to the bytes actually read.

Nothing here knows what a series means; that is the catalog's job. This module
answers three narrower questions: where a reviewed file is, how it spells the
period it is keyed by, and what hash the bytes had when we opened them.

Integrity is checked against the handoff package's own checksums file rather
than against a hash stored in our registry. Two copies of one hash is two places
to update and one place to disagree -- and the disagreement is silent, which is
how a validator ends up comparing two different files and calling them equal.
The package already ships reviewed hashes; we read those.
"""

from __future__ import annotations

import csv
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import Lock

from ..contracts import DatasetKind, DatasetSnapshot, Frequency, PeriodEncoding
from ..normalization.silver_io import TableReadError, read_table_rows
from ..validation.dataset import file_sha256

DATASETS_RELATIVE = Path("data") / "catalog" / "datasets.csv"

#: Checksum manifests ship with different spellings per package; both are the
#: package's own reviewed artefact, so both are honoured where they sit.
_CHECKSUM_NAMES = ("CHECKSUMS.sha256", "checksums.sha256")

#: Grains where collapsing an observation to its month would merge four
#: observations into one, so the full date stays the period key.
_DATED_GRAINS = frozenset({Frequency.DAILY, Frequency.WEEKLY})


class LakehouseError(RuntimeError):
    """A typed refusal from the storage layer.

    `error_code` reuses the vocabulary the recipes already raise, so a caller
    handles a lakehouse failure the same way it handles a dataset failure.
    """

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


@dataclass(frozen=True)
class DatasetRows:
    """One dataset read into memory, each row tagged with its canonical period."""

    snapshot: DatasetSnapshot
    rows: tuple[dict[str, str], ...]
    periods: tuple[str, ...]
    columns: tuple[str, ...]


def _strip_comments(path: Path) -> list[dict[str, str]]:
    """Read a CSV, skipping the `#` header block our generated files carry."""

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        lines = [line for line in handle if not line.lstrip().startswith("#")]
    return list(csv.DictReader(lines))


def period_key(row: dict[str, str], snapshot: DatasetSnapshot) -> str:
    """Canonical period for one stored row.

    Monthly and quarterly datasets reduce to `YYYY-MM`; weekly and daily ones
    keep the full `YYYY-MM-DD`. Three handoff files spell the period three ways
    and none of them may be rewritten, so the normalisation happens at read time.
    """

    columns = snapshot.period_columns
    if snapshot.period_encoding is PeriodEncoding.YEAR_MONTH_PAIR:
        try:
            return f"{int(row[columns[0]]):04d}-{int(row[columns[1]]):02d}"
        except (KeyError, ValueError) as exc:
            raise LakehouseError(
                "data_precondition_failed",
                f"{snapshot.dataset_id}: donem sutunlari okunamadi ({columns})",
            ) from exc
    raw = (row.get(columns[0]) or "").strip()
    if not raw:
        raise LakehouseError(
            "data_precondition_failed", f"{snapshot.dataset_id}: bos donem degeri"
        )
    if snapshot.period_grain in _DATED_GRAINS:
        return raw
    return raw[:7]


def _verify_integrity(repo_root: Path, relative: str) -> None:
    """Fail unless the file matches the hash its own package published for it.

    A file with no checksums manifest beside it passes. Not every directory
    ships one, and inventing a failure for a missing manifest would block work
    the data team never promised to cover.
    """

    target = (repo_root / relative).resolve()
    for name in _CHECKSUM_NAMES:
        manifest = (repo_root / relative).parent / name
        if not manifest.is_file():
            continue
        for line in manifest.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            expected, listed = line.split(None, 1)
            if (repo_root / listed.strip().lstrip("*")).resolve() != target:
                continue
            if file_sha256(repo_root / relative) != expected:
                raise LakehouseError(
                    "data_precondition_failed",
                    f"{relative}: paket checksum'i tutmuyor",
                )
            return


def _table_rows(repo_root: Path, snapshot: DatasetSnapshot) -> tuple[tuple[str, ...], list[dict[str, str]]]:
    """A registered data file (reviewed CSV or Parquet Silver) as text rows."""

    try:
        return read_table_rows(repo_root / snapshot.relative_path)
    except TableReadError as exc:
        raise LakehouseError(
            "data_precondition_failed", f"{snapshot.dataset_id}: {exc}"
        ) from exc


def _coverage(repo_root: Path, snapshot: DatasetSnapshot) -> tuple[str | None, str | None]:
    _, rows = _table_rows(repo_root, snapshot)
    periods = sorted({period_key(row, snapshot) for row in rows})
    return (periods[0], periods[-1]) if periods else (None, None)


class DatasetRegistry(Mapping[str, DatasetSnapshot]):
    """Every registered dataset; each file pinned when it is first used.

    The registry rows are read and validated up front, so a malformed entry
    still fails the load. The file itself -- present, matching its package's
    checksum, hashed, its coverage read -- is pinned on first access and kept
    for the life of the registry. Pinning all ~41k acquired files up front
    made every process's first `lakehouse` call take minutes while it read
    one series; now it reads the files it uses. Nothing is left out: every
    registered id is here, and iterating `values()`/`items()` pins them all.
    """

    def __init__(self, repo_root: Path, entries: dict[str, dict[str, object]]) -> None:
        self._repo_root = repo_root
        self._entries = entries
        self._pinned: dict[str, DatasetSnapshot] = {}
        self._lock = Lock()

    def __getitem__(self, dataset_id: str) -> DatasetSnapshot:
        with self._lock:
            snapshot = self._pinned.get(dataset_id)
            if snapshot is None:
                snapshot = _pin(self._repo_root, self._entries[dataset_id])
                self._pinned[dataset_id] = snapshot
            return snapshot

    def __contains__(self, dataset_id: object) -> bool:
        return dataset_id in self._entries

    def __iter__(self) -> Iterator[str]:
        return iter(self._entries)

    def __len__(self) -> int:
        return len(self._entries)


def _pin(repo_root: Path, fields: dict[str, object]) -> DatasetSnapshot:
    """The registry entry bound to the bytes on disk now.

    The hash is taken here rather than declared in `datasets.csv`, so a file
    edited without regenerating the registry produces a different snapshot id
    instead of quietly keeping the old one.
    """

    dataset_id = str(fields["dataset_id"])
    relative = str(fields["relative_path"])
    if not (repo_root / relative).is_file():
        raise LakehouseError(
            "data_precondition_failed", f"{dataset_id}: dosya yok ({relative})"
        )
    _verify_integrity(repo_root, relative)
    snapshot = DatasetSnapshot.model_validate(
        {**fields, "sha256": file_sha256(repo_root / relative)}
    )
    start, end = _coverage(repo_root, snapshot)
    return snapshot.model_copy(update={"coverage_start": start, "coverage_end": end})


def load_datasets(repo_root: Path) -> DatasetRegistry:
    """Every registered dataset. One registry per resolved root, so `Path('.')`
    and its absolute spelling share the files already pinned."""

    return _load_registry(repo_root.resolve())


@lru_cache(maxsize=8)
def _load_registry(repo_root: Path) -> DatasetRegistry:
    path = repo_root / DATASETS_RELATIVE
    if not path.is_file():
        raise LakehouseError(
            "data_precondition_failed",
            f"Veri kumesi kaydi bulunamadi: {DATASETS_RELATIVE.as_posix()}",
        )

    paths = [path]
    from ..catalog.acquired import DATASETS_NAME, active_acquired_paths

    acquired = active_acquired_paths(repo_root)
    if DATASETS_NAME in acquired:
        paths.append(acquired[DATASETS_NAME])

    entries: dict[str, dict[str, object]] = {}
    rows = [row for registry_path in paths for row in _strip_comments(registry_path)]
    for row in rows:
        dataset_id = (row.get("dataset_id") or "").strip()
        if not dataset_id:
            continue
        if dataset_id in entries:
            raise LakehouseError(
                "data_precondition_failed", f"{dataset_id}: birden fazla dataset kaydı var"
            )
        relative = (row.get("relative_path") or "").strip()

        try:
            kind = DatasetKind((row.get("kind") or "").strip())
            encoding = PeriodEncoding((row.get("period_encoding") or "").strip())
            grain = Frequency((row.get("period_grain") or "").strip())
        except ValueError as exc:
            raise LakehouseError(
                "data_precondition_failed", f"{dataset_id}: kayit alani taninmiyor ({exc})"
            ) from exc

        entity_column = (row.get("entity_column") or "").strip() or None
        if kind is DatasetKind.PANEL and entity_column is None:
            raise LakehouseError(
                "data_precondition_failed",
                f"{dataset_id}: panel olarak kayitli ama entity_column bos",
            )

        entries[dataset_id] = {
            "dataset_id": dataset_id,
            "relative_path": relative,
            "kind": kind,
            "period_encoding": encoding,
            "period_columns": tuple(
                part.strip()
                for part in (row.get("period_columns") or "").split("|")
                if part.strip()
            ),
            "period_grain": grain,
            "entity_column": entity_column,
            "aggregate_entities": tuple(
                part.strip()
                for part in (row.get("aggregate_entities") or "").split("|")
                if part.strip()
            ),
        }

    if not entries:
        raise LakehouseError("data_precondition_failed", "Veri kumesi kaydi bos")
    return DatasetRegistry(repo_root, entries)


#: Callers clear the cache after publishing a bundle (`catalog/registration.py`).
load_datasets.cache_clear = _load_registry.cache_clear  # type: ignore[attr-defined]


def read_dataset(repo_root: Path, snapshot: DatasetSnapshot) -> DatasetRows:
    """Load one dataset's rows, in file order, each tagged with its period."""

    columns, row_list = _table_rows(repo_root, snapshot)
    rows = tuple(row_list)
    if not rows:
        raise LakehouseError(
            "data_precondition_failed", f"{snapshot.dataset_id}: tablo bos"
        )
    periods = tuple(period_key(row, snapshot) for row in rows)
    if snapshot.kind is DatasetKind.PANEL:
        assert snapshot.entity_column is not None
        seen: set[tuple[str, str]] = set()
        for row, period in zip(rows, periods, strict=True):
            entity = (row.get(snapshot.entity_column) or "").strip()
            key = (period, entity)
            if not entity:
                raise LakehouseError(
                    "data_precondition_failed",
                    f"{snapshot.dataset_id}: bos panel varlik anahtari ({period})",
                )
            if key in seen:
                raise LakehouseError(
                    "data_precondition_failed",
                    f"{snapshot.dataset_id}: yinelenen panel anahtari {key}",
                )
            seen.add(key)
    return DatasetRows(
        snapshot=snapshot,
        rows=rows,
        periods=periods,
        columns=columns,
    )
