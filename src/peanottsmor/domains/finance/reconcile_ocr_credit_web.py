"""Q19 recipe: OCR total-credit stocks reconciled with the BDDK lakehouse series.

Fetch is public HTTPS unless a test transport is injected for one exact URL.
Percent change is computed from the reconciled pair by code, never from OCR.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from ...catalog import load_catalog
from ...contracts import (
    ArtifactRef,
    ExecutionStatus,
    MeasureType,
    RecipePayload,
    ScriptRef,
    ScriptResult,
    SourceLocation,
)
from ...lakehouse import LakehouseError, build_series_table, column_name, load_datasets
from ...scripts.spec import ExecutionContext, ScriptExecutionError
from ...web.errors import WebError
from ...web.extractors.ocr_credit import (
    LABEL,
    OcrCreditExtractor,
    REQUIRED_PERIODS,
    SCRIPT_REF as EXTRACTOR_REF,
    fingerprint_ocr,
)
from ...web.fetch import FetchTransport, SafeFetcher, redact_url_for_storage
from ...web.ocr import MiaOcrEngine
from ...web.parsers import OcrEngine, ParserRegistry
from ...web.verification import WebObservation, percent_change, reconcile_values
from ...analytics.column_semantics import resolve


SCRIPT_REF = ScriptRef(script_id="reconcile_ocr_credit_web", version="1.0.0")
SERIES_ID = "bddk.total_credit.month_end"
EVIDENCE_ID = "q19-ocr-credit-reconciliation-v1"
REQUIREMENT_ID = "R_web_ocr_credit_reconciliation"
PLAN_VERIFIER_IDS = (
    "web_ocr.document_integrity",
    "web_ocr.labels_periods_units",
    "web_ocr.lakehouse_reconciliation",
    "web_ocr.percent_change_recomputed",
    "common.evidence_binding",
    "common.series_binding",
)
START_MONTH = REQUIRED_PERIODS[0]
END_MONTH = REQUIRED_PERIODS[1]
PUBLIC_IMAGE_URL = (
    "https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/main/"
    "q19_total_credit.png"
)
_injected_transport: ContextVar[FetchTransport | None] = ContextVar(
    "reconcile_ocr_credit_web_transport", default=None
)
_injected_ocr_engine: ContextVar[OcrEngine | None] = ContextVar(
    "reconcile_ocr_credit_web_ocr_engine", default=None
)


@contextmanager
def using_inputs(transport: FetchTransport, ocr_engine: OcrEngine):
    """Temporarily supply deterministic web/OCR inputs to registry execution.

    The registry invokes recipe handlers with only ``params`` and ``context``.
    Fixture evaluation therefore cannot pass the existing keyword-only test
    doubles directly.  Context-local overrides preserve the production path,
    avoid process-wide monkeypatching and mirror the Q17/Q18 fixture hooks.
    """

    transport_token = _injected_transport.set(transport)
    ocr_token = _injected_ocr_engine.set(ocr_engine)
    try:
        yield
    finally:
        _injected_ocr_engine.reset(ocr_token)
        _injected_transport.reset(transport_token)


class Params(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    url: str = Field(min_length=8)
    start_month: str = Field(default=START_MONTH, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    end_month: str = Field(default=END_MONTH, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    tolerance: Decimal = Field(default=Decimal("0"))


def handler(
    params: BaseModel,
    context: ExecutionContext,
    *,
    transport: FetchTransport | None = None,
    ocr_engine: OcrEngine | None = None,
) -> RecipePayload:
    if not isinstance(params, Params):
        raise TypeError("Params is required")
    active_transport = transport if transport is not None else _injected_transport.get()
    active_ocr_engine = (
        ocr_engine if ocr_engine is not None else _injected_ocr_engine.get()
    )
    try:
        return _reconcile(
            params,
            context,
            transport=active_transport,
            ocr_engine=active_ocr_engine,
        )
    except WebError as exc:
        raise ScriptExecutionError(exc.error_code, str(exc)) from exc
    except LakehouseError as exc:
        raise ScriptExecutionError(exc.error_code, str(exc)) from exc


def _reconcile(
    params: Params,
    context: ExecutionContext,
    *,
    transport: FetchTransport | None,
    ocr_engine: OcrEngine | None,
) -> RecipePayload:
    if params.start_month != START_MONTH or params.end_month != END_MONTH:
        raise ScriptExecutionError(
            "arguments_invalid",
            "Bu recipe yalnız 2025-12 ve 2026-06 dönem çiftini uzlaştırır",
        )
    if transport is None:
        fetcher = SafeFetcher()
    else:
        fetcher = SafeFetcher(
            transport=transport,
            test_allowed_urls=frozenset({params.url}),
        )
    fetched = fetcher.fetch(params.url, expected_content_hint="image")
    engine = ocr_engine or _configured_ocr_engine()
    parsed = ParserRegistry().parse(
        fetched.content,
        media_type=fetched.media_type,
        source_url=fetched.final_url,
        ocr_engine=engine,
    )
    hashes = fingerprint_ocr(parsed)
    document_artifact = ArtifactRef(
        artifact_id="q19_ocr_credit_document",
        version=1,
        kind="document",
        relative_path="memory/q19_total_credit.png",
        media_type=fetched.media_type,
        sha256=fetched.sha256,
    )
    source = SourceLocation(
        url=fetched.final_url,
        sha256=fetched.sha256,
        fetched_at=fetched.fetched_at,
        extraction_method=EXTRACTOR_REF.script_id,
    )
    dataset = OcrCreditExtractor().extract(
        parsed, document_artifact=document_artifact, source=source
    )
    web_by_period = {
        value.period: value
        for value in dataset.values
        if value.period is not None
    }
    catalog = load_catalog(context.repo_root)
    table = build_series_table(
        (SERIES_ID,),
        catalog=catalog,
        repo_root=context.repo_root,
        start_period=START_MONTH,
        end_period=END_MONTH,
    )
    series_column = column_name(SERIES_ID)
    lakehouse_by_period: dict[str, Decimal] = {}
    for row in table.rows:
        period = str(row[table.period_column])[:7]
        if period not in REQUIRED_PERIODS:
            continue
        cell = row[series_column]
        if cell is None:
            raise ScriptExecutionError(
                "data_precondition_failed",
                f"{SERIES_ID}: {period} için değer yok",
            )
        lakehouse_by_period[period] = Decimal(str(cell))
    if set(lakehouse_by_period) != set(REQUIRED_PERIODS):
        raise ScriptExecutionError(
            "data_precondition_failed",
            "Lakehouse 2025-12 ve 2026-06 satırlarını vermedi",
        )

    web_obs = tuple(
        WebObservation.build(
            period=period,
            value=web_by_period[period].normalized_value,
            unit="TRY_million",
            measure_type=MeasureType.STOCK,
            locator=web_by_period[period].source.locator
            or web_by_period[period].source.region
            or "",
            currency="TRY",
        )
        for period in REQUIRED_PERIODS
    )
    lake_obs = tuple(
        WebObservation.build(
            period=period,
            value=lakehouse_by_period[period],
            unit="TRY_million",
            measure_type=MeasureType.STOCK,
            locator=f"lakehouse:{SERIES_ID}:{period}",
            currency="TRY",
        )
        for period in REQUIRED_PERIODS
    )
    reconciliation = reconcile_values(web_obs, lake_obs, tolerance=params.tolerance)
    matched = reconciliation.matched
    change: Decimal | None = None
    if matched:
        change = percent_change(lake_obs[0], lake_obs[1])

    snapshots = load_datasets(context.repo_root)
    dataset_id = table.columns[0].dataset_id
    dataset_sha256 = snapshots[dataset_id].sha256
    official_url = _official_source_url(context.repo_root)
    fetched_source = redact_url_for_storage(fetched.final_url)
    sources = [official_url]
    if fetched_source.startswith("https://") and fetched_source not in sources:
        sources.insert(0, fetched_source)
    width = int(parsed.metadata.get("width") or 0)
    height = int(parsed.metadata.get("height") or 0)
    ocr_model_id = str(
        getattr(engine, "model", None) or parsed.metadata.get("ocr_engine") or engine.name
    )
    locators = {
        period: (
            web_by_period[period].source.region
            or web_by_period[period].source.locator
            or ""
        )
        for period in REQUIRED_PERIODS
    }
    rows: list[dict[str, str | int | bool | None]] = []
    for rec in reconciliation.rows:
        if rec.period not in REQUIRED_PERIODS:
            continue
        rows.append(
            {
                "month_start": f"{rec.period}-01",
                "period": rec.period,
                "label": LABEL,
                "unit": "TRY_million",
                "measure_type": "stock",
                "web_value": _as_int(rec.web_value),
                "lakehouse_value": _as_int(rec.reference_value),
                "matched": rec.matched,
                "locator": locators[rec.period],
                "percent_change": str(change) if change is not None else None,
            }
        )
    rows.sort(key=lambda row: str(row["period"]))

    if matched:
        status = ExecutionStatus.OK
        error_code = None
        answer = _answer_match(rows, change)
    else:
        status = ExecutionStatus.INCONCLUSIVE
        error_code = "source_reconciliation_failed"
        answer = (
            "Görselden okunan toplam kredi stokları ile BDDK aylık lakehouse "
            "serisi aynı dönemlerde uyuşmuyor. Her iki gözlem kayıtlıdır; "
            "yüzde değişim yayımlanmadı."
        )

    summary: dict[str, object] = {
        "start_month": START_MONTH,
        "end_month": END_MONTH,
        "matched": matched,
        "percent_change": str(change) if change is not None else None,
        "image_sha256": fetched.sha256,
        "image_width": width,
        "image_height": height,
        "ocr_model_id": ocr_model_id,
        "extraction_method": EXTRACTOR_REF.script_id,
        "ocr_raw_sha256": hashes["ocr_raw_sha256"],
        "ocr_normalized_sha256": hashes["ocr_normalized_sha256"],
        "unit": "TRY_million",
        "measure_type": "stock",
    }
    evidence: dict[str, object] = {
        "evidence_id": EVIDENCE_ID,
        "dataset_sha256": dataset_sha256,
        "series_ids": [SERIES_ID],
        "snapshot_ids": list(table.snapshot_ids),
        "image_sha256": fetched.sha256,
        "image_width": width,
        "image_height": height,
        "ocr_model_id": ocr_model_id,
        "extraction_method": EXTRACTOR_REF.script_id,
        "ocr_raw_sha256": hashes["ocr_raw_sha256"],
        "ocr_normalized_sha256": hashes["ocr_normalized_sha256"],
        "fixture_url": redact_url_for_storage(params.url),
        "ocr_raw_text": parsed.text,
        "reconciliation": {
            "matched": matched,
            "tolerance": str(params.tolerance),
            "rows": [
                {
                    "period": item.period,
                    "web_value": _as_int(item.web_value),
                    "lakehouse_value": _as_int(item.reference_value),
                    "matched": item.matched,
                    "locator": locators[item.period] if item.period in locators else "",
                }
                for item in reconciliation.rows
            ],
        },
        "semantics": {
            "label": LABEL,
            "unit": "TRY_million",
            "measure_type": "stock",
            "periods": list(REQUIRED_PERIODS),
        },
    }
    return RecipePayload(
        result=ScriptResult(
            status=status,
            script_ref=SCRIPT_REF,
            summary=summary,
            evidence_ids=[EVIDENCE_ID],
            sources=sources,
            warnings_tr=[
                "Değerler ay sonu stok bakiyesidir; yeni kullandırım değildir."
            ],
            error_code=error_code,
        ),
        answer_tr=answer,
        table_rows=rows,
        evidence=evidence,
    )


def _official_source_url(repo_root: Path) -> str:
    semantics = resolve(column_name(SERIES_ID), repo_root=repo_root)
    if semantics is None or not semantics.source_url.startswith("https://"):
        raise ScriptExecutionError(
            "evidence_binding_incomplete",
            "Katalogda HTTPS BDDK kaynağı yok",
        )
    return semantics.source_url


def _configured_ocr_engine() -> OcrEngine:
    from ...config.settings import Settings

    settings = Settings.from_env()
    if not settings.mia_api_key:
        raise WebError("ocr_required", "OCR motoru yapılandırılmadı")
    return MiaOcrEngine(
        api_key=settings.require_mia_key(),
        base_url=settings.mia_base_url,
        model=settings.mia_ocr_model,
    )


def _as_int(value: Decimal | int | None) -> int | None:
    if value is None:
        return None
    return int(value)


def _format_tr_int(value: int) -> str:
    digits = f"{value:d}"
    parts: list[str] = []
    while digits:
        parts.append(digits[-3:])
        digits = digits[:-3]
    return ".".join(reversed(parts))


def _format_tr_percent(value: Decimal) -> str:
    quantized = value.quantize(Decimal("0.01"))
    return f"%{quantized:.2f}".replace(".", ",")


def _answer_match(
    rows: list[dict[str, str | int | bool | None]], change: Decimal | None
) -> str:
    start, end = rows[0], rows[1]
    start_web = int(start["web_value"])
    end_web = int(end["web_value"])
    return (
        f"Görseldeki {LABEL.lower()} stoku {start['period']} döneminde "
        f"{_format_tr_int(start_web)} milyon TL, {end['period']} döneminde "
        f"{_format_tr_int(end_web)} milyon TL olarak okundu ve BDDK aylık "
        f"serisiyle uzlaştı. Dönemler arası yüzde değişim "
        f"{_format_tr_percent(change) if change is not None else '—'}."
    )

