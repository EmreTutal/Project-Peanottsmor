"""Materialise registered series as tables: wide for series, entity-keyed for panels.

Two builders, because there are two row axes and pretending otherwise is how
"81 provinces" quietly becomes "whichever province sorted first".

`build_series_table` produces one `period` column, one column per series, and
keeps `period` unique and ascending.

`build_panel_table` produces the shape FinTurk actually has: one row per
(entity, period). `period` is deliberately *not* unique there, so the wide-table
rule cannot apply and is not claimed to.

Three rules are shared and none are negotiable at call time:

* **Missing is NULL, never 0, never interpolated.** `evds.gram_gold.try` has an
  empty 2026-06 cell at source that was deliberately not forward-filled. A zero
  there would read as "gold was free in June".
* **Grains do not mix.** A weekly and a monthly series in one table would need a
  frequency conversion, and that rule belongs to the registry, not to whoever
  happened to call this function. Mixed grains are refused.
* **Joins are outer.** `finturk_population_branches` has 81 provinces where the
  credit panel has 82; an inner join would silently drop `YURT DISI` and make
  the remaining rows fail to add up to the published total with no trace of why.
  The row stays, its population columns are NULL, and the reader can see it.
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa

from ..contracts import (
    CatalogStatus,
    DatasetKind,
    Frequency,
    PanelTable,
    SeriesMeta,
    SeriesTable,
    TableColumn,
)
from ..policy.frequency import FrequencyPolicy, load_frequency_policy
from .binding import BoundSeries, bind_series
from .datasets import DatasetRows, LakehouseError, filter_rows, read_dataset
from .frequency_rule import frequency_rule_applied

PERIOD_COLUMN = "period"
#: Column `panel_to_arrow_table` adds when aggregate rows are included, so a
#: query can filter them explicitly instead of a reader having to already
#: know `aggregate_entities` to avoid double-counting a province against its
#: own total.
IS_AGGREGATE_ENTITY_COLUMN = "is_aggregate_entity"


def _number(raw: str | None, *, series_id: str, period: str) -> float | None:
    """Parse one stored cell. Empty is missing; unparseable is a failure."""

    text = (raw or "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError as exc:
        raise LakehouseError(
            "data_precondition_failed",
            f"{series_id}: {period} donemindeki deger sayisal degil ({text!r})",
        ) from exc


def _require_single_grain(bound: tuple[BoundSeries, ...]) -> None:
    grains = {series.snapshot.period_grain for series in bound}
    if len(grains) > 1:
        listed = ", ".join(sorted(grain.value for grain in grains))
        raise LakehouseError(
            "arguments_invalid",
            f"Tek tabloda birden fazla frekans var ({listed}); frekans donusumu "
            "kayit defterinin karari, cagiranin degil",
        )


def _require_kind(bound: tuple[BoundSeries, ...], kind: DatasetKind) -> None:
    wrong = sorted(
        series.series_id for series in bound if series.snapshot.kind is not kind
    )
    if not wrong:
        return
    if kind is DatasetKind.SERIES:
        raise LakehouseError(
            "panel_requires_entity",
            f"{', '.join(wrong)} panel verisi (varlik x donem); zaman serisi tablosuna "
            "girebilmesi icin once bir varlik secilmeli",
        )
    raise LakehouseError(
        "arguments_invalid",
        f"{', '.join(wrong)} panel degil; panel tablosuna karistirilamaz",
    )


def _columns(
    bound: tuple[BoundSeries, ...], *, target_frequency: Frequency | None = None
) -> tuple[TableColumn, ...]:
    return tuple(
        TableColumn(
            name=series.name,
            series_id=series.series_id,
            source_column=series.source_column,
            dataset_id=series.snapshot.dataset_id,
            snapshot_id=series.snapshot.snapshot_id,
            unit=series.meta.unit,
            measure_type=series.meta.measure_type,
            frequency=target_frequency or series.meta.frequency,
            cumulation=series.meta.cumulation,
            reset_frequency=series.meta.reset_frequency,
            aggregation_rule=series.meta.aggregation_rule,
        )
        for series in bound
    )


def _read_once(
    repo_root: Path,
    bound: tuple[BoundSeries, ...],
    *,
    target_frequency: Frequency | None = None,
    policy: FrequencyPolicy | None = None,
    window_start: str = "",
    window_end: str = "",
) -> dict[str, DatasetRows]:
    """One logical `DatasetRows` per series id.

    Each distinct *physical file* is read from disk once and reused across
    every series bound to it -- keyed by `relative_path`, not by
    `dataset_id`. The two coincide for a one-series-per-file dataset, but a
    registered dataset may give every series bound to a shared file its own
    `dataset_id` (matching the invariant every other BDDK/EVDS family uses)
    while several of those `dataset_id`s still point at the same bytes; a
    question touching five such series still reads that file once. When
    `target_frequency` is given and a series' own dataset is not already at
    that grain, `frequency_rule_applied` replaces that series' view with a
    converted one scoped to just its column; a series already at the target
    grain is returned unchanged. With `target_frequency` absent (the
    default), this is exactly the old per-dataset read, only keyed by series
    id instead of dataset id -- no caller outside this module reads the key,
    so the rename is invisible.
    """

    raw: dict[str, DatasetRows] = {}
    per_series: dict[str, DatasetRows] = {}
    for series in bound:
        dataset_id = series.snapshot.dataset_id
        file_key = series.snapshot.relative_path
        if file_key not in raw:
            raw[file_key] = read_dataset(repo_root, series.snapshot)
        # One physical read per *file* is shared above; a series whose file
        # holds several series (an EVDS datagroup parquet, a BDDK weekly
        # file) still gets its own row-filtered view here before anything
        # downstream sees a value -- otherwise the last row for each period,
        # from whichever series happened to sort last, would silently win.
        dataset = filter_rows(raw[file_key], series.row_filter_column, series.row_filter_value)
        if series.source_column not in dataset.columns:
            raise LakehouseError(
                "series_not_materialised",
                f"{series.series_id}: {dataset_id} icinde "
                f"{series.source_column!r} sutunu yok",
            )
        if target_frequency is None or series.snapshot.period_grain == target_frequency:
            per_series[series.series_id] = dataset
        else:
            assert policy is not None
            per_series[series.series_id] = frequency_rule_applied(
                dataset,
                series=series,
                target=target_frequency,
                policy=policy,
                window_start=window_start,
                window_end=window_end,
            )
    return per_series


def _in_window(period: str, start: str, end: str) -> bool:
    return start <= period[: len(start)] and period[: len(end)] <= end


def _snapshot_ids(bound: tuple[BoundSeries, ...]) -> tuple[str, ...]:
    return tuple(sorted({series.snapshot.snapshot_id for series in bound}))


def build_series_table(
    series_ids: tuple[str, ...],
    *,
    catalog: tuple[SeriesMeta, ...],
    repo_root: Path,
    start_period: str,
    end_period: str,
    target_frequency: Frequency | None = None,
) -> SeriesTable:
    """One wide table for `series_ids` over `[start_period, end_period]`.

    Periods are the union of what the underlying datasets carry in the window,
    not a generated calendar: inventing a row for a month no source published
    would turn an absent observation into a present NULL, which reads as "we
    looked and there was nothing" rather than "nobody published this yet".

    `target_frequency` is consent to convert, never a choice of method: absent
    (the default), behaviour is unchanged and mixed native grains are refused
    by `_require_single_grain` exactly as before. Given, every bound series is
    read at that one grain -- already there, or converted through
    `frequency_rule_applied` -- so the grains converge by construction and the
    single-grain check is redundant rather than bypassed.
    """

    if start_period > end_period:
        raise LakehouseError(
            "arguments_invalid", "start_period end_period'dan sonra olamaz"
        )
    bound = bind_series(
        series_ids,
        catalog=catalog,
        repo_root=repo_root,
        period=(start_period, end_period),
    )
    if target_frequency is not None:
        blocked = [
            series.series_id
            for series in bound
            if series.meta.status is CatalogStatus.NATIVE_ONLY
            and series.meta.frequency is not target_frequency
        ]
        if blocked:
            raise LakehouseError(
                "native_only_transformation_forbidden",
                "native_only seriler semantik review tamamlanmadan frekans "
                "dönüşümüne giremez: " + ", ".join(blocked),
            )
    _require_kind(bound, DatasetKind.SERIES)
    policy = None
    if target_frequency is None:
        _require_single_grain(bound)
    else:
        policy = load_frequency_policy(repo_root)
    loaded = _read_once(
        repo_root,
        bound,
        target_frequency=target_frequency,
        policy=policy,
        window_start=start_period,
        window_end=end_period,
    )

    periods = sorted(
        {
            period
            for dataset in loaded.values()
            for period in dataset.periods
            if _in_window(period, start_period, end_period)
        }
    )
    if not periods:
        raise LakehouseError(
            "data_out_of_range",
            f"{start_period}..{end_period} araliginda hicbir gozlem yok",
        )

    values: dict[str, dict[str, float | None]] = {series.name: {} for series in bound}
    for series in bound:
        dataset = loaded[series.series_id]
        for row, period in zip(dataset.rows, dataset.periods, strict=True):
            if _in_window(period, start_period, end_period):
                values[series.name][period] = _number(
                    row.get(series.source_column),
                    series_id=series.series_id,
                    period=period,
                )

    rows = tuple(
        {
            PERIOD_COLUMN: period,
            **{series.name: values[series.name].get(period) for series in bound},
        }
        for period in periods
    )
    return SeriesTable(
        period_column=PERIOD_COLUMN,
        periods=tuple(periods),
        columns=_columns(bound, target_frequency=target_frequency),
        rows=rows,
        snapshot_ids=_snapshot_ids(bound),
        series_ids=tuple(series.series_id for series in bound),
    )


def build_panel_table(
    series_ids: tuple[str, ...],
    *,
    catalog: tuple[SeriesMeta, ...],
    repo_root: Path,
    start_period: str,
    end_period: str,
    entities: tuple[str, ...] | None = None,
) -> PanelTable:
    """One entity x period table for panel series.

    Aggregate rows -- `YURT DISI` in the FinTurk panels -- are kept in `rows` and
    named in `aggregate_entities`. Keeping them costs one row and makes the
    totals reconcilable; dropping them here would push the decision onto whoever
    forgets to make it.
    """

    if start_period > end_period:
        raise LakehouseError(
            "arguments_invalid", "start_period end_period'dan sonra olamaz"
        )
    bound = bind_series(
        series_ids,
        catalog=catalog,
        repo_root=repo_root,
        period=(start_period, end_period),
    )
    _require_kind(bound, DatasetKind.PANEL)
    _require_single_grain(bound)

    entity_columns = {series.snapshot.entity_column for series in bound}
    if len(entity_columns) > 1:
        raise LakehouseError(
            "arguments_invalid",
            f"Paneller farkli varlik eksenlerinde: {sorted(map(str, entity_columns))}",
        )
    entity_column = entity_columns.pop()
    if entity_column is None:  # load_datasets refuses a panel without one
        raise LakehouseError("data_precondition_failed", "Panelin varlik sutunu yok")

    loaded = _read_once(repo_root, bound)
    aggregates = {name for series in bound for name in series.snapshot.aggregate_entities}

    cells: dict[tuple[str, str], dict[str, float | None]] = {}
    seen_entities: set[str] = set()
    seen_periods: set[str] = set()
    for series in bound:
        dataset = loaded[series.series_id]
        for row, period in zip(dataset.rows, dataset.periods, strict=True):
            if not _in_window(period, start_period, end_period):
                continue
            entity = (row.get(entity_column) or "").strip()
            if entities is not None and entity not in entities:
                continue
            seen_entities.add(entity)
            seen_periods.add(period)
            cells.setdefault((entity, period), {})[series.name] = _number(
                row.get(series.source_column),
                series_id=series.series_id,
                period=period,
            )

    # The entity check comes first. A filter naming a province that does not
    # exist produces no cells, and reporting that as "no observations in this
    # period" would send the reader looking at the calendar for a typo.
    if entities is not None:
        missing = sorted(set(entities) - seen_entities)
        if missing:
            raise LakehouseError(
                "panel_entity_unknown",
                f"Panelde bulunmayan varlik: {', '.join(missing)}",
            )
    if not cells:
        raise LakehouseError(
            "data_out_of_range",
            f"{start_period}..{end_period} araliginda panel gozlemi yok",
        )

    ordered_entities = sorted(seen_entities)
    ordered_periods = sorted(seen_periods)
    rows = tuple(
        {
            entity_column: entity,
            PERIOD_COLUMN: period,
            **{
                series.name: cells.get((entity, period), {}).get(series.name)
                for series in bound
            },
        }
        for entity in ordered_entities
        for period in ordered_periods
    )
    return PanelTable(
        entity_column=entity_column,
        period_column=PERIOD_COLUMN,
        entities=tuple(e for e in ordered_entities if e not in aggregates),
        aggregate_entities=tuple(e for e in ordered_entities if e in aggregates),
        periods=tuple(ordered_periods),
        columns=_columns(bound),
        rows=rows,
        snapshot_ids=_snapshot_ids(bound),
        series_ids=tuple(series.series_id for series in bound),
    )


def _turkish_upper(text: str) -> str:
    return text.replace("i", "İ").replace("ı", "I").upper()


def match_entity_name(entity: str, known: tuple[str, ...] | list[str]) -> str:
    """The panel's own spelling of `entity`, matched case-insensitively with
    Turkish casing ("İstanbul" and "istanbul" both name "İSTANBUL"); the
    input unchanged when nothing matches, so the refusal names what was sent."""

    wanted = _turkish_upper(entity.strip())
    for candidate in known:
        if _turkish_upper(candidate) == wanted:
            return candidate
    return entity


def reduce_panel_to_series(panel: PanelTable, entity: str) -> SeriesTable:
    """Take one entity's slice of a panel as an ordinary time series.

    This is the only sanctioned way a panel series reaches a time-series
    operator. Naming the entity is the point: the choice is recorded in the
    produced table rather than made implicitly by a sort order.
    """

    entity = match_entity_name(entity, (*panel.entities, *panel.aggregate_entities))
    if entity not in set(panel.entities) | set(panel.aggregate_entities):
        raise LakehouseError(
            "panel_entity_unknown", f"Panelde boyle bir varlik yok: {entity}"
        )
    rows = tuple(
        {
            PERIOD_COLUMN: row[panel.period_column],
            **{column.name: row.get(column.name) for column in panel.columns},
        }
        for row in panel.rows
        if row[panel.entity_column] == entity
    )
    return SeriesTable(
        period_column=PERIOD_COLUMN,
        periods=panel.periods,
        columns=panel.columns,
        rows=rows,
        snapshot_ids=panel.snapshot_ids,
        series_ids=panel.series_ids,
    )


def panel_to_arrow_table(
    panel: PanelTable, *, include_aggregate_entities: bool = False
) -> pa.Table:
    """The full panel -- every entity, not one reduced to a series -- as one
    Arrow table `sql`/`tools.sql.run_sql` can `GROUP BY`, rank, or aggregate.

    Aggregate rows (`panel.aggregate_entities`, e.g. `YURT DISI`) are dropped
    by default: any query that sums or ranks everything present is safe
    without first knowing to exclude them, closing the "il/toplam çift
    sayımı" (province/total double-counting) gap `PanelTable`'s own docstring
    names -- "so a ranking recipe excludes it deliberately", made the default
    rather than assumed. `include_aggregate_entities=True` keeps them and
    adds `is_aggregate_entity`, so a query reconciling a total can filter on
    it explicitly instead of guessing which entity name is the total.
    """

    aggregates = set(panel.aggregate_entities)
    column_names = [panel.entity_column, panel.period_column, *(c.name for c in panel.columns)]
    data: dict[str, list[object]] = {name: [] for name in column_names}
    if include_aggregate_entities:
        data[IS_AGGREGATE_ENTITY_COLUMN] = []
    for row in panel.rows:
        is_aggregate = row[panel.entity_column] in aggregates
        if is_aggregate and not include_aggregate_entities:
            continue
        for name in column_names:
            data[name].append(row.get(name))
        if include_aggregate_entities:
            data[IS_AGGREGATE_ENTITY_COLUMN].append(is_aggregate)
    return pa.table(data)
