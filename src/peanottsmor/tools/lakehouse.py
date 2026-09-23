"""The Lakehouse tool: the first public tool, and the first user of the envelope.

Section 5d settled what this takes and, more importantly, what it does not.
There is no expression language and no SQL from the model: the input is
`series_ids[]` plus a month window, because a query the model invented at run
time has no reference oracle and nothing downstream could recompute it. Column
selection comes from the ids, the period filter from the window, and anything
derived is a named operator in a later step.

What the tool adds over calling `build_series_table` directly is the boundary.
The library raises `LakehouseError` for every refusal it has -- unregistered id,
reviewer-rejected series, panel without an entity, months nobody published --
and the agent has to receive those as a `ToolResult` it can route on. That
translation is `tools/boundary.py`, already tested against synthetic handlers;
this is the first caller to put real refusals through it.

The table does not travel inside the result. `ToolResult.summary` is the only
part that enters model context, so it carries shape -- row count, window, units,
snapshots -- and the table itself goes to disk. Given a store the tool publishes
a version through `publish_table` and reports its id; without one it still hands
the table back in-process, the same way analytics tools hold a payload until
verification passes. Both paths exist because the agent sometimes
needs the table before it is willing to publish anything at all.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..analytics._series import resolve_semantics, table_sha256
from ..analytics.column_semantics import ColumnSemanticsError
from ..analytics.compute import lift_measure
from ..contracts import (
    ActiveArtifactRef,
    ExecutionStatus,
    Frequency,
    SeriesMeta,
    SeriesTable,
    TableArtifactMetadata,
    TableColumn,
    ToolResult,
)
from ..evidence.artifacts import ArtifactStore, LoadedArtifact, load_table, publish_table
from ..lakehouse import (
    JoinCandidate,
    LakehouseError,
    build_panel_table,
    build_schema_snapshot,
    build_series_table,
    execute_validated_join,
    issue_schema_capability,
    reduce_panel_to_series,
    resolve_catalog_series,
    series_table_from_validated_join,
    validate_join,
)
from ..lakehouse.binding import load_bindings
from ..lakehouse.extend import ParentTable, extend_table, extension_evidence, parent_from_table
from .boundary import ToolOutcome, call_tool

TOOL_NAME = "lakehouse"

MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


class LakehouseToolRequest(BaseModel):
    """Everything this tool accepts: resolved series ids or natural language queries."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_ids: tuple[str, ...] = Field(default=())
    queries: tuple[str, ...] = Field(default=())
    start_month: str = Field(pattern=MONTH_PATTERN)
    end_month: str = Field(pattern=MONTH_PATTERN)

    #: Required for panel series and meaningless for the rest. A panel has no
    #: single row per period, so naming the entity is what makes the reduced
    #: table honest about whose numbers it holds.
    entity: str | None = None

    #: Consent to convert, never a choice of method. Absent, a series whose
    #: native grain differs from another's in the same table is refused
    #: exactly as before (`arguments_invalid`, "Tek tabloda birden fazla
    #: frekans var"). Given, every bound series is read at this one grain --
    #: already there, or converted through the reviewed frequency policy
    #: (`policy/frequency.py`) -- and a conversion the policy does not allow
    #: (wrong stock/flow method, upsampling) is refused by name.
    target_frequency: Frequency | None = None
    #: Keep the active table and add these series to it as new columns, joined
    #: on the month (`lakehouse/extend.py`). The window is the active table's
    #: own, so `start_month`/`end_month` are ignored when this is set.
    extend_active: bool = False
    #: T04.4: why the model chose these ids when no search gave an `exact`
    #: winner. Never read by this tool and never part of the answer; the
    #: agent writes it to the trace beside the ids' provenance
    #: (`agent/series_provenance.py`). Optional and unbounded here: an id is
    #: never refused for its reason, the trace cuts it to length instead.
    selection_reason_tr: str | None = None

    @model_validator(mode="after")
    def _validate_inputs(self) -> "LakehouseToolRequest":
        if not self.series_ids and not self.queries:
            raise ValueError("series_ids or queries must be provided")
        return self


@dataclass(frozen=True)
class LakehouseCall:
    """The envelope the agent sees, plus what the orchestrator needs to continue."""

    result: ToolResult
    table: SeriesTable | None = None
    artifact: TableArtifactMetadata | None = None


def _series_by_id(catalog: tuple[SeriesMeta, ...]) -> dict[str, SeriesMeta]:
    return {series.series_id: series for series in catalog}


