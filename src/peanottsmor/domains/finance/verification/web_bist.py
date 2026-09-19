"""Independent checks for the Q18 BIST gold PDF + EVDS comparison table.

Arithmetic is copied here from the published rows. This module does not import
the recipe, so a shared helper cannot bless a wrong direction on both sides.
`extraction_recomputed` re-parses stored PDF bytes with the extractor, not the
recipe, so a shuffled table cannot survive a layout-faithful re-read.
"""

from __future__ import annotations

import base64
import csv
import hashlib
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ....contracts import ArtifactRef, SourceLocation
from ....contracts.orchestration import VerificationCheck
from ....web.errors import WebError
from ....web.extractors.bist_gold import BistGoldTransactionsExtractor
from ....web.parsers import parse_pdf
from ....verification.base import VerificationInput, decimal_of, failed, passed

DOCUMENT_PERIOD_ID = "web_bist.document_period"
FIELDS_AND_UNITS_ID = "web_bist.fields_and_units"
EVDS_ALIGNMENT_ID = "web_bist.evds_alignment"
DIRECTION_RECOMPUTED_ID = "web_bist.direction_recomputed"
EXTRACTION_RECOMPUTED_ID = "web_bist.extraction_recomputed"

EVDS_SERIES_ID = "evds.bist_gold_close.try_per_gram"
EVDS_CSV_RELATIVE = Path("data/handoff/agent_questions_full_v1/evds_bist_gold_monthly_latest.csv")
_REPO_ROOT = Path(__file__).resolve().parents[5]

REQUIRED_COLUMNS = (
    "month_start",
    "period",
    "quantity",
    "quantity_unit",
    "volume_tl",
    "volume_tl_unit",
    "volume_usd",
    "volume_usd_unit",
    "volume_eur",
    "volume_eur_unit",
    "evds_price",
    "evds_price_unit",
    "price_direction",
    "quantity_direction",
)
QUANTITY_UNITS = frozenset({"kg"})
PRICE_UNITS = frozenset({"tl/gr", "try_per_gram", "tl/gram"})
CURRENCY_UNITS = {
    "volume_tl_unit": frozenset({"tl", "try"}),
    "volume_usd_unit": frozenset({"usd"}),
    "volume_eur_unit": frozenset({"eur"}),
}

_PERIOD_RULE = (
    "Rapor dönemi belgeden çıkarılmış olmalı; 'en güncel' dosya adı sırasına "
    "göre değil çıkarılan döneme göre seçilmeli"
)
_UNIT_RULE = (
    "İşlem miktarı ile TL/USD/EUR hacimleri ayrı kalmalı; birimler görünür "
    "olmalı; bir kolonda para birimi karışmamalı"
)
_ALIGN_RULE = (
    "PDF miktarı ile EVDS BIST altın fiyatının örtüşen ayları olmalı; "
    "TL/gr fiyat ile miktar birimi toplanmamalı"
)
_DIRECTION_RULE = (
    "Fiyat ve miktar yönleri tablodaki satırlardan bağımsız yeniden hesaplanınca "
    "özetle aynı çıkmalı"
)
_EXTRACTION_RULE = (
    "Yayımlanan miktar ve TL/USD/EUR hacimleri saklanan PDF baytından extractor "
    "ile yeniden okununca aynı çıkmalı; belge hash'i ve hücre konumları kayıtlı olmalı"
)

_PUBLISHED_FIELDS = ("quantity", "volume_tl", "volume_usd", "volume_eur")


