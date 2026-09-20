"""Controlled onboarding of one explicitly described monthly external series."""

from __future__ import annotations

import hashlib
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.json_schema import SkipJsonSchema

from ...catalog import fold, load_catalog, resolve_series
from ...contracts import ExecutionStatus, RecipePayload, ScriptRef, ScriptResult
from ...evidence.recipe_claims import external_monthly_series_claim
from ...lakehouse import LakehouseError, build_series_table, load_datasets
from ...scripts.spec import ExecutionContext, ScriptExecutionError, recipe_definition
from ...scripts.caveats import descriptive_caveats
from ...scripts.value_extractors import external_monthly_series_values
from ...web.errors import WebError
from ...web.fetch import FetchTransport, SafeFetcher, redact_url_for_storage
from ...web.ocr import MiaOcrEngine
from ...web.parsers import OcrEngine, ParsedDocument, ParserRegistry
from ..column_semantics import resolve


SCRIPT_REF = ScriptRef(script_id="onboard_external_monthly_series", version="1.0.0")
EVIDENCE_ID = "external-monthly-series-v1"
REQUIREMENT_ID = "R_external_monthly_series_table"
PLAN_VERIFIER_IDS = (
    "flexible_series.external_table",
    "common.evidence_binding",
    "common.series_binding",
)
_PERIOD = re.compile(r"(?<!\d)(20\d{2})[-/.](0?[1-9]|1[0-2])(?!\d)")
_YEAR = re.compile(r"(?<!\d)(20\d{2})(?!\d)")
_TURKISH_MONTHS = {
    "ocak": 1,
    "subat": 2,
    "mart": 3,
    "nisan": 4,
    "mayis": 5,
    "haziran": 6,
    "temmuz": 7,
    "agustos": 8,
    "eylul": 9,
    "ekim": 10,
    "kasim": 11,
    "aralik": 12,
}
_MONTH_WORD = re.compile(
    r"(?i)\b(ocak|şubat|subat|mart|nisan|mayıs|mayis|haziran|temmuz|"
    r"ağustos|agustos|eylül|eylul|ekim|kasım|kasim|aralık|aralik)\b"
)
_NUMBER = re.compile(r"[-+]?\d[\d .]*(?:,\d+|\.\d+)?")
_injected_transport: ContextVar[FetchTransport | None] = ContextVar(
    "external_monthly_series_transport", default=None
)
_injected_ocr: ContextVar[OcrEngine | None] = ContextVar(
    "external_monthly_series_ocr", default=None
)


@contextmanager
def using_inputs(transport: FetchTransport, ocr_engine: OcrEngine | None = None):
    transport_token = _injected_transport.set(transport)
    ocr_token = _injected_ocr.set(ocr_engine)
    try:
        yield
    finally:
        _injected_ocr.reset(ocr_token)
        _injected_transport.reset(transport_token)


class ExternalMonthlySeriesParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    url: str = Field(min_length=8)
    series_name: str = Field(min_length=3, max_length=120)
    period_label: str = Field(min_length=1, max_length=80)
    value_label: str = Field(min_length=1, max_length=120)
    unit: str = Field(min_length=1, max_length=80)
    measure_type: Literal["stock", "flow", "rate", "index", "ratio"]
    comparison_series_queries: tuple[str, ...] = Field(
        default=(),
        max_length=4,
        description="Aynı tabloya eklenecek, katalogda kayıtlı aylık karşılaştırma serileri.",
    )
    expected_content_hint: Literal["auto", "html", "text", "excel", "pdf", "image"] = "auto"
    #: Set only by the orchestrator after the user answers the confirmation
    #: question. Hidden from the model's schema, and discarded if the model
    #: sends it anyway, so a proposal can never approve itself.
    confirmed: SkipJsonSchema[bool] = False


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


def _month(raw: object) -> str | None:
    text = str(raw).strip()
    match = _PERIOD.search(text)
    if match:
        return f"{int(match.group(1)):04d}-{int(match.group(2)):02d}"
    years = _YEAR.findall(text)
    month_numbers = {
        number
        for token in fold(text).split()
        for number in (_TURKISH_MONTHS.get(token),)
        if number is not None
    }
    if len(years) == 1 and len(month_numbers) == 1:
        return f"{int(years[0]):04d}-{month_numbers.pop():02d}"
    return None