def _summary(
    table: SeriesTable, *, catalog: tuple[SeriesMeta, ...]
) -> dict[str, object]:
    """Shape, not content, and a size that does not grow with the request.

    Per-series detail is deliberately left out. A twelve-series table would put
    twelve ids, units and rules into a 1 KB budget and the boundary would drop
    the whole digest as oversized -- a legitimate request failing on the shape
    of its own summary. The ids are already in the caller's request and on the
    table; what the model cannot get elsewhere is how much came back.
    """

    units = sorted({column.unit for column in table.columns})
    grains = sorted({column.frequency.value for column in table.columns})
    by_id = _series_by_id(catalog)
    usage_modes = sorted(
        {
            by_id[column.series_id].status.value
            for column in table.columns
            if column.series_id in by_id
        }
    )
    measure_types = sorted({column.measure_type.value for column in table.columns})
    return {
        "row_count": len(table.rows),
        "series_count": len(table.columns),
        "start_period": table.periods[0] if table.periods else None,
        "end_period": table.periods[-1] if table.periods else None,
        "units": units,
        "grain": grains[0] if len(grains) == 1 else grains,
        "measure_types": measure_types,
        "usage_modes": usage_modes,
        "raw_value_only": "native_only" in usage_modes,
        "snapshot_ids": list(table.snapshot_ids),
    }


def _table_evidence(
    table: SeriesTable, *, catalog: tuple[SeriesMeta, ...]
) -> dict[str, object]:
    """Persist catalog semantics so every continuation sees usage limits."""

    by_id = _series_by_id(catalog)
    runtime: dict[str, object] = {}
    for column in table.columns:
        series = by_id.get(column.series_id)
        if series is None:
            continue
        runtime[column.name] = {
            "series_id": series.series_id,
            "stock_or_flow": series.measure_type.value,
            "unit": series.unit,
            "status": series.status.value,
            "source_url": series.source_url,
            "aggregation_rule": series.aggregation_rule,
            "inputs": [],
        }
    evidence: dict[str, object] = {
        "runtime_column_semantics": runtime,
        "series_ids": list(table.series_ids),
        "snapshot_ids": list(table.snapshot_ids),
    }
    table_frequency_value = table.columns[0].frequency if table.columns else None
    if table_frequency_value is not None and table_frequency_value is not Frequency.MONTHLY:
        evidence["runtime_frequency"] = table_frequency_value.value
    return evidence


_MONTH_COLUMNS = ("period", "month_start")


def _cell(raw: str) -> str | float | None:
    """A stored CSV cell back as a value: empty is NULL, never 0."""

    if raw == "":
        return None
    try:
        return float(raw)
    except ValueError:
        return raw


def _parent_from_recipe(artifact: LoadedArtifact, repo_root: Path) -> ParentTable:
    """A `compute`-published version, whose record carries no column descriptions.

    Each column is described the way `compute` itself lifts the active table:
    by the semantics its name resolves to, with this run's own derived columns
    read from `runtime_column_semantics`. A column nothing can describe refuses
    the extension rather than being published with a guessed unit.
    """

    period_column = next((name for name in _MONTH_COLUMNS if name in artifact.columns), None)
    if period_column is None:
        raise LakehouseError("missing_context", "Aktif tabloda ay sütunu (period/month_start) yok")
    evidence = artifact.evidence or {}
    runtime = evidence.get("runtime_column_semantics")
    runtime_map = runtime if isinstance(runtime, dict) else None
    ref = artifact.ref
    dataset_id = f"artifact:{ref.artifact_id}@v{ref.version}"
    parent_sha = table_sha256(artifact.rows)
    columns: list[TableColumn] = []
    for name in artifact.columns:
        if name == period_column:
            continue
        try:
            semantics = resolve_semantics(name, repo_root, runtime_map)
        except ColumnSemanticsError:
            semantics = None
        if semantics is None:
            raise LakehouseError(
                "column_semantics_unknown",
                f"{name!r} sütununun birimi ve ölçü türü kayıtlı değil; tablo genişletilemez",
            )
        columns.append(
            TableColumn(
                name=name,
                series_id=f"{dataset_id}#{name}",
                source_column=name,
                dataset_id=dataset_id,
                snapshot_id=parent_sha,
                unit=semantics.unit or "unitless",
                measure_type=lift_measure(semantics),
                frequency=Frequency.MONTHLY,
                aggregation_rule=semantics.aggregation_rule or "as_published",
            )
        )
    snapshots = tuple(str(item) for item in evidence.get("snapshot_ids") or ())
    return ParentTable(
        ref=ref,
        period_column=period_column,
        columns=tuple(columns),
        derived_columns=(),
        rows=tuple({key: _cell(value) for key, value in row.items()} for row in artifact.rows),
        series_ids=tuple(str(item) for item in evidence.get("series_ids") or ()),
        snapshot_ids=snapshots or (parent_sha,),
    )


