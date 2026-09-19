"""Q18 recipe: Borsa İstanbul Altın İşlemleri PDF vs EVDS BIST gold direction."""

from __future__ import annotations

import base64
import csv
import hashlib
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from ...catalog import load_catalog
from ...contracts import (
    ArtifactRef,
    ExecutionStatus,
    RecipePayload,
    ScriptRef,
    ScriptResult,
    SourceLocation,
    WebDataset,
)
from ...lakehouse import LakehouseError, build_series_table, column_name
from ...scripts.spec import ExecutionContext, ScriptExecutionError
from ...web.errors import WebError
from ...web.extractors.bist_gold import BistGoldTransactionsExtractor
from ...web.fetch import FetchedResource, SafeFetcher, redact_url_for_storage
from ...web.parsers import parse_html, parse_pdf
from ...web.source_policy import canonical_host, classify_url

SCRIPT_REF = ScriptRef(script_id="analyze_bist_gold_web", version="1.0.0")
PLAN_VERIFIER_IDS = (
    "web_bist.document_period",
    "web_bist.fields_and_units",
    "web_bist.evds_alignment",
    "web_bist.direction_recomputed",
    "web_bist.extraction_recomputed",
    "common.evidence_binding",
    "common.series_binding",
)
REQUIREMENT_ID = "R_web_bist_gold_table"
EVDS_SERIES_ID = "evds.bist_gold_close.try_per_gram"
EVDS_UNIT = "TL/gr"
QUANTITY_UNIT = "kg"
EVDS_CSV_RELATIVE = Path("data/handoff/agent_questions_full_v1/evds_bist_gold_monthly_latest.csv")
DEFAULT_LANDING_URL = (
    "https://www.borsaistanbul.com/veriler/"
    "kiymetli-madenler-ve-kiymetli-taslar-piyasasi/piyasa-verileri"
)
_PDF_MARKERS = ("kmp", "kmtp", "au", "altin", "altın")
# Landing page + two linked PDFs stays within the three-document workflow
# budget. The selected pair is still ordered by its extracted report period.
MAX_LINKED_PDF_FETCHES = 2
_injected_fetcher: ContextVar[SafeFetcher | None] = ContextVar(
    "analyze_bist_gold_web_fetcher", default=None
)


class AnalyzeBistGoldWebParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    landing_url: HttpUrl = Field(default=DEFAULT_LANDING_URL)


Params = AnalyzeBistGoldWebParams


@contextmanager
def using_fetcher(fetcher: SafeFetcher):
    token = _injected_fetcher.set(fetcher)
    try:
        yield
    finally:
        _injected_fetcher.reset(token)


def analyze_bist_gold_web(params: BaseModel, context: ExecutionContext) -> RecipePayload:
    if not isinstance(params, AnalyzeBistGoldWebParams):
        raise TypeError("AnalyzeBistGoldWebParams is required")
    try:
        return _analyze(params, context)
    except WebError as exc:
        raise ScriptExecutionError(exc.error_code, str(exc)) from exc
    except LakehouseError as exc:
        raise ScriptExecutionError(exc.error_code, str(exc)) from exc


handler = analyze_bist_gold_web