def verify_document_period(data: VerificationInput) -> VerificationCheck:
    try:
        periods = tuple(_period_of(row) for row in data.table_rows)
    except ValueError as exc:
        return failed(
            DOCUMENT_PERIOD_ID, _PERIOD_RULE, failure_code="document_period_unreadable", observed=str(exc)
        )
    if periods != tuple(sorted(periods)) or len(set(periods)) != len(periods):
        return failed(
            DOCUMENT_PERIOD_ID,
            _PERIOD_RULE,
            failure_code="document_period_mismatch",
            observed="dönemler sıralı ve tekrarsız değil",
        )
    report_period = str(data.summary.get("report_period") or data.evidence.get("report_period") or "")
    if not report_period:
        return failed(
            DOCUMENT_PERIOD_ID,
            _PERIOD_RULE,
            failure_code="document_period_mismatch",
            observed="rapor dönemi yok",
        )
    covered = _months_from_span(report_period)
    if covered and any(period < covered[0] or period > covered[-1] for period in periods):
        return failed(
            DOCUMENT_PERIOD_ID,
            _PERIOD_RULE,
            failure_code="document_period_mismatch",
            observed=f"tablo {periods[0]}..{periods[-1]}, rapor {report_period}",
        )
    latest = data.summary.get("latest_period")
    if latest != periods[-1]:
        return failed(
            DOCUMENT_PERIOD_ID,
            _PERIOD_RULE,
            failure_code="document_period_mismatch",
            observed=f"latest={latest!r} tablo={periods[-1]!r}",
        )
    rule = data.summary.get("selection_rule") or data.evidence.get("selection_rule")
    if rule != "extracted_report_period":
        return failed(
            DOCUMENT_PERIOD_ID,
            _PERIOD_RULE,
            failure_code="latest_not_period_based",
            observed=f"selection_rule={rule!r}",
        )
    pdf_url = str(data.evidence.get("pdf_url") or "")
    if pdf_url.rsplit("/", 1)[-1].lower().endswith(".pdf") and rule == "filename_sort":
        return failed(
            DOCUMENT_PERIOD_ID,
            _PERIOD_RULE,
            failure_code="latest_not_period_based",
            observed="dosya adı sırası",
        )
    return passed(DOCUMENT_PERIOD_ID, _PERIOD_RULE, observed=report_period)


def verify_fields_and_units(data: VerificationInput) -> VerificationCheck:
    missing = [name for name in REQUIRED_COLUMNS if name not in data.columns]
    if missing:
        return failed(
            FIELDS_AND_UNITS_ID,
            _UNIT_RULE,
            failure_code="fields_units_invalid",
            observed=f"eksik kolon: {', '.join(missing)}",
        )
    extracted = _extracted_by_period(data.evidence)
    for row in data.table_rows:
        try:
            period = _period_of(row)
            quantity_unit = _norm_unit(row.get("quantity_unit"))
            price_unit = _norm_unit(row.get("evds_price_unit"))
            if quantity_unit not in QUANTITY_UNITS:
                return failed(
                    FIELDS_AND_UNITS_ID,
                    _UNIT_RULE,
                    failure_code="fields_units_invalid",
                    observed=f"{period} miktar birimi {row.get('quantity_unit')!r}",
                )
            if price_unit not in PRICE_UNITS:
                return failed(
                    FIELDS_AND_UNITS_ID,
                    _UNIT_RULE,
                    failure_code="fields_units_invalid",
                    observed=f"{period} EVDS birimi {row.get('evds_price_unit')!r}",
                )
            if quantity_unit == price_unit:
                return failed(
                    FIELDS_AND_UNITS_ID,
                    _UNIT_RULE,
                    failure_code="fields_units_invalid",
                    observed="miktar ve fiyat birimi aynı",
                )
            units = {
                column: _norm_unit(row.get(column))
                for column in CURRENCY_UNITS
            }
            for column, allowed in CURRENCY_UNITS.items():
                if units[column] not in allowed:
                    return failed(
                        FIELDS_AND_UNITS_ID,
                        _UNIT_RULE,
                        failure_code="fields_units_invalid",
                        observed=f"{period} {column}={row.get(column)!r}",
                    )
            if len(set(units.values())) != 3:
                return failed(
                    FIELDS_AND_UNITS_ID,
                    _UNIT_RULE,
                    failure_code="fields_units_invalid",
                    observed="hacim para birimleri ayrışmıyor",
                )
            if extracted:
                expected = extracted.get(period, {})
                for field in _PUBLISHED_FIELDS:
                    if expected.get(field) is None:
                        return failed(
                            FIELDS_AND_UNITS_ID,
                            _UNIT_RULE,
                            failure_code="fields_units_invalid",
                            observed=f"{period} extracted_values {field} yok",
                        )
                    if decimal_of(row[field]) != expected[field]:
                        return failed(
                            FIELDS_AND_UNITS_ID,
                            _UNIT_RULE,
                            failure_code="fields_units_invalid",
                            observed=f"{period} {field} kolonu çıkarılan değerle uyuşmuyor",
                        )
            else:
                return failed(
                    FIELDS_AND_UNITS_ID,
                    _UNIT_RULE,
                    failure_code="fields_units_invalid",
                    observed="extracted_values yok",
                )
        except (KeyError, ValueError) as exc:
            return failed(
                FIELDS_AND_UNITS_ID,
                _UNIT_RULE,
                failure_code="fields_units_invalid",
                observed=str(exc),
            )
    return passed(FIELDS_AND_UNITS_ID, _UNIT_RULE, observed="kg + TL/USD/EUR + TL/gr")