def _load_parent(
    store: ArtifactStore, parent: ActiveArtifactRef, repo_root: Path
) -> tuple[ParentTable, dict[str, object] | None]:
    """The active version as a `ParentTable`, plus its evidence, whoever wrote it."""

    artifact = store.load(parent)
    version_dir = store.root / parent.artifact_id / f"v{parent.version:04d}"
    if (version_dir / "metadata.json").is_file():
        return parent_from_table(load_table(store, parent)), artifact.evidence
    return _parent_from_recipe(artifact, repo_root), artifact.evidence


def _extension_outcome(
    store: ArtifactStore,
    *,
    run_id: str,
    parent: ActiveArtifactRef,
    extended: ParentTable,
    parent_evidence: dict[str, object] | None,
    addition: SeriesTable,
) -> tuple[ToolOutcome, TableArtifactMetadata]:
    """Publish the active table plus `addition` as the next version of it."""

    table, missing = extend_table(extended, addition)
    evidence = extension_evidence(extended, parent_evidence, addition, table, missing)
    metadata = publish_table(
        store,
        run_id=run_id,
        producer_kind="tool",
        producer=TOOL_NAME,
        table=table,
        evidence=evidence,
        parent=parent,
    )
    warnings: list[str] = []
    if missing:
        warnings.append(
            f"Eklenen sütunlarda {missing} boş hücre var; seri bu ayları kapsamıyor, "
            "eksik gözlem doldurulmadı."
        )
    added = [column.name for column in addition.columns]
    outcome = ToolOutcome(
        summary={
            "row_count": len(table.rows),
            "series_count": len(table.source_columns),
            "start_period": table.periods[0] if table.periods else None,
            "end_period": table.periods[-1] if table.periods else None,
            "added_columns": added,
            "missing_cells": missing,
            "artifact_version": metadata.version,
            "table_sha256": metadata.table.sha256,
        },
        warnings_tr=warnings,
        artifact_ids=(metadata.artifact_id,),
    )
    return outcome, metadata