def _analyze(params: AnalyzeBistGoldWebParams, context: ExecutionContext) -> RecipePayload:
    fetcher = _resolve_fetcher()
    landing_url = str(params.landing_url)
    if classify_url(landing_url) != "reviewed_official":
        raise WebError(
            "source_policy_unresolved",
            "Q18 landing sayfası kayıtlı Borsa İstanbul kaynağı değil",
        )
    landing = fetcher.fetch(landing_url, expected_content_hint="html")
    if classify_url(landing.final_url) != "reviewed_official":
        raise WebError(
            "source_policy_unresolved",
            "Borsa İstanbul landing yönlendirmesi resmî alan adı dışında sonlandı",
        )
    html = parse_html(landing.content, source_url=landing.final_url)
    pdf_urls = select_official_gold_pdf_urls(html.links)
    if not pdf_urls:
        raise WebError(
            "source_policy_unresolved",
            "Resmî Altın İşlemleri PDF bağlantısı bulunamadı",
        )

    _, chosen_fetch, dataset = _select_latest_pdf(fetcher, pdf_urls)
    prices, dataset_sha256 = _load_evds_bist_gold(context.repo_root)
    monthly = _monthly_measures(dataset)
    overlap = tuple(period for period in monthly if period in prices)
    if len(overlap) < 2:
        raise ScriptExecutionError(
            "data_precondition_failed",
            "PDF miktarı ile EVDS BIST altın fiyatının örtüşen iki ayı yok",
        )

    rows: list[dict[str, str | float | bool | None]] = []
    previous: dict[str, Decimal] | None = None
    latest_price_dir = ""
    latest_qty_dir = ""
    latest_volume_dir = ""
    for period in overlap:
        measure = monthly[period]
        evds_price = prices[period]
        price_dir = _direction(previous["evds_price"], evds_price) if previous else None
        qty_dir = _direction(previous["quantity"], measure["quantity"]) if previous else None
        volume_dir = _direction(previous["volume_tl"], measure["volume_tl"]) if previous else None
        if price_dir is not None and qty_dir is not None:
            latest_price_dir = price_dir
            latest_qty_dir = qty_dir
            latest_volume_dir = volume_dir or ""
        rows.append(
            {
                "month_start": f"{period}-01",
                "period": period,
                "quantity": _number(measure["quantity"]),
                "quantity_unit": QUANTITY_UNIT,
                "volume_tl": _number(measure["volume_tl"]),
                "volume_tl_unit": "TL",
                "volume_usd": _number(measure["volume_usd"]),
                "volume_usd_unit": "USD",
                "volume_eur": _number(measure["volume_eur"]),
                "volume_eur_unit": "EUR",
                "evds_price": _number(evds_price),
                "evds_price_unit": EVDS_UNIT,
                "price_direction": price_dir,
                "quantity_direction": qty_dir,
                "volume_tl_direction": volume_dir,
            }
        )
        previous = {
            "evds_price": evds_price,
            "quantity": measure["quantity"],
            "volume_tl": measure["volume_tl"],
        }

    directions_same = latest_price_dir == latest_qty_dir
    report_period = _report_period_value(dataset)
    locators = {
        f"{value.period}:{value.field_id}": value.source.locator
        for value in dataset.values
        if value.source.locator
    }
    for row in rows:
        period = str(row["period"])
        row["quantity_locator"] = locators.get(f"{period}:quantity")
        row["volume_tl_locator"] = locators.get(f"{period}:volume_tl")
        row["volume_usd_locator"] = locators.get(f"{period}:volume_usd")
        row["volume_eur_locator"] = locators.get(f"{period}:volume_eur")
    evidence_id = "q18-bist-gold-web-v1"
    sources = tuple(
        dict.fromkeys(
            (
                redact_url_for_storage(landing.final_url),
                redact_url_for_storage(chosen_fetch.final_url),
            )
        )
    )
    first, last = rows[0], rows[-1]
    summary = {
        "report_period": report_period,
        "latest_period": last["period"],
        "overlap_start": first["period"],
        "overlap_end": last["period"],
        "overlap_month_count": len(rows),
        "quantity_unit": QUANTITY_UNIT,
        "evds_price_unit": EVDS_UNIT,
        "price_direction": latest_price_dir,
        "quantity_direction": latest_qty_dir,
        "volume_tl_direction": latest_volume_dir,
        "directions_same": directions_same,
        "selection_rule": "extracted_report_period",
        "document_sha256": chosen_fetch.sha256,
        "candidate_pdf_count": len(pdf_urls),
    }
    answer_tr = _answer_tr(rows, summary)
    return RecipePayload(
        result=ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=SCRIPT_REF,
            summary=summary,
            evidence_ids=[evidence_id],
            sources=list(sources),
        ),
        answer_tr=answer_tr,
        table_rows=rows,
        evidence={
            "evidence_id": evidence_id,
            "dataset_sha256": dataset_sha256,
            "document_sha256": chosen_fetch.sha256,
            "document_base64": base64.standard_b64encode(chosen_fetch.content).decode("ascii"),
            "parser_ref": {"script_id": "pdf_text", "version": "1.0.0"},
            "extractor_ref": {
                "script_id": BistGoldTransactionsExtractor.spec.script_ref.script_id,
                "version": BistGoldTransactionsExtractor.spec.script_ref.version,
            },
            "series_ids": [EVDS_SERIES_ID],
            "landing_url": redact_url_for_storage(landing.final_url),
            "pdf_url": redact_url_for_storage(chosen_fetch.final_url),
            "candidate_pdf_urls": [
                redact_url_for_storage(url) for url in pdf_urls
            ],
            "selection_rule": "extracted_report_period",
            "report_period": report_period,
            "extracted_months": list(monthly),
            "overlap_months": list(overlap),
            "page_locators": [locator for locator in locators.values() if locator],
            "value_locators": locators,
            "extracted_values": [
                {
                    "period": value.period,
                    "field_id": value.field_id,
                    "value": str(value.normalized_value),
                    "unit": value.unit,
                    "currency": value.currency,
                    "locator": value.source.locator,
                    "page": value.source.page,
                }
                for value in dataset.values
            ],
            "evds_unit": EVDS_UNIT,
            "quantity_unit": QUANTITY_UNIT,
        },
    )


