"""Bind a registered `series_id` to the column that actually holds its numbers.

`catalog/resolve.py` turns a phrase into an id and refuses when it may not be
used. That is where the four verdicts live. This module handles what happens
next, and it needs a refusal the resolver never had to make:

    registered, `ready`, covers the months -- and still not readable,
    because no file in this repository carries it.

That is not `none` and not `blocked`. The series is fine; our storage does not
have it yet. Today the case is empty -- every `ready` series has a binding -- but
the registry and the handoff packages grow on different schedules, so the day a
reviewer marks a new series `ready` before the column exists, this must be a
named refusal rather than a `KeyError` three layers down.

Column naming: a produced table names its columns after the series id, not after
the stored column. Two datasets legitimately use the same column name for
different series -- `total_credit_try_million` is in both the monthly and the
weekly BDDK file -- and copying source names would let one silently shadow the
other inside a single table.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..contracts import DatasetSnapshot, SeriesBinding, SeriesMeta
from ..normalization.silver_io import TableReadError, table_holds_multiple_series
from .datasets import LakehouseError, load_datasets

BINDINGS_RELATIVE = Path("data") / "catalog" / "series_bindings.csv"

_UNSAFE = re.compile(r"[^0-9a-z]+")


def column_name(series_id: str) -> str:
    """Table column name for a series. Deterministic, collision-free, snake_case."""

    return _UNSAFE.sub("_", series_id.lower()).strip("_")


@dataclass(frozen=True)
class BoundSeries:
    """A series, its reviewed metadata, and the exact bytes it will be read from."""

    meta: SeriesMeta
    snapshot: DatasetSnapshot
    source_column: str
    #: Non-empty when `snapshot`'s file holds more than this one series and
    #: the rows must be selected before anything reads them; see
    #: `SeriesBinding.row_filter_column` and `lakehouse.datasets.filter_rows`.
    row_filter_column: str = ""
    row_filter_value: str = ""

    @property
    def series_id(self) -> str:
        return self.meta.series_id

    @property
    def name(self) -> str:
        return column_name(self.meta.series_id)


@lru_cache(maxsize=4)
def _load_core_bindings(repo_root: Path) -> dict[str, SeriesBinding]:
    """Read `series_id -> (dataset, column)`.

    A duplicate id stops the load. Two bindings for one series would make the
    numbers depend on file order, which is exactly the ambiguity the two
    `bddk.housing_loans.*` series were split apart to avoid.
    """

    path = repo_root / BINDINGS_RELATIVE
    if not path.is_file():
        raise LakehouseError(
            "data_precondition_failed",
            f"Seri baglama dosyasi bulunamadi: {BINDINGS_RELATIVE.as_posix()}",
        )
    paths = [path]
    from ..catalog.acquired import BINDINGS_NAME, active_acquired_paths

    acquired = active_acquired_paths(repo_root)
    if BINDINGS_NAME in acquired:
        paths.append(acquired[BINDINGS_NAME])
    rows: list[dict[str, str]] = []
    for binding_path in paths:
        with binding_path.open("r", encoding="utf-8-sig", newline="") as handle:
            rows.extend(
                csv.DictReader(
                    [line for line in handle if not line.lstrip().startswith("#")]
                )
            )

    bindings: dict[str, SeriesBinding] = {}
    for row in rows:
        series_id = (row.get("series_id") or "").strip()
        if not series_id:
            continue
        if series_id in bindings:
            raise LakehouseError(
                "data_precondition_failed", f"{series_id}: birden fazla baglama var"
            )
        bindings[series_id] = _binding(series_id, row)
    if not bindings:
        raise LakehouseError("data_precondition_failed", "Seri baglama dosyasi bos")
    return bindings


def _binding(series_id: str, row: dict[str, str]) -> SeriesBinding:
    return SeriesBinding(
        series_id=series_id,
        dataset_id=(row.get("dataset_id") or "").strip(),
        column=(row.get("column") or "").strip(),
        row_filter_column=(row.get("row_filter_column") or "").strip(),
        row_filter_value=(row.get("row_filter_value") or "").strip(),
        recompute_dataset_id=(row.get("recompute_dataset_id") or "").strip(),
        recompute_column=(row.get("recompute_column") or "").strip(),
        notes=(row.get("notes") or "").strip(),
    )


@lru_cache(maxsize=16)
def _load_session_bindings(
    repo_root: Path, session_key: tuple[str, str]
) -> dict[str, SeriesBinding]:
    """Core bindings plus the active session's (`catalog/session.py`)."""

    from ..catalog.acquired import BINDINGS_NAME, session_acquired_paths

    core = _load_core_bindings(repo_root)
    path = session_acquired_paths(repo_root).get(BINDINGS_NAME)
    if path is None:
        return core
    merged = dict(core)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            series_id = (row.get("series_id") or "").strip()
            if not series_id:
                continue
            if series_id in merged:
                raise LakehouseError(
                    "data_precondition_failed", f"{series_id}: birden fazla baglama var"
                )
            merged[series_id] = _binding(series_id, row)
    return merged


