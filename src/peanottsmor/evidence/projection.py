"""The shape of a produced table, without the table.

`inspect_artifact` exists because a run sometimes has to decide what to do next
from what the previous step actually produced — how many rows survived, whether
a month is missing, whether a column came back empty. The obvious way to answer
that is to hand the rows over, and that is exactly what must not happen: rows in
the decision context become numbers in a prose answer that no verifier ever
recomputed.

So this module returns a *projection*: counts, names, dtypes, coverage. It is
derived from the published version, never from a recipe's in-memory state, and
it carries its own `projection_sha256` so the context manifest can pin what the
step was shown. The same artifact version always yields the same hash — dtype
inference and gap detection are total and deterministic, with no dependency on
row order beyond the months themselves.
"""

from __future__ import annotations

import hashlib
import json
import re
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import ActiveArtifactRef, ScriptRef
from ..scripts.registry import canonical_json
from .artifacts import ArtifactStore, LoadedArtifact

#: A cell is a null when it is absent or blank. CSV has no other null.
_MONTH = re.compile(r"^\d{4}-\d{2}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_INTEGER = re.compile(r"^-?\d+$")


class ColumnProjection(BaseModel):
    """One column's name, inferred type and how often it is empty."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    dtype: str = Field(min_length=1)
    null_count: int = Field(ge=0)


class MonthCoverage(BaseModel):
    """The period the table spans, and the months missing inside it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    column: str = Field(min_length=1)
    start: str = Field(pattern=r"^\d{4}-\d{2}$")
    end: str = Field(pattern=r"^\d{4}-\d{2}$")
    gaps: tuple[str, ...] = ()


class ArtifactProjection(BaseModel):
    """What a step may learn about a table it did not produce.

    There is no row field and there will not be one. Anything a step needs from
    the values themselves goes through a registered recipe, so that the number
    it produces has a verifier behind it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    parent_version: int | None = None
    #: The script that wrote the version, or `None` with `tool` naming the
    #: public tool that did. Mirrors `LoadedArtifact`.
    producer: ScriptRef | None
    tool: str | None = None
    row_count: int = Field(ge=0)
    columns: tuple[ColumnProjection, ...] = ()
    month_coverage: MonthCoverage | None = None
    #: The published table's own bytes. `dataset_sha256` is a different thing:
    #: the input dataset the run was pinned to, copied from `evidence.json`.
    table_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    dataset_sha256: str | None = None
    projection_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


def _is_null(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _dtype(values: list[str]) -> str:
    """Infer a column type from its non-null cells.

    Ordered from the most specific reading to the least, so a month column is
    never reported as text just because months happen to be strings. A column
    with nothing in it is `empty` rather than a guess.
    """

    if not values:
        return "empty"
    if all(_MONTH.match(value) for value in values):
        return "month"
    if all(_DATE.match(value) for value in values):
        return "date"
    if all(_INTEGER.match(value) for value in values):
        return "integer"
    try:
        for value in values:
            Decimal(value)
    except (InvalidOperation, ValueError):
        return "text"
    return "decimal"


def _next_month(month: str) -> str:
    year, index = (int(part) for part in month.split("-"))
    return f"{year + 1:04d}-01" if index == 12 else f"{year:04d}-{index + 1:02d}"


def _coverage(
    columns: tuple[ColumnProjection, ...], rows: tuple[dict[str, str], ...]
) -> MonthCoverage | None:
    """Report the period only when exactly one column carries one.

    Two month-shaped columns mean we would be choosing which period the table
    spans, and that choice belongs to whoever wrote the recipe, not here.
    """

    dated = [column for column in columns if column.dtype in ("month", "date")]
    if len(dated) != 1:
        return None
    name = dated[0].name
    months = sorted(
        {
            str(row[name])[:7]
            for row in rows
            if not _is_null(row.get(name))
        }
    )
    if not months:
        return None
    gaps: list[str] = []
    cursor = _next_month(months[0])
    present = set(months)
    while cursor < months[-1]:
        if cursor not in present:
            gaps.append(cursor)
        cursor = _next_month(cursor)
    return MonthCoverage(
        column=name, start=months[0], end=months[-1], gaps=tuple(gaps)
    )


def build_projection(
    loaded: LoadedArtifact,
    *,
    table_sha256: str,
    dataset_sha256: str | None,
    parent_version: int | None,
) -> ArtifactProjection:
    """Describe a loaded artifact without carrying any of its values across."""

    columns = tuple(
        ColumnProjection(
            name=name,
            dtype=_dtype(
                [
                    str(row[name]).strip()
                    for row in loaded.rows
                    if not _is_null(row.get(name))
                ]
            ),
            null_count=sum(1 for row in loaded.rows if _is_null(row.get(name))),
        )
        for name in loaded.columns
    )
    body = {
        "artifact_id": loaded.ref.artifact_id,
        "version": loaded.ref.version,
        "parent_version": parent_version,
        "producer": (
            loaded.producer.model_dump(mode="json")
            if loaded.producer is not None
            else None
        ),
        "row_count": len(loaded.rows),
        "columns": [column.model_dump(mode="json") for column in columns],
        "month_coverage": (
            coverage.model_dump(mode="json")
            if (coverage := _coverage(columns, loaded.rows)) is not None
            else None
        ),
        "table_sha256": table_sha256,
        "dataset_sha256": dataset_sha256,
    }
    if loaded.tool is not None:
        # Added only for a tool table, so a recipe artifact's projection keeps
        # the bytes, and the hash, it had before tool tables could be loaded.
        body["tool"] = loaded.tool
    digest = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
    return ArtifactProjection(**body, projection_sha256=digest)


def project_artifact(
    store: ArtifactStore, ref: ActiveArtifactRef
) -> ArtifactProjection:
    """Load a published version and return its projection.

    `ArtifactStore.load` is reused rather than reading the CSV directly, so the
    table hash recorded at publish time is checked on the way in. A projection
    of a table whose bytes have changed would describe something the run never
    produced.

    Lineage is read from the record too. Deriving it from which version
    directories happen to exist would report a parent for a version that was
    published independently into the same id.
    """

    loaded = store.load(ref)
    version_dir = store.root / ref.artifact_id / f"v{ref.version:04d}"
    result_path = version_dir / "result.json"
    if result_path.is_file():
        result = json.loads(result_path.read_text(encoding="utf-8"))
        table_ref = next(
            item
            for item in result.get("artifacts", [])
            if isinstance(item, dict) and item.get("kind") == "table"
        )
    else:
        # A tool or operator wrote this version; its record is the sidecar.
        record = json.loads((version_dir / "metadata.json").read_text(encoding="utf-8"))
        table_ref = record["table"]
    evidence_path = version_dir / "evidence.json"
    dataset_sha256 = None
    if evidence_path.is_file():
        recorded = json.loads(evidence_path.read_text(encoding="utf-8")).get(
            "dataset_sha256"
        )
        dataset_sha256 = recorded if isinstance(recorded, str) else None
    return build_projection(
        loaded,
        table_sha256=str(table_ref["sha256"]),
        dataset_sha256=dataset_sha256,
        parent_version=loaded.parent.version if loaded.parent is not None else None,
    )