def select_official_gold_pdf_urls(links: tuple[str, ...]) -> tuple[str, ...]:
    """Keep reviewed-official KMP gold PDFs in HTML document order. No JS, no filename sort."""

    selected: list[str] = []
    for link in links:
        if _is_official_gold_pdf(link) and link not in selected:
            selected.append(link)
    return tuple(selected[:MAX_LINKED_PDF_FETCHES])


def _is_official_gold_pdf(url: str) -> bool:
    parsed = urlparse(url)
    if (parsed.scheme or "").casefold() != "https" or not parsed.hostname:
        return False
    if canonical_host(parsed.hostname) != "borsaistanbul.com":
        return False
    if classify_url(url) != "reviewed_official":
        return False
    path = (parsed.path or "").casefold()
    if not path.endswith(".pdf"):
        return False
    return any(marker in path for marker in _PDF_MARKERS)


def _resolve_fetcher() -> SafeFetcher:
    injected = _injected_fetcher.get()
    if injected is not None:
        return injected
    return SafeFetcher()


def _select_latest_pdf(
    fetcher: SafeFetcher, pdf_urls: tuple[str, ...]
) -> tuple[str, FetchedResource, WebDataset]:
    ranked: list[tuple[str, str, FetchedResource, WebDataset]] = []
    last_error: Exception | None = None
    extractor = BistGoldTransactionsExtractor()
    for url in pdf_urls:
        try:
            fetched = fetcher.fetch(url, expected_content_hint="pdf")
            if classify_url(fetched.final_url) != "reviewed_official":
                raise WebError(
                    "source_policy_unresolved",
                    "Borsa İstanbul PDF yönlendirmesi resmî alan adı dışında sonlandı",
                )
            parsed = parse_pdf(fetched.content)
            source = SourceLocation(
                url=fetched.final_url,
                sha256=fetched.sha256,
                fetched_at=fetched.fetched_at,
                extraction_method="pdf_text",
            )
            artifact = ArtifactRef(
                artifact_id="doc_bist_gold_pdf",
                version=1,
                kind="document",
                relative_path="data/artifacts/doc_bist_gold_pdf/v0001/document.bin",
                media_type="application/pdf",
                sha256=fetched.sha256,
            )
            dataset = extractor.extract(
                parsed, document_artifact=artifact, source=source
            )
            ranked.append((_latest_period(dataset), url, fetched, dataset))
        except WebError as exc:
            last_error = exc
            continue
    if not ranked:
        if last_error is not None:
            raise last_error
        raise WebError(
            "extraction_schema_mismatch",
            "Altın İşlemleri PDF'i çıkarılamadı",
        )
    ranked.sort(key=lambda item: item[0], reverse=True)
    _end, url, fetched, dataset = ranked[0]
    return url, fetched, dataset


def _latest_period(dataset: WebDataset) -> str:
    months = [value.period for value in dataset.values if value.period]
    iso = [period for period in months if len(period) == 7 and period[4] == "-"]
    if iso:
        return max(iso)
    spans = [period for period in months if "/" in period]
    if spans:
        return max(span.split("/")[-1] for span in spans)
    raise WebError("extraction_schema_mismatch", "PDF rapor dönemi okunamadı")


def _report_period_value(dataset: WebDataset) -> str:
    for value in dataset.values:
        if value.field_id == "report_period":
            return str(value.normalized_value)
    return _period_span(tuple(_monthly_measures(dataset)))


