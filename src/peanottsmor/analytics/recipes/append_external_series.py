"""Faz 3: append a confirmed external monthly series to the active table.

The counterpart of `append_catalog_series` for a series the user brought: the
same fetch, parse and refusal rules as onboarding (`fetch_confirmed_series`),
the same confirmation gate, but the observations are joined to the active table
instead of becoming a table of their own.

The join is where the decision lives, and it is never made silently. An external
series is usually shorter than a catalog table, and there are two honest
answers, chosen by `alignment_policy`:

* `require_full_coverage` (default) — the series must have a value for every
  active month; otherwise the request is refused and the refusal says that a
  comparison over the common period is possible if the user asks for it.
* `intersection` — the table is cut to the months both have, and the cut is
  stated: the parent and the new window, which months were dropped, and how
  many. Parent cells inside the window are carried byte for byte.

A padded column (empty where the source has no value) is not an option: it
would be a gap presented as a join. No overlap, or an overlap with holes in it,
is refused rather than published.
"""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.json_schema import SkipJsonSchema

from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...evidence.recipe_claims import append_external_series_claim
from ...scripts.spec import ExecutionContext, ScriptExecutionError, recipe_definition
from ...scripts.caveats import descriptive_caveats
from ...scripts.value_extractors import append_external_series_values
from ._common import active_dataset_sha256, inherited_runtime_evidence, table_sha256
from .external_monthly_series import fetch_confirmed_series
from .operator_continuation import require_monthly, row_period

SCRIPT_REF = ScriptRef(script_id="append_external_series_to_active_table", version="1.0.0")
EVIDENCE_ID = "append-external-series-v1"
REQUIREMENT_ID = "R_appended_external_series"
PLAN_VERIFIER_IDS = (
    "continuation.parent_window_preserved",
    "append.external_values",
    "common.evidence_binding",
    "common.series_binding",
)

AlignmentPolicy = Literal["require_full_coverage", "intersection"]


class AppendExternalSeriesParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    url: str = Field(min_length=8)
    series_name: str = Field(min_length=3, max_length=120)
    period_label: str = Field(min_length=1, max_length=80)
    value_label: str = Field(min_length=1, max_length=120)
    unit: str = Field(min_length=1, max_length=80)
    measure_type: Literal["stock", "flow", "rate", "index", "ratio"]
    expected_content_hint: Literal["auto", "html", "text", "excel", "pdf", "image"] = "auto"
    alignment_policy: AlignmentPolicy = Field(
        default="require_full_coverage",
        description=(
            "require_full_coverage: seri aktif tablonun bütün aylarını kapsamalı. "
            "intersection: yalnız kullanıcı iki seriyi ortak dönemde karşılaştırmak "
            "istediğini açıkça söylediyse; tablo ortak aylara kırpılır ve bu söylenir."
        ),
    )
    #: Set only by the orchestrator after the user answers the confirmation
    #: question, exactly as for onboarding; hidden from the model's schema.
    confirmed: SkipJsonSchema[bool] = False


def _window(months: list[str]) -> dict[str, object]:
    return {"start": months[0], "end": months[-1], "months": len(months)}