def load_bindings(repo_root: Path) -> dict[str, SeriesBinding]:
    """Every binding, plus the active session's temporary ones."""

    from ..catalog.acquired import session_layer_key

    key = session_layer_key(repo_root)
    if key is None or not key[1]:
        return _load_core_bindings(repo_root)
    return _load_session_bindings(repo_root, key)


def _clear_binding_caches() -> None:
    _load_core_bindings.cache_clear()
    _load_session_bindings.cache_clear()


load_bindings.cache_clear = _clear_binding_caches  # type: ignore[attr-defined]


def _covers(meta: SeriesMeta, period: tuple[str, str]) -> bool:
    start, end = period
    if meta.coverage_start is None or meta.coverage_end is None:
        return False
    return meta.coverage_start <= start and meta.coverage_end >= end


def bind_series(
    series_ids: tuple[str, ...],
    *,
    catalog: tuple[SeriesMeta, ...],
    repo_root: Path,
    period: tuple[str, str] | None = None,
) -> tuple[BoundSeries, ...]:
    """Resolve every id to a readable column, or refuse with the reason.

    Refusals are checked in the order a reader would ask them: does the series
    exist, may it be used, do we have it, does it reach the months requested.
    Reporting "we do not store it" for a series a reviewer rejected would hide
    the reviewed reason behind an accident of our storage.
    """

    if not series_ids:
        raise LakehouseError("arguments_invalid", "En az bir series_id gerekli")
    duplicates = sorted({sid for sid in series_ids if series_ids.count(sid) > 1})
    if duplicates:
        raise LakehouseError(
            "arguments_invalid", f"Tekrarlanan series_id: {', '.join(duplicates)}"
        )

    known = {meta.series_id: meta for meta in catalog}
    bindings = load_bindings(repo_root)
    snapshots = load_datasets(repo_root)

    bound: list[BoundSeries] = []
    for series_id in series_ids:
        meta = known.get(series_id)
        if meta is None:
            raise LakehouseError(
                "series_not_registered",
                f"{series_id} katalogda kayitli degil; kimlik yalnizca katalogdan gelir",
            )
        if not meta.status.usable:
            note = f" ({meta.notes[0]})" if meta.notes else ""
            raise LakehouseError(
                "series_not_ready",
                f"{series_id} durumu {meta.status.value}; yayimlanan bir sayiya "
                f"baglanamaz{note}",
            )

        binding = bindings.get(series_id)
        if binding is None:
            raise LakehouseError(
                "series_not_materialised",
                f"{series_id} kayitli ve ready, ancak hicbir veri dosyasina bagli "
                "degil; seri kullanilabilir olsa da bu depoda yok",
            )
        snapshot = snapshots.get(binding.dataset_id)
        if snapshot is None:
            raise LakehouseError(
                "series_not_materialised",
                f"{series_id}: baglandigi veri kumesi kayitli degil "
                f"({binding.dataset_id})",
            )
        if period is not None and not _covers(meta, period):
            raise LakehouseError(
                "data_out_of_range",
                f"{series_id} kapsami {meta.coverage_start}..{meta.coverage_end}; "
                f"istenen donem {period[0]}..{period[1]} disinda kaliyor",
            )
        if not binding.has_row_filter:
            _require_no_row_ambiguity(repo_root, series_id, snapshot)
        bound.append(
            BoundSeries(
                meta=meta,
                snapshot=snapshot,
                source_column=binding.column,
                row_filter_column=binding.row_filter_column,
                row_filter_value=binding.row_filter_value,
            )
        )
    return tuple(bound)


def _require_no_row_ambiguity(
    repo_root: Path, series_id: str, snapshot: DatasetSnapshot
) -> None:
    """Refuse a selector-less binding onto a file that holds several series.

    A file packing many series together (an EVDS datagroup parquet, a BDDK
    weekly/FinTürk file) still carries a `series_id` column even for a
    single-series file -- see `lakehouse.promotion._observations` -- so the
    real signal is more than one *distinct* value in it. Reading such a file
    without a row selector does not fail loudly -- it silently returns
    whichever series' row happens to win the last-value merge for each
    period. This check turns that into a refusal at bind time, before any
    number is produced.
    """

    path = repo_root / snapshot.relative_path
    try:
        ambiguous = table_holds_multiple_series(path)
    except TableReadError as exc:
        raise LakehouseError(
            "data_precondition_failed", f"{series_id}: dosya şeması okunamadı: {exc}"
        ) from exc
    if ambiguous:
        raise LakehouseError(
            "data_precondition_failed",
            f"{series_id}: çok serili dosyada satır seçicisi yok "
            f"({snapshot.dataset_id})",
        )
