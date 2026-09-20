"""Build one verified monthly table from human phrases already in the catalog."""

from __future__ import annotations

import hashlib
import json

from pydantic import BaseModel, ConfigDict, Field

from ...catalog import load_catalog, resolve_series
from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...evidence.recipe_claims import registered_series_table_claim
from ...lakehouse import LakehouseError, build_series_table, load_datasets
from ...scripts.spec import ExecutionContext, ScriptExecutionError, recipe_definition
from ...scripts.caveats import descriptive_caveats
from ...scripts.value_extractors import registered_series_table_values
from ..column_semantics import resolve


SCRIPT_REF = ScriptRef(script_id="build_registered_series_table", version="1.0.0")
EVIDENCE_ID = "registered-series-table-v1"
REQUIREMENT_ID = "R_registered_series_table"
PLAN_VERIFIER_IDS = (
    "flexible_series.registered_table",
    "common.evidence_binding",
    "common.series_binding",
)
MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


class RegisteredSeriesTableParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    series_queries: tuple[str, ...] = Field(min_length=1, max_length=5)
    start_month: str = Field(pattern=MONTH_PATTERN)
    end_month: str = Field(pattern=MONTH_PATTERN)


def _dataset_hash(table, repo_root) -> str:
    snapshots = load_datasets(repo_root)
    bound = sorted(
        {
            f"{column.dataset_id}:{snapshots[column.dataset_id].sha256}"
            for column in table.columns
        }
    )
    return hashlib.sha256(
        json.dumps(bound, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()


def build_registered_series_table(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, RegisteredSeriesTableParams):
        raise TypeError("RegisteredSeriesTableParams is required")
    if params.start_month > params.end_month:
        raise ScriptExecutionError(
            "arguments_invalid", "start_month must not be after end_month"
        )
    catalog = load_catalog(context.repo_root)
    resolutions = [
        resolve_series(
            query,
            catalog=catalog,
            period=(params.start_month, params.end_month),
        )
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
            start_period=params.start_month,
            end_period=params.end_month,
        )
    except LakehouseError as exc:
        raise ScriptExecutionError(exc.error_code, str(exc)) from exc

    output = [
        {"month_start": str(row[table.period_column])[:7], **{
            column.name: row.get(column.name) for column in table.columns
        }}
        for row in table.rows
    ]
    semantics = [
        resolve(column.name, repo_root=context.repo_root) for column in table.columns
    ]
    sources = list(
        dict.fromkeys(item.source_url for item in semantics if item is not None)
    )
    evidence = {
        "evidence_id": EVIDENCE_ID,
        "dataset_sha256": _dataset_hash(table, context.repo_root),
        "series_ids": list(table.series_ids),
        "snapshot_ids": list(table.snapshot_ids),
        "resolution_phrase_sha256": [item.phrase_sha256 for item in resolutions],
        "window": {"start": params.start_month, "end": params.end_month},
        "columns": [column.name for column in table.columns],
    }
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary={
                "series_ids": list(table.series_ids),
                "columns": [column.name for column in table.columns],
                "start_month": output[0]["month_start"],
                "end_month": output[-1]["month_start"],
                "row_count": len(output),
            },
            evidence_ids=[EVIDENCE_ID],
            sources=sources,
            warnings_tr=[],
        ),
        answer_tr="Katalogdaki kayıtlı seriler doğrulanmış tek tabloda hazırlandı.",
        table_rows=output,
        evidence=evidence,
    )


DEFINITION = recipe_definition(
    script_ref=SCRIPT_REF,
    name_tr="Katalogdaki serilerden genel aylık tablo",
    description_tr=(
        "Yalnızca katalogda hazır ve tekil biçimde eşleşen aylık serileri "
        "kullanıcının dönem aralığında tek tabloya getirir. Oran, reel seri, "
        "ilişki veya nedensellik üretmez; soruya özel tariflerin yerine seçilmez."
    ),
    params_model=RegisteredSeriesTableParams,
    handler=build_registered_series_table,
    requirement_ids=(REQUIREMENT_ID,),
    verifier_ids=PLAN_VERIFIER_IDS,
    verified_value_extractor=registered_series_table_values,
    claim_renderer=registered_series_table_claim,
    caveat_provider=descriptive_caveats,
    public_tool="lakehouse",
    domain="core",
    input_kind="catalog",
    capability_categories=("katalog serilerinden genel tablolar",),
)