def append_external_series_to_active_table(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, AppendExternalSeriesParams):
        raise TypeError("AppendExternalSeriesParams is required")
    if context.active_artifact is None or not context.active_rows:
        raise ScriptExecutionError("missing_context", "Seri eklemek için aktif tablo gerekiyor")

    rows = context.active_rows
    parent_months = [row_period(row) for row in rows]
    require_monthly(parent_months)

    confirmed = fetch_confirmed_series(params)
    column = confirmed.column
    if column in rows[0]:
        raise ScriptExecutionError(
            "column_already_exists", f"{column!r} aktif tabloda zaten var; üzerine yazılmaz"
        )
    external = {period: value for period, value, _ in confirmed.observations}
    overlap = [month for month in parent_months if month in external]
    if not overlap:
        raise ScriptExecutionError(
            "data_out_of_range",
            f"Dış seri ({min(external)}..{max(external)}) ile aktif tablo "
            f"({parent_months[0]}..{parent_months[-1]}) arasında ortak ay yok",
        )
    if params.alignment_policy == "require_full_coverage" and overlap != parent_months:
        raise ScriptExecutionError(
            "alignment_required",
            f"Dış seri aktif tablonun {len(parent_months)} ayından yalnız {len(overlap)} "
            f"tanesini kapsıyor ({overlap[0]}..{overlap[-1]}). Tablo ortak döneme "
            "kırpılarak karşılaştırma istiyorsanız bunu açıkça belirtin.",
        )
    first, last = parent_months.index(overlap[0]), parent_months.index(overlap[-1])
    if overlap != parent_months[first : last + 1]:
        raise ScriptExecutionError(
            "data_precondition_failed",
            "Dış serinin aktif tabloyla ortak ayları kesintisiz değil; boşluk doldurulmaz",
        )

    kept = set(overlap)
    output: list[dict[str, object]] = []
    for month, row in zip(parent_months, rows, strict=True):
        if month in kept:
            enriched: dict[str, object] = dict(row)
            enriched[column] = external[month]
            output.append(enriched)
    dropped = [month for month in parent_months if month not in kept]

    semantics = {
        "series_id": confirmed.series_id,
        "stock_or_flow": params.measure_type,
        "unit": params.unit,
        "status": "ready",
        "source_url": confirmed.source_url,
        "aggregation_rule": "as_is_monthly",
    }
    fetched = confirmed.fetched
    runtime_series = {
        **semantics,
        "confirmed": True,
        "source_sha256": fetched.sha256,
        "coverage_start": confirmed.observations[0][0],
        "coverage_end": confirmed.observations[-1][0],
    }
    inherited = inherited_runtime_evidence(context)
    carried_semantics = dict(inherited.get("runtime_column_semantics") or {})
    carried_semantics[column] = semantics
    carried_series = [
        item
        for item in (inherited.get("runtime_series") or [])
        if isinstance(item, dict) and item.get("series_id") != confirmed.series_id
    ]
    carried_series.append(runtime_series)
    tokens = sorted({f"parent:{active_dataset_sha256(context)}", f"external:{fetched.sha256}"})
    dataset_sha256 = hashlib.sha256(
        json.dumps(tokens, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()

    evidence: dict[str, object] = {
        **inherited,
        "evidence_id": EVIDENCE_ID,
        "dataset_sha256": dataset_sha256,
        "series_ids": [confirmed.series_id],
        "source_media_type": fetched.media_type,
        "extraction_labels": {"period": params.period_label, "value": params.value_label},
        "extracted_observations": [
            {"period": period, "value": value, "locator": locator}
            for period, value, locator in confirmed.observations
        ],
        "alignment": {
            "policy": params.alignment_policy,
            "parent_window": _window(parent_months),
            "window": _window(overlap),
            "dropped_months": dropped,
            "dropped_count": len(dropped),
            "overlap_count": len(overlap),
        },
        "added_columns": [column],
        "parent": context.active_artifact.model_dump(mode="json"),
        "parent_table_sha256": table_sha256(rows),
        "runtime_column_semantics": carried_semantics,
        "runtime_series": carried_series,
    }
    warnings = (
        [
            f"Hizalama: tablo {parent_months[0]}–{parent_months[-1]} döneminden ortak döneme "
            f"({overlap[0]}–{overlap[-1]}) kırpıldı; {len(dropped)} ay dışarıda kaldı."
        ]
        if dropped
        else []
    )
    warnings.append("Birim ve ölçü türü otomatik tahmin edilmedi; kullanıcı onayıyla kaydedildi.")
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary={
                "column": column,
                "unit": params.unit,
                "measure_type": params.measure_type,
                "alignment_policy": params.alignment_policy,
                "row_count": len(output),
                "start_month": overlap[0],
                "end_month": overlap[-1],
                "parent_start_month": parent_months[0],
                "parent_end_month": parent_months[-1],
                "dropped_count": len(dropped),
            },
            evidence_ids=[EVIDENCE_ID],
            sources=[confirmed.source_url],
            warnings_tr=warnings,
        ),
        answer_tr="Dış kaynaktaki aylık seri aktif tabloya eklendi.",
        table_rows=output,
        evidence=evidence,
    )


DEFINITION = recipe_definition(
    script_ref=SCRIPT_REF,
    name_tr="Aktif tabloya dış kaynaktan seri ekleme",
    description_tr=(
        "Kullanıcının verdiği HTTPS URL, PDF, Excel, metin veya görseldeki tek "
        "aylık seriyi, kullanıcı birim ve ölçü türünü onayladıktan sonra aktif "
        "tabloya aynı aylarla eşleştirerek yeni sütun olarak ekler. Varsayılan "
        "hizalama tam kapsamdır; kullanıcı iki seriyi ortak dönemde "
        "karşılaştırmak istediğini açıkça söylerse alignment_policy=intersection "
        "ile tablo ortak aylara kırpılır ve bu söylenir. Aktif tablo yoksa veya "
        "seri katalogdaysa kullanılmaz."
    ),
    params_model=AppendExternalSeriesParams,
    handler=append_external_series_to_active_table,
    requirement_ids=(REQUIREMENT_ID,),
    verifier_ids=PLAN_VERIFIER_IDS,
    verified_value_extractor=append_external_series_values,
    claim_renderer=append_external_series_claim,
    caveat_provider=descriptive_caveats,
    public_tool="web_url",
    domain="core",
    input_kind="active_external_source",
    capability_categories=("aktif tabloya seri ekleme", "onaylı dış kaynak serileri"),
    requires_active_artifact=True,
)