def run_lakehouse(
    request: LakehouseToolRequest,
    *,
    catalog: tuple[SeriesMeta, ...],
    repo_root: Path,
    store: ArtifactStore | None = None,
    run_id: str = "run_lakehouse",
    parent: ActiveArtifactRef | None = None,
) -> LakehouseCall:
    """Materialise a table for resolved series ids, or refuse inside the envelope."""

    held: dict[str, object] = {}

    def handler() -> ToolOutcome:
        window_start, window_end = request.start_month, request.end_month
        extended = None
        if request.extend_active:
            if parent is None or store is None:
                raise LakehouseError(
                    "missing_context", "Seri eklemek için önce aktif bir tablo gerekiyor"
                )
            extended, parent_evidence = _load_parent(store, parent, repo_root)
            months = [
                str(row.get(extended.period_column) or "")[:7] for row in extended.rows
            ]
            if not months:
                raise LakehouseError("missing_context", "Aktif tablo boş; seri eklenemez")
            window_start, window_end = months[0], months[-1]
        resolved_series = list(request.series_ids)
        if request.queries:
            for q in request.queries:
                c_ref = resolve_catalog_series(
                    repo_root,
                    q,
                    period=(window_start, window_end),
                )
                resolved_series.append(c_ref.matched_series_id)
        effective_series_ids = tuple(dict.fromkeys(resolved_series))

        # Enforce quality gates & schema capabilities
        bindings = load_bindings(repo_root)
        datasets_by_id: dict[str, str] = {}
        snapshots = {}
        capabilities = {}
        for sid in effective_series_ids:
            b = bindings.get(sid)
            if b and b.dataset_id:
                datasets_by_id[b.dataset_id] = sid
                if b.dataset_id not in snapshots:
                    snap = build_schema_snapshot(repo_root, b.dataset_id)
                    capabilities[b.dataset_id] = issue_schema_capability(
                        snap, b.dataset_id
                    )
                    snapshots[b.dataset_id] = snap

        if request.entity is None:
            if len(datasets_by_id) > 2:
                raise LakehouseError(
                    "multi_dataset_join_unsupported",
                    "Tek çağrıda ikiden fazla veri kümesi güvenli join sözleşmesinin dışında",
                )
            # Validate join if cross-dataset
            join_output = None
            if len(datasets_by_id) == 2:
                if len(effective_series_ids) != 2:
                    raise LakehouseError(
                        "multi_series_cross_dataset_unsupported",
                        "Cross-dataset join şu anda her veri kümesinden tam bir seri gerektirir",
                    )
                ds_list = list(datasets_by_id.keys())
                candidate = JoinCandidate(
                    left_snapshot=snapshots[ds_list[0]],
                    right_snapshot=snapshots[ds_list[1]],
                    left_series_id=datasets_by_id[ds_list[0]],
                    right_series_id=datasets_by_id[ds_list[1]],
                    start_period=window_start,
                    end_period=window_end,
                )
                j_res = validate_join(candidate, repo_root)
                if not j_res.passed:
                    raise LakehouseError(
                        j_res.refusal_code or "join_refused",
                        j_res.refusal_reason or "Join doğrulaması başarısız",
                    )
                if j_res.capability_ref is None:
                    raise LakehouseError(
                        "join_refused", "Join doğrulaması yürütme yetkisi üretmedi"
                    )
                join_output = execute_validated_join(
                    repo_root,
                    j_res.capability_ref,
                    snapshots[ds_list[0]],
                    snapshots[ds_list[1]],
                    capabilities[ds_list[0]],
                    capabilities[ds_list[1]],
                )

            table = build_series_table(
                effective_series_ids,
                catalog=catalog,
                repo_root=repo_root,
                start_period=window_start,
                end_period=window_end,
                target_frequency=request.target_frequency,
            )
            if join_output is not None:
                table = series_table_from_validated_join(table, join_output)
        else:
            panel = build_panel_table(
                effective_series_ids,
                catalog=catalog,
                repo_root=repo_root,
                start_period=window_start,
                end_period=window_end,
            )
            table = reduce_panel_to_series(panel, request.entity)
        held["table"] = table
        if extended is not None:
            outcome, metadata = _extension_outcome(
                store,
                run_id=run_id,
                parent=parent,
                extended=extended,
                parent_evidence=parent_evidence,
                addition=table,
            )
            held["artifact"] = metadata
            return outcome

        warnings: list[str] = []
        missing = sum(
            1
            for row in table.rows
            for column in table.columns
            if row.get(column.name) is None
        )
        if missing:
            # Section 3: a gap stays NULL and is never filled silently, so the
            # only remaining duty is to say it is there.
            warnings.append(
                f"Tabloda {missing} boş hücre var; eksik gözlem sıfıra çevrilmedi."
            )

        summary = _summary(table, catalog=catalog)
        if summary["raw_value_only"]:
            warnings.append(
                "native_only seriler kaynak frekansındaki ham değerlerdir; "
                "semantik review tamamlanana kadar dönüşüm ve analiz kapalıdır."
            )
        if request.target_frequency is not None:
            summary["frequency_conversion"] = {
                "target_frequency": request.target_frequency.value,
                "policy": "config/policy/frequency.v1.json",
            }
        artifact_ids: tuple[str, ...] = ()
        if store is not None:
            # Published inside the handler on purpose: a store failure declares
            # an error_code, so it refuses through the same envelope as a
            # catalog refusal instead of escaping as an exception.
            #
            # `runtime_frequency` is the fact `analytics/_series.py::table_frequency`
            # reads instead of ever guessing from how a period string is spelled
            # (a quarterly period and a monthly one both look like `YYYY-MM`).
            # Every column here shares one frequency by construction --
            # `_columns()` in `lakehouse/tables.py` stamps `target_frequency`
            # uniformly when a conversion was requested, and `_require_single_grain`
            # refuses a mixed table otherwise -- so the first column speaks for all.
            # Only stamped when it is not `table_frequency`'s own default
            # (monthly): every other published table keeps carrying no
            # evidence at all, exactly as before this field existed, so
            # `agent/executor.py::_lineage_hash`'s repeated-call fingerprint
            # (which treats "no evidence" as one comparable state) is
            # unaffected for the overwhelming monthly case.
            evidence = _table_evidence(table, catalog=catalog)
            metadata = publish_table(
                store,
                run_id=run_id,
                producer_kind="tool",
                producer=TOOL_NAME,
                table=table,
                evidence=evidence,
                parent=parent,
            )
            held["artifact"] = metadata
            artifact_ids = (metadata.artifact_id,)
            summary["artifact_version"] = metadata.version
            summary["table_sha256"] = metadata.table.sha256

        return ToolOutcome(
            summary=summary, warnings_tr=warnings, artifact_ids=artifact_ids
        )

    result = call_tool(TOOL_NAME, handler)
    if result.status is ExecutionStatus.OK:
        return LakehouseCall(
            result=result,
            table=held.get("table"),
            artifact=held.get("artifact"),
        )
    return LakehouseCall(result=result)
