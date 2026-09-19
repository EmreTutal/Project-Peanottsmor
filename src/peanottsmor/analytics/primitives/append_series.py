"""Generic, domain-neutral column append by an existing table key."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class AppendSeriesError(ValueError):
    """The append would overwrite a parent cell or leave a requested gap."""

    reason: Literal["column_exists", "value_missing"]
    details: tuple[str, ...]


def append_columns_by_key(
    parent_rows: tuple[dict[str, object], ...],
    *,
    keys: tuple[str, ...],
    values_by_key: dict[str, dict[str, object]],
    added_columns: tuple[str, ...],
) -> list[dict[str, object]]:
    """Append complete keyed values while preserving every parent cell.

    The caller owns key extraction, source resolution and domain-specific error
    wording. This primitive owns the invariant shared by generic catalog joins,
    KFE and Q21: no overwrite, no missing requested cell, stable row order.
    """

    if len(keys) != len(parent_rows):
        raise ValueError("keys and parent_rows must have the same length")
    existing = tuple(name for name in added_columns if parent_rows and name in parent_rows[0])
    if existing:
        raise AppendSeriesError("column_exists", existing)
    missing = tuple(
        f"{key}:{name}"
        for key in keys
        for name in added_columns
        if values_by_key.get(key, {}).get(name) is None
    )
    if missing:
        raise AppendSeriesError("value_missing", missing)

    output: list[dict[str, object]] = []
    for key, parent in zip(keys, parent_rows, strict=True):
        enriched = dict(parent)
        enriched.update({name: values_by_key[key][name] for name in added_columns})
        output.append(enriched)
    return output