def verify_evds_alignment(data: VerificationInput) -> VerificationCheck:
    series_ids = data.evidence.get("series_ids")
    if not isinstance(series_ids, (list, tuple)) or EVDS_SERIES_ID not in {str(item) for item in series_ids}:
        return failed(
            EVDS_ALIGNMENT_ID,
            _ALIGN_RULE,
            failure_code="evds_alignment_failed",
            observed="evds.bist_gold_close.try_per_gram bağlanmadı",
        )
    if any("gram_gold" in str(item) for item in series_ids):
        return failed(
            EVDS_ALIGNMENT_ID,
            _ALIGN_RULE,
            failure_code="evds_alignment_failed",
            observed="evds.gram_gold.try sessizce kullanılmamalı",
        )
    try:
        prices = _load_evds_prices()
        periods = tuple(_period_of(row) for row in data.table_rows)
    except ValueError as exc:
        return failed(
            EVDS_ALIGNMENT_ID, _ALIGN_RULE, failure_code="evds_alignment_failed", observed=str(exc)
        )
    overlap = tuple(period for period in periods if period in prices)
    if len(overlap) < 2:
        return failed(
            EVDS_ALIGNMENT_ID,
            _ALIGN_RULE,
            failure_code="evds_alignment_failed",
            observed=f"örtüşme {len(overlap)} ay",
        )
    for row in data.table_rows:
        period = _period_of(row)
        if period not in prices:
            return failed(
                EVDS_ALIGNMENT_ID,
                _ALIGN_RULE,
                failure_code="evds_alignment_failed",
                observed=f"{period} EVDS'te yok",
            )
        if _norm_unit(row.get("quantity_unit")) in PRICE_UNITS:
            return failed(
                EVDS_ALIGNMENT_ID,
                _ALIGN_RULE,
                failure_code="evds_alignment_failed",
                observed="miktar TL/gr ile karışmış",
            )
        if _norm_unit(row.get("evds_price_unit")) in QUANTITY_UNITS:
            return failed(
                EVDS_ALIGNMENT_ID,
                _ALIGN_RULE,
                failure_code="evds_alignment_failed",
                observed="fiyat kg ile karışmış",
            )
        if decimal_of(row["evds_price"]) != prices[period]:
            return failed(
                EVDS_ALIGNMENT_ID,
                _ALIGN_RULE,
                failure_code="evds_alignment_failed",
                observed=f"{period} EVDS fiyatı tabloda farklı",
            )
        # Mixing mass and TL/gr into one additive column is the failure mode.
        combined = row.get("quantity_plus_price")
        if combined is not None:
            return failed(
                EVDS_ALIGNMENT_ID,
                _ALIGN_RULE,
                failure_code="evds_alignment_failed",
                observed="miktar ve fiyat toplanmış",
            )
    return passed(EVDS_ALIGNMENT_ID, _ALIGN_RULE, observed=f"{overlap[0]}..{overlap[-1]}")


