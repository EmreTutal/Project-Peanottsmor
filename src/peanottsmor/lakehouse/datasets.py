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


def _verify_integrity(
    repo_root: Path,
    relative: str,
    *,
    hash_cache: dict[Path, str] | None = None,
    checksum_cache: dict[Path, tuple[tuple[str, Path], ...]] | None = None,
) -> str | None:
    """Fail unless the file matches the hash its own package published for it.

    A file with no checksums manifest beside it passes. Not every directory
    ships one, and inventing a failure for a missing manifest would block work
    the data team never promised to cover. Returns the file's own hash when
    computed here, so a caller that needs it too (`load_datasets` building
    `DatasetSnapshot.sha256`) does not hash the same bytes a second time.
    """

    target = (repo_root / relative).resolve()
    parent = target.parent
    entries: tuple[tuple[str, Path], ...]
    if checksum_cache is not None and parent in checksum_cache:
        entries = checksum_cache[parent]
    else:
        parsed: list[tuple[str, Path]] = []
        for name in _CHECKSUM_NAMES:
            manifest = parent / name
            if not manifest.is_file():
                continue
            for line in manifest.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                expected, listed = line.split(None, 1)
                parsed.append(
                    (expected, (repo_root / listed.strip().lstrip("*")).resolve())
                )
        entries = tuple(parsed)
        if checksum_cache is not None:
            checksum_cache[parent] = entries
    for expected, listed in entries:
        if listed != target:
            continue
        actual = file_sha256(target)
        if hash_cache is not None:
            hash_cache[target] = actual
        if actual != expected:
            raise LakehouseError(
                "data_precondition_failed",
                f"{relative}: paket checksum'i tutmuyor",
            )
        return actual
    return None


def _table_rows(repo_root: Path, snapshot: DatasetSnapshot) -> tuple[tuple[str, ...], list[dict[str, str]]]:
    """A registered data file (reviewed CSV or Parquet Silver) as text rows."""

    try:
        return read_table_rows(repo_root / snapshot.relative_path)
    except TableReadError as exc:
        raise LakehouseError(
            "data_precondition_failed", f"{snapshot.dataset_id}: {exc}"
        ) from exc


def dataset_coverage(repo_root: Path, snapshot: DatasetSnapshot) -> tuple[str | None, str | None]:
    """The first and last period this dataset's file actually contains.

    Reads every row to find it, so it is deliberately not part of
    `load_datasets` (which used to call this for every registered dataset --
    fine at ~120 datasets, but a full-row scan of the whole corpus once the
    catalog holds tens of thousands: 7M EVDS rows alone). `SeriesMeta`'s own
    `coverage_start`/`coverage_end` -- the reviewed, declared coverage every
    binding and resolution check actually reads -- is unaffected; call this
    only when a dataset's own file-level extent is specifically wanted.
    """

    _, rows = _table_rows(repo_root, snapshot)
    periods = sorted({period_key(row, snapshot) for row in rows})
    return (periods[0], periods[-1]) if periods else (None, None)


class DatasetRegistry(Mapping[str, DatasetSnapshot]):
    """Every registered dataset; each file pinned when it is first used.

    The registry rows are read and validated up front, so a malformed entry
    still fails the load. The file itself -- present, matching its package's
    checksum, hashed -- is pinned on first access and kept for the life of
    the registry. Pinning all ~41k acquired files up front made every
    process's first `lakehouse` call take minutes while it read one series;
    now it reads the files it uses. Nothing is left out: every registered id
    is here, and iterating `values()`/`items()` pins them all.

    A session layer (`catalog/session.py`) is a registry over its own rows
    with the core registry as `base`: core ids resolve through the core, so
    the files it already pinned are not hashed again.
    """

    def __init__(
        self,
        repo_root: Path,
        entries: dict[str, dict[str, object]],
        *,
        base: "DatasetRegistry | None" = None,
    ) -> None:
        self._repo_root = repo_root
        self._entries = entries
        self._base = base
        self._pinned: dict[str, DatasetSnapshot] = {}
        self._checksums: dict[Path, tuple[tuple[str, Path], ...]] = {}
        self._lock = Lock()

    def __getitem__(self, dataset_id: str) -> DatasetSnapshot:
        if self._base is not None and dataset_id not in self._entries:
            return self._base[dataset_id]
        with self._lock:
            snapshot = self._pinned.get(dataset_id)
            if snapshot is None:
                snapshot = _pin(self._repo_root, self._entries[dataset_id], self._checksums)
                self._pinned[dataset_id] = snapshot
            return snapshot

    def __contains__(self, dataset_id: object) -> bool:
        return dataset_id in self._entries or (
            self._base is not None and dataset_id in self._base
        )

    def __iter__(self) -> Iterator[str]:
        if self._base is not None:
            yield from self._base
        yield from self._entries

    def __len__(self) -> int:
        return len(self._entries) + (len(self._base) if self._base is not None else 0)


def _pin(
    repo_root: Path,
    fields: dict[str, object],
    checksum_cache: dict[Path, tuple[tuple[str, Path], ...]],
) -> DatasetSnapshot:
    """The registry entry bound to the bytes on disk now.

    The hash is taken here rather than declared in `datasets.csv`, so a file
    edited without regenerating the registry produces a different snapshot id
    instead of quietly keeping the old one. Coverage is not read here: see
    `dataset_coverage`.
    """

    dataset_id = str(fields["dataset_id"])
    relative = str(fields["relative_path"])
    if not (repo_root / relative).is_file():
        raise LakehouseError(
            "data_precondition_failed", f"{dataset_id}: dosya yok ({relative})"
        )
    checked = _verify_integrity(repo_root, relative, checksum_cache=checksum_cache)
    return DatasetSnapshot.model_validate(
        {**fields, "sha256": checked or file_sha256(repo_root / relative)}
    )


