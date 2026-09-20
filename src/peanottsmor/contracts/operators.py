"""What a column that nobody stored is, and how a table carries one.

`lakehouse.py` describes a column that exists in a reviewed file: it has a
`dataset_id`, a `snapshot_id`, a `source_column` and an `aggregation_rule` the
data team chose. A derived column -- a month-on-month delta, a rebased index --
has none of those. It was computed here, a moment ago, out of another column.

Making those four fields optional on `TableColumn` was the alternative and it
was rejected: a derived column carrying four empty strings is indistinguishable
from a stored column whose provenance went missing, and every reader downstream
would have to decide which it was looking at. So a derived column gets its own
type, and what it carries instead of a file is its **lineage** -- which operator,
at which exact version, over which input columns, with which parameters.

That lineage is not decoration. `docs/TOOL_CONTRACT.md` section 5d refused a
query language precisely because an expression invented at run time has no
reference oracle; the trade was that every derived value must be recomputable
from a named, versioned operator. `DerivedColumn` is the record that makes the
recomputation possible, so `verification/operators.py` can restate the formula
without ever calling the code that produced the number.

`SeriesTable` is deliberately untouched. Q01, Q02, the claims renderer, the UI
and four verifiers read it today; widening it to hold derived columns would be a
migration of all of them for the benefit of a layer none of them use.
`lift_series_table` is the one door from there to here.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .common import Frequency, MeasureType
from .lakehouse import SeriesTable, TableColumn
from .script import ScriptRef

#: What a derived cell may hold. A missing observation stays `None` here exactly
#: as it does in a stored table: section 3 forbids filling a gap, and an
#: operator that turned one into `0.0` would publish an invented number.
DerivedCell = float | bool | None


class DerivedColumn(BaseModel):
    """One computed column, described by how to compute it again.

    `params` is typed narrowly on purpose. It is serialised into `metadata.json`
    and read back by a verifier, so it holds the arguments an operator was given
    and nothing structured: a nested object here would be a small expression
    language growing back in the place 5d closed.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)

    #: The operator that produced it, at an exact version. Two versions of
    #: `pct_change` may round differently, and a published number belongs to the
    #: one that ran, not to whichever is installed when someone re-reads it.
    producer: ScriptRef

    #: Column names this was computed from, in argument order. Names rather than
    #: series ids: an operator may consume another derived column, which has no
    #: series id at all.
    inputs: tuple[str, ...] = Field(min_length=1)

    params: dict[str, str | float | bool] = Field(default_factory=dict)

    unit: str = Field(min_length=1)
    measure_type: MeasureType
    frequency: Frequency


class OperatorStep(BaseModel):
    """One applied step, in the order it was applied.

    Nearly redundant with `DerivedColumn`, and kept anyway: the column says what
    a column is, the step says what the pipeline did. They come apart the moment
    an operator produces no column -- a row filter, which `filter_months` will be
    -- and a lineage that only listed columns would lose that step silently.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    producer: ScriptRef
    arguments: dict[str, str | float | bool] = Field(default_factory=dict)

    #: Empty when the step changed rows rather than adding a column.
    produced_column: str = ""


class DerivedTable(BaseModel):
    """A lakehouse table plus everything computed from it, and the trail.

    Source columns are carried through rather than replaced. An operator that
    dropped its input would leave a delta column whose values nothing in the
    table explains, and `operator.lineage_intact` exists to assert it did not.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    period_column: str = "period"
    periods: tuple[str, ...]
    source_columns: tuple[TableColumn, ...]
    derived_columns: tuple[DerivedColumn, ...] = ()
    rows: tuple[dict[str, str | float | bool | None], ...]

    #: Carried from the table this was lifted from. An operator adds no bytes
    #: from disk, so these never grow along a pipeline -- and a published version
    #: three operators deep still names the exact files its numbers came from.
    snapshot_ids: tuple[str, ...]
    series_ids: tuple[str, ...]

    lineage: tuple[OperatorStep, ...] = ()

    @property
    def column_names(self) -> tuple[str, ...]:
        """Write order: the period, then stored columns, then derived ones.

        Derived columns append in the order they were produced, so a table read
        back left to right is the pipeline read top to bottom.
        """

        return (
            self.period_column,
            *(column.name for column in self.source_columns),
            *(column.name for column in self.derived_columns),
        )

    def column(self, name: str) -> TableColumn | DerivedColumn | None:
        """The description of one column, stored or derived, or None."""

        for stored in self.source_columns:
            if stored.name == name:
                return stored
        for derived in self.derived_columns:
            if derived.name == name:
                return derived
        return None


def lift_series_table(table: SeriesTable) -> DerivedTable:
    """The only sanctioned route from a lakehouse table into an operator.

    Operators take a `DerivedTable` and nothing else, so this is where
    `snapshot_ids` and `series_ids` are copied across. Letting an operator
    accept a `SeriesTable` directly would make carrying them a thing each
    operator remembered to do, and the one that forgot would publish a table
    whose evidence had quietly emptied.
    """

    return DerivedTable(
        period_column=table.period_column,
        periods=table.periods,
        source_columns=table.columns,
        rows=table.rows,
        snapshot_ids=table.snapshot_ids,
        series_ids=table.series_ids,
    )
