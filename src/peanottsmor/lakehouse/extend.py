"""Add catalog series to the active table as new columns, keeping every parent cell.

`lakehouse` builds a table from scratch, and one call joins at most two
datasets -- with exactly one series each when they differ. Every series an
`ingest_series` admits from a URL is its own dataset, so "keep this table and
add that series as a new column" could not be expressed: the Acilis demo's
housing loans + loan rate + house price index was refused in one call, and a
URL series could never join a table of more than one other series.

Extending sidesteps the limit without loosening it. Each extension joins the
parent table with one freshly built series table on the month key, so every
step is still a two-sided join, and a table grows one validated step at a
time. The parent is never rewritten: its columns, derived columns, lineage
and column semantics are carried into the next version of the same artifact.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..contracts import ActiveArtifactRef, Frequency, SeriesTable, TableColumn
from ..contracts.operators import DerivedColumn, DerivedTable, OperatorStep
from ..evidence.artifacts import LoadedTable
from .datasets import LakehouseError

ALIGNMENT = "left_join_on_month"
#: The evidence fields every continuation version must keep (the same pair
#: `analytics/_series.py:inherited_runtime_evidence` carries through compute).
#: `dataset_sha256` is deliberately not carried: the table's bytes change.
CARRIED_EVIDENCE = ("runtime_column_semantics", "runtime_series")


@dataclass(frozen=True)
class ParentTable:
    """The active table as an extension needs it, whoever published it.

    A tool publishes `metadata.json` with typed column descriptions; `compute`
    publishes a recipe `result.json` without them. The tool layer builds this
    from either, so the join below has one input shape.
    """

    ref: ActiveArtifactRef
    period_column: str
    columns: tuple[TableColumn, ...]
    derived_columns: tuple[DerivedColumn, ...]
    rows: tuple[dict[str, str | float | bool | None], ...]
    series_ids: tuple[str, ...]
    snapshot_ids: tuple[str, ...]
    lineage: tuple[OperatorStep, ...] = ()


def parent_from_table(loaded: LoadedTable) -> ParentTable:
    """A tool-published version: its own metadata already describes it."""

    metadata = loaded.metadata
    return ParentTable(
        ref=ActiveArtifactRef(artifact_id=metadata.artifact_id, version=metadata.version),
        period_column=metadata.period_column,
        columns=metadata.columns,
        derived_columns=metadata.derived_columns,
        rows=loaded.rows,
        series_ids=metadata.series_ids,
        snapshot_ids=metadata.snapshot_ids,
        lineage=metadata.lineage,
    )


def _month(value: object) -> str:
    text = str(value or "")
    if len(text) < 7 or text[4] != "-":
        raise LakehouseError("data_precondition_failed", f"Ay değeri okunamadı: {value!r}")
    return text[:7]


def _unique_months(periods: tuple[str, ...], *, side: str) -> tuple[str, ...]:
    months = tuple(_month(period) for period in periods)
    if len(set(months)) != len(months):
        raise LakehouseError(
            "join_cardinality_violation",
            f"{side} tabloda aynı ay birden fazla satırda geçiyor; ay anahtarıyla eklenemez",
        )
    return months


def _union(first: tuple[str, ...], second: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys((*first, *second)))


def extend_table(parent: ParentTable, addition: SeriesTable) -> tuple[DerivedTable, int]:
    """The parent table with `addition`'s columns joined on the month.

    Returns the extended table and how many added cells are empty. A month the
    new series does not cover stays NULL -- the same rule `lakehouse` applies to
    a fresh table -- but a series sharing no month with the table is refused,
    since it would add a column of nothing.
    """

    metadata = parent
    if not parent.rows:
        raise LakehouseError("missing_context", "Aktif tablo boş; seri eklenemez")

    parent_columns = {column.name for column in metadata.columns} | {
        column.name for column in metadata.derived_columns
    }
    clashing = [column.name for column in addition.columns if column.name in parent_columns]
    if clashing:
        raise LakehouseError(
            "column_already_exists",
            f"Aktif tabloda zaten var: {', '.join(clashing)}; mevcut sütunun üzerine yazılmaz",
        )
    repeated = [series for series in addition.series_ids if series in metadata.series_ids]
    if repeated:
        raise LakehouseError(
            "column_already_exists", f"Seri aktif tabloda zaten var: {', '.join(repeated)}"
        )

    grains = {column.frequency for column in (*metadata.columns, *addition.columns)}
    if grains != {Frequency.MONTHLY}:
        found = ", ".join(sorted(grain.value for grain in grains))
        raise LakehouseError(
            "mixed_grain_unsupported",
            f"Ay anahtarıyla ekleme yalnız aylık seriler için geçerli; bulunan: {found}",
        )

    period_column = metadata.period_column
    parent_periods = tuple(str(row.get(period_column) or "") for row in parent.rows)
    parent_months = _unique_months(parent_periods, side="Aktif")
    added_months = _unique_months(addition.periods, side="Eklenen")
    by_month = dict(zip(added_months, addition.rows, strict=True))
    if not set(parent_months) & set(by_month):
        raise LakehouseError(
            "coverage_incomplete",
            "Eklenen seri aktif tablonun hiçbir ayını kapsamıyor",
        )

    names = tuple(column.name for column in addition.columns)
    rows: list[dict[str, str | float | bool | None]] = []
    missing = 0
    for month, parent_row in zip(parent_months, parent.rows, strict=True):
        source = by_month.get(month, {})
        added = {name: source.get(name) for name in names}
        missing += sum(1 for value in added.values() if value is None)
        rows.append({**parent_row, **added})

    table = DerivedTable(
        period_column=period_column,
        periods=parent_periods,
        source_columns=(*metadata.columns, *addition.columns),
        derived_columns=metadata.derived_columns,
        rows=tuple(rows),
        snapshot_ids=_union(metadata.snapshot_ids, addition.snapshot_ids),
        series_ids=_union(metadata.series_ids, addition.series_ids),
        lineage=metadata.lineage,
    )
    return table, missing


def extension_evidence(
    parent: ParentTable,
    parent_evidence: dict[str, object] | None,
    addition: SeriesTable,
    table: DerivedTable,
    missing: int,
) -> dict[str, object]:
    """The next version's evidence: what was added, and what the parent knew.

    `runtime_column_semantics` is carried because a derived column's unit and
    measure live only there; without it the next `compute` on this version
    could no longer read the parent's own delta columns.
    """

    evidence: dict[str, object] = {
        "extended_from": parent.ref.model_dump(mode="json"),
        "added_series_ids": list(addition.series_ids),
        "added_columns": [column.name for column in addition.columns],
        "alignment": ALIGNMENT,
        "missing_cells": missing,
        "snapshot_ids": list(table.snapshot_ids),
    }
    for key in CARRIED_EVIDENCE:
        value = (parent_evidence or {}).get(key)
        if value:
            evidence[key] = value
    return evidence