def _month_from_parts(year_raw: object, month_raw: object) -> str | None:
    """Read an explicitly labelled year/month pair without inferring columns."""

    try:
        year_value = Decimal(str(year_raw).strip())
        if year_value != year_value.to_integral_value():
            return None
        year = int(year_value)
    except (InvalidOperation, ValueError):
        return None
    month_text = str(month_raw).strip()
    try:
        month_value = Decimal(month_text)
        month = (
            int(month_value)
            if month_value == month_value.to_integral_value()
            else 0
        )
    except InvalidOperation:
        month = _TURKISH_MONTHS.get(fold(month_text), 0)
    if 2000 <= year <= 2099 and 1 <= month <= 12:
        return f"{year:04d}-{month:02d}"
    return None


def _period_labels(period_label: str) -> tuple[str, ...]:
    labels = tuple(
        fold(part) for part in period_label.split("|") if fold(part)
    )
    if len(labels) not in {1, 2}:
        raise ScriptExecutionError(
            "arguments_invalid",
            "Dönem etiketi tek sütun veya 'Yıl|Ay' biçiminde iki sütun olmalı",
        )
    return labels


def _remove_period_text(line: str) -> str:
    rest = _PERIOD.sub(" ", line, count=1)
    if rest != line:
        return rest
    rest = _YEAR.sub(" ", line, count=1)
    return _MONTH_WORD.sub(" ", rest, count=1)


#: Measures whose values are small and often carry three decimals, so "3,125"
#: is as likely a decimal as a thousands group. For these the reading is refused
#: rather than guessed; stocks and flows keep the Turkish thousands convention.
_NO_THOUSANDS_GUESS = frozenset({"rate", "ratio", "index"})


def _refuse_ambiguous(raw: object, measure_type: str) -> None:
    if measure_type in _NO_THOUSANDS_GUESS:
        raise ScriptExecutionError(
            "malformed_document",
            f"{str(raw).strip()!r} ondal\u0131k m\u0131 binlik mi belirsiz; "
            f"{measure_type} t\u00fcr\u00fcnde tahmin edilmez",
        )


def _number(raw: object, *, measure_type: str) -> float:
    text = str(raw).strip().replace("\u00a0", "").replace(" ", "")
    if not text:
        raise ValueError("empty")
    if "," in text and "." in text:
        decimal = "," if text.rfind(",") > text.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        text = text.replace(thousands, "").replace(decimal, ".")
    elif "," in text:
        tail = text.rsplit(",", 1)[1]
        if len(tail) == 3 and text.count(",") == 1:
            _refuse_ambiguous(raw, measure_type)
        text = text.replace(",", "." if len(tail) != 3 else "")
    elif text.count(".") == 1 and len(text.rsplit(".", 1)[1]) == 3:
        _refuse_ambiguous(raw, measure_type)
        text = text.replace(".", "")
    elif text.count(".") > 1:
        text = text.replace(".", "")
    try:
        return float(Decimal(text))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"not numeric: {raw!r}") from exc


def _from_tables(
    parsed: ParsedDocument, period_label: str, value_label: str, measure_type: str
) -> list[tuple[str, float, str]]:
    wanted_period = _period_labels(period_label)
    wanted_value = fold(value_label)
    candidates: list[list[tuple[str, float, str]]] = []
    for table in parsed.tables:
        for header_index, row in enumerate(table.rows):
            normalized = [fold(str(cell.value or "")) for cell in row]
            if (
                any(label not in normalized for label in wanted_period)
                or wanted_value not in normalized
            ):
                continue
            period_indices = tuple(normalized.index(label) for label in wanted_period)
            value_index = normalized.index(wanted_value)
            extracted: list[tuple[str, float, str]] = []
            for data_row in table.rows[header_index + 1:]:
                if max(*period_indices, value_index) >= len(data_row):
                    continue
                period = (
                    _month(data_row[period_indices[0]].value)
                    if len(period_indices) == 1
                    else _month_from_parts(
                        data_row[period_indices[0]].value,
                        data_row[period_indices[1]].value,
                    )
                )
                if period is None:
                    continue
                try:
                    value = _number(
                        data_row[value_index].value, measure_type=measure_type
                    )
                except ValueError as exc:
                    raise ScriptExecutionError(
                        "malformed_document",
                        f"{period} için değer sayısal değil",
                    ) from exc
                extracted.append(
                    (period, value, data_row[value_index].locator)
                )
            if extracted:
                candidates.append(extracted)
    if len(candidates) > 1:
        raise ScriptExecutionError(
            "arguments_invalid", "Etiketler belgede birden fazla tabloyla eşleşti"
        )
    return candidates[0] if candidates else []