def verify_direction_recomputed(data: VerificationInput) -> VerificationCheck:
    rows = data.table_rows
    if len(rows) < 2:
        return failed(
            DIRECTION_RECOMPUTED_ID,
            _DIRECTION_RULE,
            failure_code="direction_mismatch",
            observed="yön için iki ay yok",
        )
    try:
        last_price = ""
        last_qty = ""
        for previous, current in zip(rows, rows[1:]):
            price_dir = _direction(
                decimal_of(previous["evds_price"]), decimal_of(current["evds_price"])
            )
            qty_dir = _direction(
                decimal_of(previous["quantity"]), decimal_of(current["quantity"])
            )
            if current.get("price_direction") != price_dir:
                return failed(
                    DIRECTION_RECOMPUTED_ID,
                    _DIRECTION_RULE,
                    failure_code="direction_mismatch",
                    observed=f"{_period_of(current)} fiyat yönü",
                )
            if current.get("quantity_direction") != qty_dir:
                return failed(
                    DIRECTION_RECOMPUTED_ID,
                    _DIRECTION_RULE,
                    failure_code="direction_mismatch",
                    observed=f"{_period_of(current)} miktar yönü",
                )
            last_price, last_qty = price_dir, qty_dir
    except (KeyError, ValueError) as exc:
        return failed(
            DIRECTION_RECOMPUTED_ID,
            _DIRECTION_RULE,
            failure_code="direction_mismatch",
            observed=str(exc),
        )
    claimed_price = data.summary.get("price_direction")
    claimed_qty = data.summary.get("quantity_direction")
    claimed_same = data.summary.get("directions_same")
    same = last_price == last_qty
    disagreements: list[str] = []
    if claimed_price != last_price:
        disagreements.append(f"fiyat {claimed_price!r}/{last_price!r}")
    if claimed_qty != last_qty:
        disagreements.append(f"miktar {claimed_qty!r}/{last_qty!r}")
    if claimed_same != same:
        disagreements.append(f"aynı mı {claimed_same!r}/{same!r}")
    if disagreements:
        return failed(
            DIRECTION_RECOMPUTED_ID,
            _DIRECTION_RULE,
            failure_code="direction_mismatch",
            observed="; ".join(disagreements),
        )
    return passed(
        DIRECTION_RECOMPUTED_ID,
        _DIRECTION_RULE,
        observed=f"fiyat {last_price}, miktar {last_qty}",
    )


def verify_extraction_recomputed(data: VerificationInput) -> VerificationCheck:
    pdf_url = str(data.evidence.get("pdf_url") or "")
    sha = str(data.evidence.get("document_sha256") or "")
    raw_b64 = data.evidence.get("document_base64")
    if not pdf_url.startswith("https://"):
        return failed(
            EXTRACTION_RECOMPUTED_ID,
            _EXTRACTION_RULE,
            failure_code="document_integrity_failed",
            observed="pdf_url HTTPS değil",
        )
    if len(sha) != 64 or not isinstance(raw_b64, str) or not raw_b64.strip():
        return failed(
            EXTRACTION_RECOMPUTED_ID,
            _EXTRACTION_RULE,
            failure_code="document_integrity_failed",
            observed="saklanan PDF baytı veya hash yok",
        )
    try:
        content = base64.b64decode(raw_b64.encode("ascii"), validate=True)
    except (ValueError, UnicodeEncodeError) as exc:
        return failed(
            EXTRACTION_RECOMPUTED_ID,
            _EXTRACTION_RULE,
            failure_code="document_integrity_failed",
            observed=f"PDF baytı okunamadı: {exc}",
        )
    if hashlib.sha256(content).hexdigest() != sha:
        return failed(
            EXTRACTION_RECOMPUTED_ID,
            _EXTRACTION_RULE,
            failure_code="document_integrity_failed",
            observed="document_sha256 saklanan baytla uyuşmuyor",
        )
    locators = data.evidence.get("value_locators")
    if not isinstance(locators, dict) or not locators:
        return failed(
            EXTRACTION_RECOMPUTED_ID,
            _EXTRACTION_RULE,
            failure_code="extraction_recompute_failed",
            observed="value_locators yok",
        )
    try:
        parsed = parse_pdf(content)
        dataset = BistGoldTransactionsExtractor().extract(
            parsed,
            document_artifact=ArtifactRef(
                artifact_id="q18_reparse",
                version=1,
                kind="document",
                relative_path="memory/q18_reparse.pdf",
                media_type="application/pdf",
                sha256=sha,
            ),
            source=SourceLocation(
                url=pdf_url,
                sha256=sha,
                fetched_at=datetime.now(tz=UTC),
                extraction_method="pdf_text",
            ),
        )
    except WebError as exc:
        return failed(
            EXTRACTION_RECOMPUTED_ID,
            _EXTRACTION_RULE,
            failure_code="extraction_recompute_failed",
            observed=str(exc),
        )
    recomputed: dict[str, dict[str, Decimal]] = {}
    for value in dataset.values:
        if value.field_id not in _PUBLISHED_FIELDS or not value.period:
            continue
        if not value.source.locator:
            return failed(
                EXTRACTION_RECOMPUTED_ID,
                _EXTRACTION_RULE,
                failure_code="extraction_recompute_failed",
                observed=f"{value.period} {value.field_id} locator yok",
            )
        recomputed.setdefault(value.period, {})[value.field_id] = Decimal(
            str(value.normalized_value)
        )
    recorded = _extracted_by_period(data.evidence)
    try:
        for row in data.table_rows:
            period = _period_of(row)
            expected = recomputed.get(period, {})
            published_recorded = recorded.get(period, {})
            for field in _PUBLISHED_FIELDS:
                if field not in expected:
                    return failed(
                        EXTRACTION_RECOMPUTED_ID,
                        _EXTRACTION_RULE,
                        failure_code="extraction_recompute_failed",
                        observed=f"{period} {field} PDF'ten yeniden okunamadı",
                    )
                if decimal_of(row[field]) != expected[field]:
                    return failed(
                        EXTRACTION_RECOMPUTED_ID,
                        _EXTRACTION_RULE,
                        failure_code="extraction_recompute_failed",
                        observed=f"{period} {field} tabloda PDF yeniden okumasıyla uyuşmuyor",
                    )
                if published_recorded.get(field) != expected[field]:
                    return failed(
                        EXTRACTION_RECOMPUTED_ID,
                        _EXTRACTION_RULE,
                        failure_code="extraction_recompute_failed",
                        observed=f"{period} {field} extracted_values PDF ile uyuşmuyor",
                    )
                locator_key = f"{period}:{field}"
                if not str(locators.get(locator_key) or "").strip():
                    return failed(
                        EXTRACTION_RECOMPUTED_ID,
                        _EXTRACTION_RULE,
                        failure_code="extraction_recompute_failed",
                        observed=f"{locator_key} konum kaydı yok",
                    )
    except (KeyError, ValueError) as exc:
        return failed(
            EXTRACTION_RECOMPUTED_ID,
            _EXTRACTION_RULE,
            failure_code="extraction_recompute_failed",
            observed=str(exc),
        )
    return passed(
        EXTRACTION_RECOMPUTED_ID,
        _EXTRACTION_RULE,
        observed=f"{len(data.table_rows)} ay PDF'ten yeniden okundu",
    )


