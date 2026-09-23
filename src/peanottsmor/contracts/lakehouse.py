"""Where a registered series physically lives, and what shape it lives in.

`catalog/` answers "may this series id be used?". This module answers the next
question, which nothing has answered until now: **given that id, which file and
which column hold the numbers, and which snapshot of that file was read.**

The two are kept apart on purpose. A reviewer decides fitness for use; a
reviewer does not decide our storage layout. Folding the second into
`series_registry.csv` would make the data team's artefact depend on how we
happen to lay out `data/`, and every re-layout would edit a reviewed file.

Two dataset shapes exist, and the difference is not cosmetic:

* `series` — one row per period: a `period` column plus one column per series,
  with `period` unique.
* `panel` — one row per (entity, period). FinTurk is a province x quarter
  panel, so `period` is *not* unique and the wide-table rule cannot hold. A
  panel is either reduced to a series by naming one entity, or read as a panel
  and handed to a recipe that expects an entity axis.

Pretending a panel is a series is how "81 provinces" silently becomes "the
first province", so the shape is carried in the contract rather than inferred.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .common import CumulationType, Frequency, MeasureType, ResetFrequency, TrustLevel


class CatalogResolutionRef(BaseModel):
    """Immutable resolution of a natural language discovery query to a catalog series (C2)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    query: str
    matched_series_id: str
    dataset_id: str
    origin: str
    trust_level: TrustLevel
    catalog_revision: str
    match_basis: str
    score: float = Field(ge=0.0)
    resolution_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class DatasetKind(StrEnum):
    """Row axis of a stored table."""

    SERIES = "series"
    PANEL = "panel"


class PeriodEncoding(StrEnum):
    """How a dataset spells the period it is keyed by.

    Four handoff files, three spellings, and no authority to rewrite any of
    them: `bddk_monthly.csv` uses `month_start` as `YYYY-MM-DD`, `evds_monthly.csv`
    uses `month` as `YYYY-MM`, and FinTurk keys on a `yil`/`ay` pair. Normalising
    at read time keeps the reviewed bytes untouched.
    """

    ISO_DATE = "iso_date"
    ISO_MONTH = "iso_month"
    YEAR_MONTH_PAIR = "year_month_pair"


class DatasetSnapshot(BaseModel):
    """One reviewed file, pinned to the exact bytes that were read.

    `snapshot_id` is what evidence records, so a published number can always be
    traced to a file content hash rather than to a path that may since have
    changed underneath it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    dataset_id: str
    relative_path: str
    kind: DatasetKind
    period_encoding: PeriodEncoding
    period_columns: tuple[str, ...] = Field(min_length=1, max_length=2)
    period_grain: Frequency
    entity_column: str | None = Field(
        default=None, description="Panel only: the column naming the entity"
    )
    aggregate_entities: tuple[str, ...] = Field(
        default=(),
        description="Rows that are totals, not entities; excluded from rankings",
    )
    coverage_start: str | None = None
    coverage_end: str | None = None
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @property
    def snapshot_id(self) -> str:
        """Stable, short identity for evidence: `<dataset_id>@<first 12 of hash>`."""
        return f"{self.dataset_id}@{self.sha256[:12]}"


class DatasetSchemaSnapshotRef(BaseModel):
    """Tamper-evident snapshot of a dataset's schema, grain, and bindings (C1)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    dataset_id: str
    snapshot_id: str
    columns: tuple[str, ...]
    dtypes: dict[str, str]
    grain: Frequency
    time_keys: tuple[str, ...]
    entity_keys: tuple[str, ...]
    series_bindings: tuple[str, ...]
    catalog_revision: str
    quality_status: str
    data_sha256: str
    schema_sha256: str


class SchemaCapabilityRef(BaseModel):
    """Execution capability token issued when a plan validates a schema snapshot."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    dataset_id: str
    snapshot_id: str
    schema_sha256: str
    granted_at: str
    capability_token: str


class SeriesBinding(BaseModel):
    """The link this module exists for: one series id to one stored column."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_id: str
    dataset_id: str
    column: str

    #: When several series share one physical dataset file (an EVDS datagroup
    #: parquet holding dozens of series, a long-format Silver snapshot, a BDDK
    #: weekly file holding hundreds), this pair selects this series' own rows
    #: before anything else reads the file. Empty for a one-series-per-file or
    #: wide dataset. A dataset whose rows carry an unfiltered `series_id`
    #: column requires every binding onto it to set this; see
    #: `lakehouse.binding.bind_series`.
    row_filter_column: str = ""
    row_filter_value: str = ""

    #: The finer-grained pair this series' aggregation rule can be replayed
    #: from, empty when that source is not in this repository. A monthly value
    #: reached by `last_observation` is only checkable against the weekly rows
    #: it was taken from; without them the rule is assumed, and this pair is
    #: what lets `lakehouse.frequency_rule_applied` say which of the two it is.
    recompute_dataset_id: str = ""
    recompute_column: str = ""

    notes: str = ""

    @model_validator(mode="after")
    def complete_row_filter(self) -> "SeriesBinding":
        if bool(self.row_filter_column) != bool(self.row_filter_value):
            raise ValueError("row_filter_column ve row_filter_value birlikte tanımlanmalı")
        return self

    @property
    def has_row_filter(self) -> bool:
        return bool(self.row_filter_column and self.row_filter_value)

    @property
    def recomputable(self) -> bool:
        return bool(self.recompute_dataset_id and self.recompute_column)


class TableColumn(BaseModel):
    """What one column of a produced table is, in full.

    The column *name* is derived from the series id rather than copied from the
    stored file, because two datasets legitimately use the same column name for
    different series — `total_credit_try_million` appears in both the monthly and
    the weekly BDDK file. Copying source names would let one silently shadow the
    other inside a single table.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    series_id: str
    source_column: str
    dataset_id: str
    snapshot_id: str
    unit: str
    measure_type: MeasureType
    frequency: Frequency
    cumulation: CumulationType = CumulationType.NONE
    reset_frequency: ResetFrequency = ResetFrequency.NONE
    aggregation_rule: str


class SeriesTable(BaseModel):
    """A wide table: one `period` column plus one column per requested series."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    period_column: str = "period"
    periods: tuple[str, ...]
    columns: tuple[TableColumn, ...]
    rows: tuple[dict[str, str | float | None], ...]
    snapshot_ids: tuple[str, ...]
    series_ids: tuple[str, ...]


class PanelTable(BaseModel):
    """An entity x period table, with the aggregate rows kept but marked.

    `YURT DISI` is not a province. It is kept in `rows` because dropping it
    silently would make the province columns fail to add up to the published
    total, and a reader would have no way to see why. It is listed in
    `aggregate_entities` so a ranking recipe excludes it deliberately.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    entity_column: str
    period_column: str = "period"
    entities: tuple[str, ...]
    aggregate_entities: tuple[str, ...]
    periods: tuple[str, ...]
    columns: tuple[TableColumn, ...]
    rows: tuple[dict[str, str | float | None], ...]
    snapshot_ids: tuple[str, ...]
    series_ids: tuple[str, ...]
