"""What every operator shares: the refusals, the naming, and the append.

An operator is small -- one arithmetic rule over one column -- and almost all of
what it must get right is not the arithmetic. It must refuse a column that is
not there, refuse to overwrite one that is, carry the snapshot ids across, keep
its input, and record what it did precisely enough that a verifier can restate
the formula without calling it. Leaving those five to each operator is how the
fourth one quietly skips the fifth.

So `append_derived_column` is the only way an operator returns a table. It does
the copying, the lineage and the column-order bookkeeping; the operator hands it
a name, a description and a list of values, one per row.

Refusals raise. `ScriptExecutionError` is the existing convention for internal
scripts (`scripts/spec.py`), and `tools/boundary.py` already classifies anything
carrying an `error_code` -- so an operator refusal crosses the public boundary
the same way a lakehouse refusal does, without either layer learning about the
other.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from ...contracts import (
    DerivedColumn,
    DerivedTable,
    OperatorStep,
    ScriptRef,
    TableColumn,
)
from ...scripts.spec import ScriptExecutionError

#: Refusals this package raises. All four are `invalid` at the boundary: each
#: names something a planner can ask differently -- a column that exists, a name
#: that is free, a measure the operator accepts, a base period in the window.
COLUMN_NOT_FOUND = "column_not_found"
COLUMN_ALREADY_EXISTS = "column_already_exists"
MEASURE_TYPE_UNSUPPORTED = "measure_type_unsupported"
BASE_PERIOD_OUT_OF_RANGE = "base_period_out_of_range"
UNIT_MISMATCH = "unit_mismatch"
PREDICATE_UNKNOWN = "predicate_unknown"
FILTER_MATCHED_NO_PERIOD = "filter_matched_no_period"


class OperatorError(ScriptExecutionError):
    """An operator refusing a request it can state the reason for."""


@dataclass(frozen=True)
class OperatorOutcome:
    """A produced table plus anything the reader has to be told about it.

    `DerivedTable` holds no warnings on purpose: it is what gets published, and
    a warning is about this run rather than about the table. `pct_change` over a
    zero base is the case that needs this -- the cell is honestly `None` and the
    reader would otherwise have no idea why.
    """

    table: DerivedTable
    warnings_tr: tuple[str, ...] = field(default=())


def require_column(table: DerivedTable, name: str) -> TableColumn | DerivedColumn:
    """The named column, stored or derived, or a refusal naming what is there.

    The available names are in the message because this is the refusal a planner
    is most likely to hit and most able to repair: it asked for a column by the
    name it guessed rather than the name `column_name()` produced.
    """

    column = table.column(name)
    if column is None:
        available = ", ".join(table.column_names)
        raise OperatorError(
            COLUMN_NOT_FOUND,
            f"{name!r} kolonu tabloda yok; mevcut kolonlar: {available}",
        )
    return column


def require_free_name(table: DerivedTable, name: str) -> None:
    """Refuse a name already in use, rather than shadowing what holds it.

    An operator applied twice with the same argument is the ordinary way here:
    silently replacing the first result would make the published table depend on
    which step ran last, with nothing in the lineage to show it.
    """

    if name == table.period_column or table.column(name) is not None:
        raise OperatorError(
            COLUMN_ALREADY_EXISTS,
            f"{name!r} kolonu tabloda zaten var; üzerine yazılmaz",
        )


def derived_name(input_name: str, suffix: str) -> str:
    """Deterministic output name, for the same reason `column_name()` is.

    The name is a function of the input and the operator, so the same pipeline
    produces the same header twice and a verifier can find the column without
    being told where it went.
    """

    return f"{input_name}_{suffix}"


def cell_decimal(row: dict[str, str | float | None], name: str) -> Decimal | None:
    """One cell as an exact number, or `None` for an observation that is absent.

    `None` propagates rather than becoming `0`: section 3 forbids filling a gap,
    and an operator that returned a delta of zero for a month with no data would
    publish an invented number that looks like a real one.
    """

    raw = row.get(name)
    if raw is None or raw == "":
        return None
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError) as exc:
        raise OperatorError(
            "data_precondition_failed",
            f"{name!r} kolonunda sayıya çevrilemeyen değer: {raw!r}",
        ) from exc


def rounded(value: Decimal, places: str) -> float:
    """Quantise, then leave the float conversion in one place."""

    return float(value.quantize(Decimal(places)))


def append_derived_column(
    table: DerivedTable,
    *,
    column: DerivedColumn,
    values: Sequence[float | bool | None],
    producer: ScriptRef,
    arguments: dict[str, str | float | bool],
) -> DerivedTable:
    """Return the table with one more column, its input kept and the step logged.

    Every field that is not the new column is carried across unchanged --
    including `snapshot_ids`, which is what lets a table three operators deep
    still name the exact files its numbers came from.
    """

    if len(values) != len(table.rows):
        raise OperatorError(
            "execution_failed",
            f"{column.name!r} için {len(values)} değer üretildi, "
            f"tabloda {len(table.rows)} satır var",
        )

    rows = tuple(
        {**row, column.name: value}
        for row, value in zip(table.rows, values, strict=True)
    )
    step = OperatorStep(
        producer=producer, arguments=arguments, produced_column=column.name
    )
    return table.model_copy(
        update={
            "rows": rows,
            "derived_columns": (*table.derived_columns, column),
            "lineage": (*table.lineage, step),
        }
    )


def replace_rows(
    table: DerivedTable,
    *,
    rows: Sequence[dict[str, str | float | None]],
    producer: ScriptRef,
    arguments: dict[str, str | float],
) -> DerivedTable:
    """Return the table with fewer rows, every column kept and the step logged.

    The counterpart of `append_derived_column` for an operator that selects
    periods instead of computing a column. `periods` is recomputed from the rows
    that survived, because a table whose `periods` still listed the months it
    dropped would make `rebase_index` report a base period as covered when the
    filter had just removed it.

    `OperatorStep.produced_column` stays empty here, which is the reason that
    field exists separately from `DerivedColumn`: a lineage that only listed
    columns would lose this step without a trace.
    """

    kept = tuple(dict(row) for row in rows)
    step = OperatorStep(producer=producer, arguments=arguments)
    return table.model_copy(
        update={
            "rows": kept,
            "periods": tuple(str(row[table.period_column]) for row in kept),
            "lineage": (*table.lineage, step),
        }
    )
