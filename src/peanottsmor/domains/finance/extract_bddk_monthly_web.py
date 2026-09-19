"""Q17 recipe: read BDDK monthly housing-loan stocks from a web Excel.

The question asks for new originations (flow). The bulletin is month-end
stock. This handler still returns the located stock table; it does not
compute originations. An independent verifier is what turns the mismatch
into ``data_limitation_stock_flow``.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from ...contracts import (
    ArtifactRef,
    ExecutionStatus,
    MeasureType,
    RecipePayload,
    ScriptRef,
    ScriptResult,
    SourceLocation,
)
from ...scripts.spec import ExecutionContext, ScriptExecutionError
from ...web.errors import WebError
from ...web.extractors.bddk_monthly import BddkMonthlyExtractor
from ...web.fetch import FetchLimits, SafeFetcher, redact_url_for_storage
from ...web.isolation import parse_isolated
from ...web.source_policy import classify_url
from ...web.verification import require_measure_compatibility

SCRIPT_REF = ScriptRef(script_id="extract_bddk_monthly_web", version="1.0.0")
PLAN_VERIFIER_IDS = (
    "web_bddk.document_integrity",
    "web_bddk.period_cells",
    "web_bddk.measure_semantics",
    "common.evidence_binding",
)
REQUIREMENT_ID = "R_web_bddk_stock_flow_limitation"
EVIDENCE_ID = "q17-bddk-monthly-web-v1"
SERIES_IDS = ("web.bddk.housing_loans.monthly_stock",)
OFFICIAL_BDDK_MONTHLY_EXCEL_URL = (
    "https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisExceleAktar"
    "?baslangicYil=2024&baslangicAy=1&bitisYil=2024&bitisAy=12"
    "&periyot=1&paraBirimi=TL&taraf=10001&kalemSutun=1534"
)
REVIEWED_FETCH_LIMITS = FetchLimits(timeout_seconds=30.0)
ANSWER_TR = (
    "2024 yılı BDDK Aylık Bülten Excel dosyasındaki konut kredisi serisi "
    "ay sonu stok bakiyesidir; dönem içi yeni kullandırım (akım) değildir. "
    "İki ayın bakiyesi arasındaki fark geri ödemeleri, tasfiyeleri ve diğer "
    "akışları da içerdiği için yeni kullandırım olarak sunulamaz. "
    "İsterseniz yıl sonu bakiyeyi, dönem ortalama bakiyeyi veya gerçek bir "
    "kullandırım serisini ayrıca çıkarabilirim; bu soruda o alternatifler "
    "hesaplanmadı."
)
STOCK_FLOW_WARNING_TR = (
    "Ay sonu kredi bakiyesi yeni kullandırım değildir; geri ödeme ve diğer "
    "akışlar ayrıştırılamaz."
)
_injected_fetcher: ContextVar[SafeFetcher | None] = ContextVar(
    "extract_bddk_monthly_web_fetcher", default=None
)


@contextmanager
def using_fetcher(fetcher: SafeFetcher):
    token = _injected_fetcher.set(fetcher)
    try:
        yield
    finally:
        _injected_fetcher.reset(token)


class ExtractBddkMonthlyWebParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    url: HttpUrl
    expected_content_hint: Literal[
        "auto", "html", "text", "excel", "pdf", "image"
    ] = "excel"
    required_year: int = Field(default=2024, ge=2000, le=2100)


def extract_bddk_monthly_web(
    params: BaseModel,
    context: ExecutionContext,
    *,
    fetcher: SafeFetcher | None = None,
) -> RecipePayload:
    if not isinstance(params, ExtractBddkMonthlyWebParams):
        raise TypeError("ExtractBddkMonthlyWebParams is required")
    del context
    provided = fetcher if fetcher is not None else _injected_fetcher.get()
    if provided is None and classify_url(str(params.url)) != "reviewed_official":
        raise ScriptExecutionError(
            "source_policy_unresolved",
            "Q17 yalnız kayıtlı resmî BDDK kaynağını okuyabilir",
        )
    active_fetcher = provided or SafeFetcher(limits=REVIEWED_FETCH_LIMITS)
    try:
        fetched = active_fetcher.fetch(
            str(params.url),
            expected_content_hint=params.expected_content_hint,
        )
        if provided is None and classify_url(fetched.final_url) != "reviewed_official":
            raise WebError(
                "source_policy_unresolved",
                "BDDK indirmesi kayıtlı resmî alan adı dışında sonlandı",
            )
        parsed = parse_isolated(
            fetched.content,
            media_type=fetched.media_type,
            source_url=fetched.final_url,
        )
        document = ArtifactRef(
            artifact_id="web_bddk_monthly",
            version=1,
            kind="document",
            relative_path="data/artifacts/web_bddk_monthly/v0001/document.bin",
            media_type=fetched.media_type,
            sha256=fetched.sha256,
        )
        source = SourceLocation(
            url=fetched.final_url,
            sha256=fetched.sha256,
            fetched_at=fetched.fetched_at,
            extraction_method="excel",
        )
        dataset = BddkMonthlyExtractor(required_year=params.required_year).extract(
            parsed, document_artifact=document, source=source
        )
    except WebError as exc:
        raise ScriptExecutionError(exc.error_code, str(exc)) from exc

    warnings_tr = list(dataset.warnings_tr)
    try:
        require_measure_compatibility(
            source_measure=MeasureType.STOCK,
            requested_measure=MeasureType.FLOW,
        )
    except WebError as exc:
        if exc.error_code != "data_limitation_stock_flow":
            raise ScriptExecutionError(exc.error_code, str(exc)) from exc
        warnings_tr.append(STOCK_FLOW_WARNING_TR)

    table_rows: list[dict[str, str | float | int | bool | None]] = []
    for item in dataset.values:
        locator = item.source.locator or ""
        table_rows.append(
            {
                "period": item.period,
                "value": float(item.normalized_value),
                "unit": item.unit,
                "currency": item.currency,
                "measure_type": MeasureType.STOCK.value,
                "locator": locator,
                "sheet": item.source.sheet,
                "cell": item.source.cell,
            }
        )
    table_rows.sort(key=lambda row: str(row["period"]))
    sheet = next((str(row["sheet"]) for row in table_rows if row["sheet"]), None)
    summary: dict[str, object] = {
        "url": OFFICIAL_BDDK_MONTHLY_EXCEL_URL,
        "requested_url": redact_url_for_storage(str(params.url)),
        "final_url": redact_url_for_storage(fetched.final_url),
        "sha256": fetched.sha256,
        "sheet": sheet,
        "month_count": len(table_rows),
        "source_measure": MeasureType.STOCK.value,
        "requested_measure": MeasureType.FLOW.value,
        "official_url": OFFICIAL_BDDK_MONTHLY_EXCEL_URL,
    }
    sources = [OFFICIAL_BDDK_MONTHLY_EXCEL_URL]
    final_url = redact_url_for_storage(fetched.final_url)
    if classify_url(final_url) == "reviewed_official" and final_url not in sources:
        sources.append(final_url)
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.INCONCLUSIVE,
            script_ref=SCRIPT_REF,
            summary=summary,
            evidence_ids=[EVIDENCE_ID],
            sources=sources,
            warnings_tr=warnings_tr,
        ),
        answer_tr=ANSWER_TR,
        table_rows=table_rows,
        evidence={
            "evidence_id": EVIDENCE_ID,
            "dataset_sha256": fetched.sha256,
            "document_sha256": fetched.sha256,
            "series_ids": list(SERIES_IDS),
            "period": {"start": "2024-01", "end": "2024-12"},
            "sheet": sheet,
            "official_url": OFFICIAL_BDDK_MONTHLY_EXCEL_URL,
            "semantics": {
                "housing_loans": "monthly end-of-period stock, TRY million, nominal",
                "requested": "monthly new housing-loan originations (flow)",
            },
        },
    )