def _registry_entries(
    rows: list[dict[str, str]], known: Mapping[str, object] | None = None
) -> dict[str, dict[str, object]]:
    """Validated registry rows; a duplicate id -- within `rows` or against
    `known` -- stops the load."""

    entries: dict[str, dict[str, object]] = {}
    for row in rows:
        dataset_id = (row.get("dataset_id") or "").strip()
        if not dataset_id:
            continue
        if dataset_id in entries or (known is not None and dataset_id in known):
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
    return entries


@lru_cache(maxsize=8)
def _load_core_registry(repo_root: Path) -> DatasetRegistry:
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

    rows = [row for registry_path in paths for row in _strip_comments(registry_path)]
    entries = _registry_entries(rows)
    if not entries:
        raise LakehouseError("data_precondition_failed", "Veri kumesi kaydi bos")
    return DatasetRegistry(repo_root, entries)


@lru_cache(maxsize=16)
def _load_session_registry(
    repo_root: Path, session_key: tuple[str, str]
) -> DatasetRegistry:
    """Core datasets plus the active session's (`catalog/session.py`)."""

    from ..catalog.acquired import DATASETS_NAME, session_acquired_paths

    core = _load_core_registry(repo_root)
    path = session_acquired_paths(repo_root).get(DATASETS_NAME)
    if path is None:
        return core
    entries = _registry_entries(list(_strip_comments(path)), known=core)
    return DatasetRegistry(repo_root, entries, base=core)


def load_datasets(repo_root: Path) -> DatasetRegistry:
    """Every registered dataset, plus the active session's temporary ones.

    One registry per resolved root, so `Path('.')` and its absolute spelling
    share the files already pinned.
    """

    from ..catalog.acquired import session_layer_key

    root = repo_root.resolve()
    key = session_layer_key(root)
    if key is None or not key[1]:
        return _load_core_registry(root)
    return _load_session_registry(root, key)


def _clear_dataset_caches() -> None:
    _load_core_registry.cache_clear()
    _load_session_registry.cache_clear()


#: Callers clear the cache after publishing a bundle (`catalog/registration.py`).
load_datasets.cache_clear = _clear_dataset_caches  # type: ignore[attr-defined]


def _validate_panel_keys(dataset: DatasetRows) -> None:
    """`(period, entity)` must be unique -- the axis a panel is actually keyed on.

    Run this on the rows a single series will actually be read from. A file
    holding several series (`filter_rows` below) legitimately repeats
    `(period, entity)` once per series before filtering; checking the
    unfiltered file would reject every multi-series panel outright.
    """

    snapshot = dataset.snapshot
    assert snapshot.entity_column is not None
    seen: set[tuple[str, str]] = set()
    for row, period in zip(dataset.rows, dataset.periods, strict=True):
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


def read_dataset(repo_root: Path, snapshot: DatasetSnapshot) -> DatasetRows:
    """Load one dataset's rows, in file order, each tagged with its period.

    Does not itself enforce panel-key uniqueness: a file bound to more than
    one series is expected to repeat `(period, entity)` once per series until
    `filter_rows` selects one series' rows. A caller reading a dataset it
    knows is single-series in full (no row filter will ever apply) should
    call `filter_rows(dataset, "", "")` to get that check for free.
    """

    columns, row_list = _table_rows(repo_root, snapshot)
    rows = tuple(row_list)
    if not rows:
        raise LakehouseError(
            "data_precondition_failed", f"{snapshot.dataset_id}: tablo bos"
        )
    periods = tuple(period_key(row, snapshot) for row in rows)
    return DatasetRows(
        snapshot=snapshot,
        rows=rows,
        periods=periods,
        columns=columns,
    )


def filter_rows(dataset: DatasetRows, column: str, value: str) -> DatasetRows:
    """Select one series' own rows from a (possibly multi-series) dataset.

    Empty `column` is a no-op selection: the caller is asserting the whole
    file already belongs to one series. Either way, the panel-key uniqueness
    check (`_validate_panel_keys`) runs on the *result* -- on the true keyed
    axis, not on a multi-series file's necessarily-repeating raw rows.
    """

    if not column:
        selected = dataset
    else:
        if column not in dataset.columns:
            raise LakehouseError(
                "data_precondition_failed",
                f"{dataset.snapshot.dataset_id}: satır seçici sütun yok ({column})",
            )
        indices = [
            index for index, row in enumerate(dataset.rows) if row.get(column) == value
        ]
        if not indices:
            raise LakehouseError(
                "data_precondition_failed",
                f"{dataset.snapshot.dataset_id}: satır seçici hiçbir satır seçmedi "
                f"({column}={value!r})",
            )
        selected = DatasetRows(
            snapshot=dataset.snapshot,
            rows=tuple(dataset.rows[i] for i in indices),
            periods=tuple(dataset.periods[i] for i in indices),
            columns=dataset.columns,
        )

    # One series, one row per period even when the whole file is selected:
    # otherwise the wide table silently lets file order pick the value.
    if selected.snapshot.kind is DatasetKind.SERIES and len(set(selected.periods)) != len(
        selected.periods
    ):
        selector = f"{column}={value!r} seçiminde " if column else ""
        raise LakehouseError(
            "data_precondition_failed",
            f"{dataset.snapshot.dataset_id}: {selector}yinelenen dönem var",
        )

    if selected.snapshot.kind is DatasetKind.PANEL:
        _validate_panel_keys(selected)
    return selected
