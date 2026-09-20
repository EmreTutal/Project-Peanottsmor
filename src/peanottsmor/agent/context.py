"""Compact active-table context exposed to the planner."""

from __future__ import annotations

from ..evidence.artifacts import LoadedArtifact


MONTH_COLUMNS = ("month_start", "period")


def active_metadata(active: LoadedArtifact | None) -> dict[str, object] | None:
    if active is None:
        return None
    column = next((name for name in MONTH_COLUMNS if name in active.columns), None)
    months = [str(row.get(column, ""))[:7] for row in active.rows] if column else []
    return {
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
