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

from ..contracts import (
    ActiveArtifactRef,
    ExecutionStatus,
    Frequency,
    SeriesMeta,
    SeriesTable,
    TableArtifactMetadata,
    ToolResult,
)
from ..evidence.artifacts import ArtifactStore, publish_table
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


def _summary(table: SeriesTable) -> dict[str, object]:
    """Shape, not content, and a size that does not grow with the request.

    Per-series detail is deliberately left out. A twelve-series table would put
    twelve ids, units and rules into a 1 KB budget and the boundary would drop
    the whole digest as oversized -- a legitimate request failing on the shape
    of its own summary. The ids are already in the caller's request and on the
    table; what the model cannot get elsewhere is how much came back.
    """

    units = sorted({column.unit for column in table.columns})
    grains = sorted({column.frequency.value for column in table.columns})
    return {
        "row_count": len(table.rows),
        "series_count": len(table.columns),
        "start_period": table.periods[0] if table.periods else None,
        "end_period": table.periods[-1] if table.periods else None,
        "units": units,
        "grain": grains[0] if len(grains) == 1 else grains,
        "snapshot_ids": list(table.snapshot_ids),
    }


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
        resolved_series = list(request.series_ids)
        if request.queries:
            for q in request.queries:
                c_ref = resolve_catalog_series(
                    repo_root,
                    q,
                    period=(request.start_month, request.end_month),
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
                    start_period=request.start_month,
                    end_period=request.end_month,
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
                start_period=request.start_month,
                end_period=request.end_month,
                target_frequency=request.target_frequency,
            )
            if join_output is not None:
                table = series_table_from_validated_join(table, join_output)
        else:
            panel = build_panel_table(
                effective_series_ids,
                catalog=catalog,
                repo_root=repo_root,
                start_period=request.start_month,
                end_period=request.end_month,
            )
            table = reduce_panel_to_series(panel, request.entity)
        held["table"] = table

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

        summary = _summary(table)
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
            table_frequency_value = table.columns[0].frequency if table.columns else None
            evidence = (
                {"runtime_frequency": table_frequency_value.value}
                if table_frequency_value is not None
                and table_frequency_value is not Frequency.MONTHLY
                else None
            )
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