def _from_text(
    parsed: ParsedDocument, period_label: str, value_label: str, measure_type: str
) -> list[tuple[str, float, str]]:
    """Read the one block of dated lines directly under the labelled header.

    Only the block is read: lines before the header and anything after the
    first blank or non-data line belong to other parts of the document, and a
    stray dated line there must not join the series.
    """

    lines = parsed.text.splitlines()
    wanted_period = _period_labels(period_label)
    wanted_value = fold(value_label)
    headers = [
        index
        for index, line in enumerate(lines)
        if all(label in fold(line) for label in wanted_period)
        and wanted_value in fold(line)
    ]
    if not headers:
        return []
    if len(headers) > 1:
        raise ScriptExecutionError(
            "arguments_invalid", "Etiketler belgede birden fazla blokla eşleşti"
        )
    if len(wanted_period) == 2:
        header = lines[headers[0]]
        delimiter = ";" if ";" in header else "\t" if "\t" in header else None
        if delimiter is None:
            return []
        header_cells = [fold(cell) for cell in header.split(delimiter)]
        if (
            any(label not in header_cells for label in wanted_period)
            or wanted_value not in header_cells
        ):
            return []
        year_index, month_index = (
            header_cells.index(label) for label in wanted_period
        )
        value_index = header_cells.index(wanted_value)
        extracted: list[tuple[str, float, str]] = []
        for line_number, line in enumerate(
            lines[headers[0] + 1:], start=headers[0] + 2
        ):
            if not line.strip():
                break
            cells = line.split(delimiter)
            if max(year_index, month_index, value_index) >= len(cells):
                break
            period = _month_from_parts(cells[year_index], cells[month_index])
            if period is None:
                break
            try:
                value = _number(cells[value_index], measure_type=measure_type)
            except ValueError as exc:
                raise ScriptExecutionError(
                    "malformed_document", f"{period} için değer sayısal değil"
                ) from exc
            extracted.append((period, value, f"line:{line_number}"))
        return extracted
    extracted: list[tuple[str, float, str]] = []
    for line_number, line in enumerate(lines[headers[0] + 1:], start=headers[0] + 2):
        period = _month(line)
        if period is None:
            break
        rest = _remove_period_text(line)
        matches = _NUMBER.findall(rest)
        if len(matches) != 1:
            raise ScriptExecutionError(
                "malformed_document",
                f"{period} satırında tek değer yok; hangi sütunun seri olduğu belirsiz",
            )
        try:
            value = _number(matches[0], measure_type=measure_type)
        except ValueError as exc:
            raise ScriptExecutionError(
                "malformed_document", f"{period} için değer sayısal değil"
            ) from exc
        extracted.append((period, value, f"line:{line_number}"))
    return extracted


def _validated_observations(
    parsed: ParsedDocument, period_label: str, value_label: str, measure_type: str
) -> list[tuple[str, float, str]]:
    observations = _from_tables(parsed, period_label, value_label, measure_type)
    if not observations:
        observations = _from_text(parsed, period_label, value_label, measure_type)
    if len(observations) < 2:
        raise ScriptExecutionError(
            "malformed_document",
            "Açık etiketlerle en az iki aylık gözlem çıkarılamadı",
        )
    periods = [item[0] for item in observations]
    if len(set(periods)) != len(periods):
        raise ScriptExecutionError(
            "arguments_invalid", "Aynı ay için birden fazla değer bulundu"
        )
    return sorted(observations, key=lambda item: item[0])


