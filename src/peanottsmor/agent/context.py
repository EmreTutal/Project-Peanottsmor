"""Compact active-table context exposed to the planner."""

from __future__ import annotations

from pathlib import Path

from ..analytics.column_semantics import ColumnSemanticsError, derived_semantics
from ..evidence.artifacts import LoadedArtifact

MONTH_COLUMNS = ("month_start", "period")


def _column_semantics_tr(active: LoadedArtifact, repo_root: Path) -> dict[str, dict[str, str]]:
    """`{column: {"olcu_tipi": ..., "birim": ...}}` for every resolvable column.

    Without this the model could see a derived column's *name* but not its
    *measure* -- exactly the gap behind the Q01 mistake: `evds_housing_loan_rate`
    (a level) and `evds_housing_loan_rate_delta` (that level's own change, in
    percentage points) look like two ordinary columns unless something says
    what each one actually is. `catalogue.py`'s `kabul_edilen_olcu_tipleri`
    tells the model which measures an operator accepts; this tells it which
    measure each column *of this table* already has, so a predicate can be
    checked before it is sent rather than after it is refused.
    """

    runtime = active.evidence.get("runtime_column_semantics") if active.evidence else None
    runtime_map = runtime if isinstance(runtime, dict) else None
    semantics: dict[str, dict[str, str]] = {}
    for column in active.columns:
        if column in MONTH_COLUMNS:
            continue
        try:
            resolved = derived_semantics(column, repo_root=repo_root, runtime=runtime_map)
        except ColumnSemanticsError:
            continue
        if resolved is not None:
            semantics[column] = {"olcu_tipi": resolved.stock_or_flow, "birim": resolved.unit}
    return semantics


def active_metadata(
    active: LoadedArtifact | None, *, repo_root: Path | None = None
) -> dict[str, object] | None:
    if active is None:
        return None
    column = next((name for name in MONTH_COLUMNS if name in active.columns), None)
    months = [str(row.get(column, ""))[:7] for row in active.rows] if column else []
    metadata: dict[str, object] = {
        "producer": (
            active.producer.model_dump(mode="json")
            if active.producer is not None
            else {"tool": active.tool}
        ),
        "version": active.ref.version,
        "columns": list(active.columns),
        "start_month": months[0] if months else None,
        "end_month": months[-1] if months else None,
    }
    if repo_root is not None:
        metadata["column_semantics"] = _column_semantics_tr(active, repo_root)
    return metadata