def _period_of(row: dict[str, object]) -> str:
    raw = row.get("period")
    if isinstance(raw, str) and len(raw) >= 7 and raw[4] == "-":
        return raw[:7]
    start = row.get("month_start")
    if isinstance(start, str) and len(start) >= 7:
        return start[:7]
    raise ValueError(f"dönem okunamadı: {raw!r}")


def _months_from_span(span: str) -> tuple[str, ...]:
    if "/" in span:
        start, end = span.split("/", 1)
        return (start[:7], end[:7])
    if len(span) >= 7 and span[4] == "-":
        return (span[:7],)
    return ()


def _norm_unit(value: object) -> str:
    return str(value or "").strip().casefold().replace(" ", "_")


def _direction(previous: Decimal, current: Decimal) -> str:
    if current > previous:
        return "up"
    if current < previous:
        return "down"
    return "unchanged"


def _load_evds_prices() -> dict[str, Decimal]:
    path = _REPO_ROOT / EVDS_CSV_RELATIVE
    if not path.is_file():
        raise ValueError("pinlenmiş EVDS BIST altın dosyası yok")
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    prices: dict[str, Decimal] = {}
    for row in rows:
        period = str(row.get("month", ""))[:7]
        raw = str(row.get("bist_gold_close_try_per_gram", "")).strip()
        if len(period) == 7 and raw:
            prices[period] = Decimal(raw)
    return prices


def _extracted_by_period(evidence: dict[str, object]) -> dict[str, dict[str, Decimal]]:
    raw = evidence.get("extracted_values")
    if not isinstance(raw, (list, tuple)):
        return {}
    grouped: dict[str, dict[str, Decimal]] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        period = str(item.get("period") or "")[:7]
        field_id = str(item.get("field_id") or "")
        value = item.get("value")
        if len(period) != 7 or not field_id or value is None:
            continue
        try:
            grouped.setdefault(period, {})[field_id] = Decimal(str(value))
        except (InvalidOperation, ValueError):
            continue
    return grouped
