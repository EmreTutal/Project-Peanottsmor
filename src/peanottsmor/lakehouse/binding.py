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
from datetime import date
from pathlib import Path
from typing import Sequence

from ..contracts import DatasetSnapshot, SeriesBinding, SeriesMeta
from .datasets import LakehouseError, load_datasets
from .freshness import (
    FreshnessAssessment,
    assess_freshness,
    current_as_of,
    record_assessment,
)

BINDINGS_RELATIVE = Path("data") / "catalog" / "series_bindings.csv"
BINDINGS_ACQUIRED_RELATIVE = Path("data") / "catalog" / "series_bindings_acquired.csv"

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
    freshness: FreshnessAssessment | None = None

    @property
    def series_id(self) -> str:
        return self.meta.series_id

    @property
    def name(self) -> str:
        return column_name(self.meta.series_id)


def load_bindings(
    repo_root: Path, *, require_rows: bool = True
) -> dict[str, SeriesBinding]:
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
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(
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
        bindings[series_id] = SeriesBinding(
            series_id=series_id,
            dataset_id=(row.get("dataset_id") or "").strip(),
            column=(row.get("column") or "").strip(),
            recompute_dataset_id=(row.get("recompute_dataset_id") or "").strip(),
            recompute_column=(row.get("recompute_column") or "").strip(),
            notes=(row.get("notes") or "").strip(),
        )

    acquired_path = repo_root / BINDINGS_ACQUIRED_RELATIVE
    if acquired_path.is_file():
        with acquired_path.open("r", encoding="utf-8-sig", newline="") as handle:
            acquired_rows = list(
                csv.DictReader(
                    [line for line in handle if not line.lstrip().startswith("#")]
                )
            )
        for row in acquired_rows:
            series_id = (row.get("series_id") or "").strip()
            if not series_id:
                continue
            if series_id in bindings:
                raise LakehouseError(
                    "data_precondition_failed",
                    f"{series_id}: birden fazla baglama var (incelenmis ve edinilmis cakismasi)",
                )
            bindings[series_id] = SeriesBinding(
                series_id=series_id,
                dataset_id=(row.get("dataset_id") or "").strip(),
                column=(row.get("column") or "").strip(),
                recompute_dataset_id=(row.get("recompute_dataset_id") or "").strip(),
                recompute_column=(row.get("recompute_column") or "").strip(),
                notes=(row.get("notes") or "").strip(),
            )

    if not bindings and require_rows:
        raise LakehouseError("data_precondition_failed", "Seri baglama dosyasi bos")
    return bindings


def load_bindings_if_any(repo_root: Path) -> dict[str, SeriesBinding]:
    """Every declared binding, accepting that there may be none yet.

    Same reader, same refusals for a malformed or colliding file; only the
    "no rows at all" case is allowed through. A dataset being registered for
    the first time has no binding yet by definition, and its schema snapshot
    is built before that row is written.
    """

    return load_bindings(repo_root, require_rows=False)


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
    as_of_date: date | str | None = None,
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

        # Staleness is judged against the run's own reference date. A caller may
        # name one; otherwise the running run's date is used, so a series read
        # from deep inside a recipe is checked as thoroughly as one read here.
        # Outside a run and with no date given there is nothing to judge
        # against, and inventing one from the wall clock would make the verdict
        # depend on when the answer happened to be replayed.
        effective_as_of = as_of_date if as_of_date is not None else current_as_of()
        freshness_info = None
        if effective_as_of is not None:
            freshness_info = assess_freshness(
                repo_root,
                binding.dataset_id,
                as_of_date=effective_as_of,
                last_period=meta.coverage_end,
            )
            record_assessment(freshness_info)

        bound.append(
            BoundSeries(
                meta=meta,
                snapshot=snapshot,
                source_column=binding.column,
                freshness=freshness_info,
            )
        )
    return tuple(bound)


def table_freshness_caveats(bound: Sequence[BoundSeries]) -> tuple[str, ...]:
    """Collect distinct Turkish freshness caveats from bound series whose dataset is stale."""
    caveats: list[str] = []
    for s in bound:
        if s.freshness is not None and s.freshness.is_stale and s.freshness.caveat_tr:
            caveats.append(s.freshness.caveat_tr)
    return tuple(dict.fromkeys(caveats))
