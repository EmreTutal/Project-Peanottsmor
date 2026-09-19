"""Faz 2a: append registered catalog series to the active table, by month.

The generic form of what `append_housing_price_index` (KFE onto Q02) and
`append_mortgaged_sales_share` (housing sales onto Q02) each do for one series
and one parent: read a registered series for the active table's months and put
it next to what is already there, every existing cell untouched. Here the parent
may be any monthly table -- a recipe's, the Lakehouse tool's, a confirmed
external series -- and the series are named by the same catalog phrases
`build_registered_series_table` resolves, so the model never names a file.

Direction matters, and it is a rule rather than a limitation: the appended
series must cover every month of the active table. `common.series_binding`
refuses a series whose coverage is narrower than the table it backs, and a
column that is empty where the table has rows would be a gap this project never
fills. So a short external series is onboarded first and the long catalog
series are appended to it -- not the other way round.

The appended columns are catalog columns under the lakehouse's own names, so
their meaning comes from the registry: the analytics tools and the operator
continuation read them with no runtime semantics of their own.
"""

from __future__ import annotations

import hashlib
import json

from pydantic import BaseModel, ConfigDict, Field

from ...catalog import load_catalog, resolve_series
from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...lakehouse import LakehouseError, build_series_table, load_datasets
from ...scripts.spec import ExecutionContext, ScriptExecutionError
from ..column_semantics import resolve
from ._common import active_dataset_sha256, inherited_runtime_evidence, table_sha256
from .operator_continuation import require_monthly, row_period

SCRIPT_REF = ScriptRef(script_id="append_catalog_series_to_active_table", version="1.0.0")
EVIDENCE_ID = "append-catalog-series-v1"
REQUIREMENT_ID = "R_appended_catalog_series"


class AppendCatalogSeriesParams(BaseModel):
    """The window is the active table's; only the series are chosen."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_queries: tuple[str, ...] = Field(
        min_length=1,
        max_length=3,
        description=(
            "Aktif tabloya eklenecek, katalogda kayıtlı aylık serilerin kullanıcının "
            "kullandığı adları; dönem aktif tablodan alınır."
        ),
    )


def _dataset_sha256(context: ExecutionContext, table) -> str:
    """Parent binding plus the files the appended numbers were read from."""

    snapshots = load_datasets(context.repo_root)
    tokens = sorted(
        {
            f"parent:{active_dataset_sha256(context)}",
            *(
                f"{column.dataset_id}:{snapshots[column.dataset_id].sha256}"
                for column in table.columns
            ),
        }
    )
    return hashlib.sha256(
        json.dumps(tokens, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()


def append_catalog_series_to_active_table(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, AppendCatalogSeriesParams):
        raise TypeError("AppendCatalogSeriesParams is required")
    if context.active_artifact is None or not context.active_rows:
        raise ScriptExecutionError("missing_context", "Seri eklemek için aktif tablo gerekiyor")

    rows = context.active_rows
    periods = [row_period(row) for row in rows]
    require_monthly(periods)
    start, end = periods[0], periods[-1]

    catalog = load_catalog(context.repo_root)
    resolutions = [
        resolve_series(query, catalog=catalog, period=(start, end))
        for query in params.series_queries
    ]
    unresolved = [item for item in resolutions if item.verdict != "exact"]
    if unresolved:
        detail = "; ".join(item.reason_tr or item.verdict for item in unresolved)
        raise ScriptExecutionError("series_not_registered", detail)
    series_ids = tuple(dict.fromkeys(str(item.series_id) for item in resolutions))
    try:
        table = build_series_table(
            series_ids,
            catalog=catalog,
            repo_root=context.repo_root,
            start_period=start,
            end_period=end,
        )
    except LakehouseError as exc:
        raise ScriptExecutionError(exc.error_code, str(exc)) from exc

    added = [column.name for column in table.columns]
    existing = [name for name in added if name in rows[0]]
    if existing:
        raise ScriptExecutionError(
            "column_already_exists",
            f"Aktif tabloda zaten var: {', '.join(existing)}; üzerine yazılmaz",
        )
    by_month = {
        str(row[table.period_column])[:7]: {name: row.get(name) for name in added}
        for row in table.rows
    }
    missing = [
        f"{month}:{name}"
        for month in periods
        for name in added
        if by_month.get(month, {}).get(name) is None
    ]
    if missing:
        raise ScriptExecutionError(
            "data_out_of_range",
            "Eklenecek seri aktif tablonun bütün aylarını kapsamıyor: "
            + ", ".join(missing[:6]),
        )

    output: list[dict[str, object]] = []
    for period, row in zip(periods, rows, strict=True):
        enriched: dict[str, object] = dict(row)
        enriched.update(by_month[period])
        output.append(enriched)

    semantics = [resolve(name, repo_root=context.repo_root) for name in added]
    sources = list(
        dict.fromkeys(
            item.source_url
            for item in semantics
            if item is not None and item.source_url.startswith("https://")
        )
    )
    evidence: dict[str, object] = {
        **inherited_runtime_evidence(context),
        "evidence_id": EVIDENCE_ID,
        "dataset_sha256": _dataset_sha256(context, table),
        "series_ids": list(table.series_ids),
        "snapshot_ids": list(table.snapshot_ids),
        "resolution_phrase_sha256": [item.phrase_sha256 for item in resolutions],
        "added_columns": added,
        "parent": context.active_artifact.model_dump(mode="json"),
        "parent_table_sha256": table_sha256(rows),
    }
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary={
                "series_ids": list(table.series_ids),
                "added_columns": added,
                "added_count": len(added),
                "row_count": len(output),
                "start_month": start,
                "end_month": end,
            },
            evidence_ids=[EVIDENCE_ID],
            sources=sources,
        ),
        answer_tr="Katalogdaki seriler aktif tabloya eklendi.",
        table_rows=output,
        evidence=evidence,
    )