@dataclass(frozen=True)
class ConfirmedSeries:
    """One external monthly series, fetched, parsed and validated -- nothing else.

    Shared by every recipe that takes an external series (onboarding it as a new
    table, appending it to the active one), so the safety boundary, the parser
    and the refusal rules exist once. What a recipe does with the observations
    -- a new table, a join, a comparison -- is the recipe's own business.
    """

    fetched: object
    observations: list[tuple[str, float, str]]
    source_url: str
    series_id: str
    column: str


def fetch_confirmed_series(params: BaseModel) -> ConfirmedSeries:
    """Fetch and read the series the user confirmed, or refuse with a routable code.

    `params` needs `confirmed`, `url`, `expected_content_hint`, `period_label`,
    `value_label`, `measure_type` and `series_name`; both external recipes'
    parameter models carry them.
    """

    if not getattr(params, "confirmed", False):
        raise ScriptExecutionError(
            "clarification_required",
            "Dış seri, kullanıcı önerilen birim ve ölçü türünü onaylamadan alınmaz",
        )
    transport = _injected_transport.get()
    fetcher = (
        SafeFetcher()
        if transport is None
        else SafeFetcher(transport=transport, test_allowed_urls=frozenset({params.url}))
    )
    try:
        fetched = fetcher.fetch(
            params.url, expected_content_hint=params.expected_content_hint
        )
        ocr = _injected_ocr.get()
        if fetched.media_type.startswith("image/") and ocr is None:
            ocr = _configured_ocr_engine()
        parsed = ParserRegistry().parse(
            fetched.content,
            media_type=fetched.media_type,
            source_url=fetched.final_url,
            ocr_engine=ocr,
        )
    except WebError as exc:
        raise ScriptExecutionError(exc.error_code, str(exc)) from exc

    observations = _validated_observations(
        parsed, params.period_label, params.value_label, params.measure_type
    )
    source_url = redact_url_for_storage(fetched.final_url)
    if not source_url.startswith("https://"):
        raise ScriptExecutionError(
            "evidence_binding_incomplete", "Yayımlanan kaynak HTTPS olmalı"
        )
    identity = hashlib.sha256(
        f"{source_url}\n{fold(params.series_name)}".encode("utf-8")
    ).hexdigest()[:12]
    slug = "_".join(fold(params.series_name).split())[:48] or identity
    return ConfirmedSeries(
        fetched=fetched,
        observations=observations,
        source_url=source_url,
        series_id=f"runtime.web.{identity}",
        column=f"external_{slug}",
    )


