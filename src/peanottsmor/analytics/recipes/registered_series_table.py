"""Build one verified monthly table from human phrases already in the catalog."""

from __future__ import annotations

import hashlib
import json

from pydantic import BaseModel, ConfigDict, Field

from ...catalog import load_catalog, resolve_series
from ...contracts import (
    CatalogResolutionRef,
    ExecutionStatus,
    RecipePayload,
    ScriptRef,
    ScriptResult,
    StepLifecycleState,
)
from ...evidence.recipe_claims import registered_series_table_claim
from ...lakehouse import (
    JoinCandidate,
    JoinCapabilityRef,
    LakehouseError,
    build_schema_snapshot,
    build_series_table,
    execute_validated_join,
    issue_schema_capability,
    load_datasets,
    resolve_catalog_series,
    series_table_from_validated_join,
    validate_join,
)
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

    # 1. Governed semantic discovery
    catalog_resolutions: list[CatalogResolutionRef] = []
    for query in params.series_queries:
        try:
            res_ref = resolve_catalog_series(
                context.repo_root,
                query,
                period=(params.start_month, params.end_month),
            )
            catalog_resolutions.append(res_ref)
        except LakehouseError as exc:
            raise ScriptExecutionError(exc.error_code, str(exc)) from exc

    legacy_resolutions = [
        resolve_series(
            query,
            catalog=catalog,
            period=(params.start_month, params.end_month),
        )
        for query in params.series_queries
    ]

    # 2. Schema snapshot and capability issuance (quality gates)
    snapshots = {}
    capabilities = {}
    datasets_by_id: dict[str, str] = {}
    for c_ref in catalog_resolutions:
        datasets_by_id[c_ref.dataset_id] = c_ref.matched_series_id
        if c_ref.dataset_id not in snapshots:
            try:
                snap = build_schema_snapshot(context.repo_root, c_ref.dataset_id)
                cap = issue_schema_capability(snap, c_ref.dataset_id)
                snapshots[c_ref.dataset_id] = snap
                capabilities[c_ref.dataset_id] = cap
            except LakehouseError as exc:
                raise ScriptExecutionError(exc.error_code, str(exc)) from exc

    # 3. Cross-dataset join validation and execution gate
    join_capabilities: list[JoinCapabilityRef] = []
    join_output = None
    if len(datasets_by_id) > 2:
        raise ScriptExecutionError(
            "multi_dataset_join_unsupported",
            "Tek tarifte ikiden fazla veri kümesi güvenli join sözleşmesinin dışında",
        )
    if len(datasets_by_id) == 2:
        if len(catalog_resolutions) != 2:
            raise ScriptExecutionError(
                "multi_series_cross_dataset_unsupported",
                "Cross-dataset join her veri kümesinden tam bir seri gerektirir",
            )
        ds_list = list(datasets_by_id.keys())
        left_ds, right_ds = ds_list[0], ds_list[1]
        cand = JoinCandidate(
            left_snapshot=snapshots[left_ds],
            right_snapshot=snapshots[right_ds],
            left_series_id=datasets_by_id[left_ds],
            right_series_id=datasets_by_id[right_ds],
            start_period=params.start_month,
            end_period=params.end_month,
        )
        j_res = validate_join(cand, context.repo_root)
        if not j_res.passed:
            raise ScriptExecutionError(
                j_res.refusal_code or "join_refused",
                j_res.refusal_reason or "Join doğrulaması başarısız",
            )
        join_cap = j_res.capability_ref
        if join_cap is None:
            raise ScriptExecutionError(
                "join_refused", "Join doğrulaması yürütme yetkisi üretmedi"
            )
        join_capabilities.append(join_cap)
        # Execute validated join physical gate
        join_output = execute_validated_join(
            context.repo_root,
            join_cap,
            snapshots[left_ds],
            snapshots[right_ds],
            capabilities[left_ds],
            capabilities[right_ds],
        )

    series_ids = tuple(dict.fromkeys(r.matched_series_id for r in catalog_resolutions))
    try:
        table = build_series_table(
            series_ids,
            catalog=catalog,
            repo_root=context.repo_root,
            start_period=params.start_month,
            end_period=params.end_month,
        )
        if join_output is not None:
            table = series_table_from_validated_join(table, join_output)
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
        "resolution_phrase_sha256": [item.phrase_sha256 for item in legacy_resolutions],
        "catalog_resolutions": [r.model_dump() for r in catalog_resolutions],
        "schema_snapshots": [s.model_dump() for s in snapshots.values()],
        "schema_capabilities": [c.model_dump() for c in capabilities.values()],
        "join_capabilities": [j.model_dump() for j in join_capabilities],
        "lifecycle_state": StepLifecycleState.PUBLISHED.value,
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