def _period_span(months: tuple[str, ...]) -> str:
    if len(months) == 1:
        return months[0]
    return f"{months[0]}/{months[-1]}"


def _monthly_measures(dataset: WebDataset) -> dict[str, dict[str, Decimal]]:
    grouped: dict[str, dict[str, Decimal]] = {}
    for value in dataset.values:
        if value.field_id == "report_period" or not value.period or "/" in value.period:
            continue
        if not isinstance(value.normalized_value, Decimal):
            continue
        fields = grouped.setdefault(value.period, {})
        if value.field_id in fields:
            raise WebError(
                "extraction_schema_mismatch",
                f"Yinelenen aylık alan: {value.period}/{value.field_id}",
            )
        fields[value.field_id] = value.normalized_value
    ordered: dict[str, dict[str, Decimal]] = {}
    for period in sorted(grouped):
        fields = grouped[period]
        missing = [
            name
            for name in ("quantity", "volume_tl", "volume_usd", "volume_eur")
            if name not in fields
        ]
        if missing:
            raise WebError(
                "extraction_schema_mismatch",
                "Aylık miktar ve hacim alanları eksik",
            )
        ordered[period] = fields
    return ordered


def _load_evds_bist_gold(repo_root: Path) -> tuple[dict[str, Decimal], str]:
    csv_path = repo_root / EVDS_CSV_RELATIVE
    if not csv_path.is_file():
        raise ScriptExecutionError(
            "data_precondition_failed",
            "Pinlenmiş EVDS BIST altın dosyası yok",
        )
    digest = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    prices = _try_series_table(repo_root)
    if prices is None:
        prices = _read_pinned_csv(csv_path)
    if not prices:
        raise ScriptExecutionError(
            "data_precondition_failed",
            "EVDS BIST altın kapanış serisi boş",
        )
    return prices, digest


def _try_series_table(repo_root: Path) -> dict[str, Decimal] | None:
    try:
        table = build_series_table(
            (EVDS_SERIES_ID,),
            catalog=load_catalog(repo_root),
            repo_root=repo_root,
            start_period="2000-01",
            end_period="2100-12",
        )
    except LakehouseError:
        return None
    column = column_name(EVDS_SERIES_ID)
    prices: dict[str, Decimal] = {}
    for row in table.rows:
        period = str(row.get("period", ""))[:7]
        raw = row.get(column)
        if not period or raw is None:
            continue
        prices[period] = Decimal(str(raw))
    return prices


def _read_pinned_csv(path: Path) -> dict[str, Decimal]:
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    prices: dict[str, Decimal] = {}
    for row in rows:
        period = str(row.get("month", ""))[:7]
        raw = str(row.get("bist_gold_close_try_per_gram", "")).strip()
        if len(period) != 7 or not raw:
            continue
        prices[period] = Decimal(raw)
    return prices


def _direction(previous: Decimal, current: Decimal) -> str:
    if current > previous:
        return "up"
    if current < previous:
        return "down"
    return "unchanged"


def _number(value: Decimal) -> float:
    return float(value)


def _fmt(value: object) -> str:
    number = Decimal(str(value))
    if number == number.to_integral_value():
        return f"{int(number)}"
    return format(number.normalize(), "f")


def _direction_tr(direction: str) -> str:
    return {"up": "yükseldi", "down": "geriledi", "unchanged": "değişmedi"}[direction]


def _answer_tr(
    rows: list[dict[str, str | float | bool | None]],
    summary: dict[str, object],
) -> str:
    first, last = rows[0], rows[-1]
    same = "aynıdır" if summary["directions_same"] else "aynı değildir"
    return (
        f"Borsa İstanbul Altın İşlemleri belgesinin rapor dönemi "
        f"{summary['report_period']}. İşlem miktarı {_fmt(first['quantity'])} "
        f"{first['quantity_unit']} düzeyinden {_fmt(last['quantity'])} "
        f"{last['quantity_unit']} düzeyine {_direction_tr(str(summary['quantity_direction']))}. "
        f"EVDS BIST altın kapanışı ({last['evds_price_unit']}) {_fmt(first['evds_price'])} "
        f"düzeyinden {_fmt(last['evds_price'])} düzeyine "
        f"{_direction_tr(str(summary['price_direction']))}. "
        f"Fiyat yönü ile işlem miktarı yönü {same}. Nedensellik iddiası yoktur."
    )