def onboard_external_monthly_series(
    params: BaseModel, context: ExecutionContext
) -> RecipePayload:
    if not isinstance(params, ExternalMonthlySeriesParams):
        raise TypeError("ExternalMonthlySeriesParams is required")
    confirmed = fetch_confirmed_series(params)
    fetched = confirmed.fetched
    observations = confirmed.observations
    source_url = confirmed.source_url
    series_id = confirmed.series_id
    column = confirmed.column
    external_by_month = {period: value for period, value, _ in observations}
    catalog_series_ids: tuple[str, ...] = ()
    comparison_hashes: list[str] = []
    comparison_columns: list[str] = []
    comparison_by_month: dict[str, dict[str, object]] = {}
    snapshots: list[str] = []
    catalog_sources: list[str] = []
    if params.comparison_series_queries:
        catalog = load_catalog(context.repo_root)
        resolutions = [
            resolve_series(
                query,
                catalog=catalog,
                period=(observations[0][0], observations[-1][0]),
            )
            for query in params.comparison_series_queries
        ]
        unresolved = [item for item in resolutions if item.verdict != "exact"]
        if unresolved:
            detail = "; ".join(item.reason_tr or item.verdict for item in unresolved)
            raise ScriptExecutionError("series_not_registered", detail)
        catalog_series_ids = tuple(
            dict.fromkeys(str(item.series_id) for item in resolutions)
        )
        comparison_hashes = [item.phrase_sha256 for item in resolutions]
        try:
            comparison = build_series_table(
                catalog_series_ids,
                catalog=catalog,
                repo_root=context.repo_root,
                start_period=observations[0][0],
                end_period=observations[-1][0],
            )
        except LakehouseError as exc:
            raise ScriptExecutionError(exc.error_code, str(exc)) from exc
        comparison_columns = [item.name for item in comparison.columns]
        comparison_by_month = {
            str(row[comparison.period_column])[:7]: {
                name: row.get(name) for name in comparison_columns
            }
            for row in comparison.rows
        }
        snapshots = list(comparison.snapshot_ids)
        catalog_sources = list(
            dict.fromkeys(
                item.source_url
                for item in (
                    resolve(name, repo_root=context.repo_root)
                    for name in comparison_columns
                )
                if item is not None
            )
        )
    months = sorted(set(external_by_month) | set(comparison_by_month))
    rows = [
        {
            "month_start": period,
            column: external_by_month.get(period),
            **comparison_by_month.get(
                period, {name: None for name in comparison_columns}
            ),
        }
        for period in months
    ]
    semantics = {
        "series_id": series_id,
        "stock_or_flow": params.measure_type,
        "unit": params.unit,
        "status": "ready",
        "source_url": source_url,
        "aggregation_rule": "as_is_monthly",
    }
    runtime_series = {
        **semantics,
        "confirmed": True,
        "source_sha256": fetched.sha256,
        "coverage_start": observations[0][0],
        "coverage_end": observations[-1][0],
    }
    dataset_sha256 = fetched.sha256
    if catalog_series_ids:
        dataset_registry = load_datasets(context.repo_root)
        dataset_tokens = sorted(
            {
                f"external:{fetched.sha256}",
                *(
                    f"{item.dataset_id}:{dataset_registry[item.dataset_id].sha256}"
                    for item in comparison.columns
                ),
            }
        )
        import json

        dataset_sha256 = hashlib.sha256(
            json.dumps(
                dataset_tokens, separators=(",", ":"), ensure_ascii=True
            ).encode("utf-8")
        ).hexdigest()
    evidence = {
        "evidence_id": EVIDENCE_ID,
        "dataset_sha256": dataset_sha256,
        "series_ids": [series_id, *catalog_series_ids],
        "snapshot_ids": snapshots,
        "comparison_resolution_phrase_sha256": comparison_hashes,
        "source_media_type": fetched.media_type,
        "extraction_labels": {
            "period": params.period_label,
            "value": params.value_label,
        },
        "extracted_observations": [
            {"period": period, "value": value, "locator": locator}
            for period, value, locator in observations
        ],
        "runtime_column_semantics": {column: semantics},
        "runtime_series": [runtime_series],
    }
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary={
                "series_id": series_id,
                "column": column,
                "columns": [column, *comparison_columns],
                "unit": params.unit,
                "measure_type": params.measure_type,
                "start_month": observations[0][0],
                "end_month": observations[-1][0],
                "row_count": len(rows),
            },
            evidence_ids=[EVIDENCE_ID],
            sources=list(dict.fromkeys([source_url, *catalog_sources])),
            warnings_tr=[
                "Birim ve ölçü türü otomatik tahmin edilmedi; kullanıcı onayıyla kaydedildi."
            ],
        ),
        answer_tr="Dış kaynaktaki aylık seri, onaylanan anlamıyla doğrulanmış tabloya alındı.",
        table_rows=rows,
        evidence=evidence,
    )


DEFINITION = recipe_definition(
    script_ref=SCRIPT_REF,
    name_tr="Onaylı dış kaynaktan aylık seri alma",
    description_tr=(
        "Yeni bir HTTPS URL, PDF, Excel, metin veya görseldeki tek aylık "
        "seriyi; dönem/değer etiketleri, birim ve ölçü türü kullanıcıca açıkça "
        "onaylandıysa tabloya alır. Bilinen BDDK/EVDS sorularını veya mevcut "
        "web tariflerini devralmaz ve semantik tahmin etmez."
    ),
    params_model=ExternalMonthlySeriesParams,
    handler=onboard_external_monthly_series,
    requirement_ids=(REQUIREMENT_ID,),
    verifier_ids=PLAN_VERIFIER_IDS,
    verified_value_extractor=external_monthly_series_values,
    claim_renderer=external_monthly_series_claim,
    caveat_provider=descriptive_caveats,
    public_tool="web_url",
    domain="core",
    input_kind="external_source",
    capability_categories=("onaylı dış kaynak serileri",),
)
