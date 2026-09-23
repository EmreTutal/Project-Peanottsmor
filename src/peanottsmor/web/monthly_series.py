"""Extract one explicitly labelled series (daily, weekly or monthly) from a fetched document.

This module is deliberately narrower than a generic table-understanding agent.
The caller supplies the period and value labels plus the unit and measure type;
the extractor only binds those labels to deterministic parser output.  It never
guesses a column, fills a missing value, or chooses between two matching tables.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..catalog.resolve import fold
from ..contracts import MeasureType
from .errors import WebError
from .fetch import FetchedResource, SafeFetcher, redact_url_for_storage
from .isolation import parse_isolated
from .parsers import OcrEngine, ParsedDocument

ContentHint = Literal["auto", "html", "text", "excel", "pdf", "image"]
#: The native frequency a caller declares for the source column. Daily and
#: weekly periods are exact dates; a week is identified by its last day.
SeriesFrequency = Literal["daily", "weekly", "monthly"]

_PERIOD = re.compile(r"(?<!\d)(20\d{2})[-/.](0?[1-9]|1[0-2])(?:[-/.]\d{1,2})?(?!\d)")
_YEAR = re.compile(r"(?<!\d)(20\d{2})(?!\d)")
#: Unambiguous full dates only: ISO `2024-01-05` and Turkish `05.01.2024`.
#: A slashed date (`05/01/2024`) is day-first in Turkey and month-first
#: elsewhere, so it is never guessed.
_ISO_DATE = re.compile(r"(?<!\d)(20\d{2})-(\d{1,2})-(\d{1,2})(?!\d)")
_DOTTED_DATE = re.compile(r"(?<!\d)(\d{1,2})\.(\d{1,2})\.(20\d{2})(?!\d)")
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
_NO_THOUSANDS_GUESS = frozenset(
    {MeasureType.RATE, MeasureType.RATIO, MeasureType.INDEX}
)


class MonthlySeriesExtractionRequest(BaseModel):
    """The explicit facts required to bind one source table to one series."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    url: str = Field(min_length=8)
    series_name: str = Field(min_length=3, max_length=160)
    period_label: str = Field(min_length=1, max_length=80)
    value_label: str = Field(min_length=1, max_length=120)
    unit: str = Field(min_length=1, max_length=80)
    measure_type: MeasureType
    expected_content_hint: ContentHint = "auto"
    #: Native frequency of the source column. Monthly periods are read as
    #: `YYYY-MM` (or `Yıl|Ay`); daily and weekly ones must be full dates.
    frequency: SeriesFrequency = "monthly"

    @model_validator(mode="after")
    def _validate_explicit_identity(self) -> "MonthlySeriesExtractionRequest":
        if urlsplit(self.url).scheme.lower() != "https":
            raise ValueError("Seri kaynağı doğrudan HTTPS URL olmalı")
        period_labels = {
            fold(part) for part in self.period_label.split("|") if fold(part)
        }
        if len(period_labels) not in {1, 2}:
            raise ValueError(
                "Dönem etiketi tek sütun veya 'Yıl|Ay' biçiminde iki sütun olmalı"
            )
        if self.frequency != "monthly" and len(period_labels) != 1:
            raise ValueError("Günlük/haftalık seride dönem tek bir tarih sütunu olmalı")
        if fold(self.value_label) in period_labels:
            raise ValueError("Dönem ve değer etiketleri farklı olmalı")
        if self.measure_type is MeasureType.FLAG:
            raise ValueError("Boolean flag harici aylık seri olarak alınamaz")
        return self


class ExtractedObservation(BaseModel):
    """One source-located monthly observation; missing stays missing."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    #: `YYYY-MM` for a monthly series, `YYYY-MM-DD` for a daily or weekly one.
    period: str = Field(pattern=r"^20\d{2}-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?$")
    value: float | None
    locator: str = Field(min_length=1)


class ExtractedMonthlySeries(BaseModel):
    """A bounded extraction ready for a later medallion promotion step."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_name: str
    unit: str
    measure_type: MeasureType
    source_url: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    media_type: str
    extraction_method: str
    observations: tuple[ExtractedObservation, ...] = Field(min_length=2)
    frequency: SeriesFrequency = "monthly"


@dataclass(frozen=True)
class MonthlySeriesFetch:
    """Raw, parsed and typed views of one fetch for the promotion phase."""

    fetched: FetchedResource
    parsed: ParsedDocument
    series: ExtractedMonthlySeries


def _month(raw: object) -> str | None:
    text = str(raw or "").strip()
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


def _date(raw: object) -> str | None:
    """A full calendar date, only from an unambiguous spelling."""

    import datetime as _dt

    text = str(raw or "").strip()
    match = _ISO_DATE.search(text)
    if match:
        year, month, day = (int(part) for part in match.groups())
    else:
        match = _DOTTED_DATE.search(text)
        if match is None:
            return None
        day, month, year = (int(part) for part in match.groups())
    try:
        return _dt.date(year, month, day).isoformat()
    except ValueError:
        return None


def _month_from_parts(year_raw: object, month_raw: object) -> str | None:
    try:
        year_decimal = Decimal(str(year_raw).strip())
        if year_decimal != year_decimal.to_integral_value():
            return None
        year = int(year_decimal)
    except (InvalidOperation, ValueError):
        return None
    month_text = str(month_raw or "").strip()
    try:
        month_decimal = Decimal(month_text)
        month = (
            int(month_decimal)
            if month_decimal == month_decimal.to_integral_value()
            else 0
        )
    except InvalidOperation:
        month = _TURKISH_MONTHS.get(fold(month_text), 0)
    if 2000 <= year <= 2099 and 1 <= month <= 12:
        return f"{year:04d}-{month:02d}"
    return None


def _period_labels(raw: str) -> tuple[str, ...]:
    labels = tuple(fold(part) for part in raw.split("|") if fold(part))
    if len(labels) not in {1, 2}:
        raise WebError(
            "arguments_invalid",
            "Dönem etiketi tek sütun veya 'Yıl|Ay' biçiminde iki sütun olmalı",
        )
    return labels


def _number(raw: object, measure_type: MeasureType) -> float | None:
    if raw is None or not str(raw).strip():
        return None
    if isinstance(raw, bool):
        raise WebError("malformed_document", "Boolean değer sayısal seri olamaz")
    if isinstance(raw, (int, float)):
        return float(raw)

    original = str(raw).strip()
    text = original.replace("\u00a0", "").replace(" ", "")
    if "," in text and "." in text:
        decimal = "," if text.rfind(",") > text.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        text = text.replace(thousands, "").replace(decimal, ".")
    elif "," in text:
        tail = text.rsplit(",", 1)[1]
        if len(tail) == 3 and text.count(",") == 1:
            if measure_type in _NO_THOUSANDS_GUESS:
                raise WebError(
                    "malformed_document",
                    f"{original!r} ondalık mı binlik mi belirsiz; tahmin edilmedi",
                )
            text = text.replace(",", "")
        else:
            text = text.replace(",", ".")
    elif text.count(".") == 1 and len(text.rsplit(".", 1)[1]) == 3:
        if measure_type in _NO_THOUSANDS_GUESS:
            raise WebError(
                "malformed_document",
                f"{original!r} ondalık mı binlik mi belirsiz; tahmin edilmedi",
            )
        text = text.replace(".", "")
    elif text.count(".") > 1:
        text = text.replace(".", "")
    try:
        return float(Decimal(text))
    except (InvalidOperation, ValueError) as exc:
        raise WebError(
            "malformed_document", f"Değer sayısal olarak okunamadı: {original!r}"
        ) from exc


def _single_period(frequency: SeriesFrequency):
    return _month if frequency == "monthly" else _date


def _table_observations(
    parsed: ParsedDocument,
    *,
    period_label: str,
    value_label: str,
    measure_type: MeasureType,
    frequency: SeriesFrequency = "monthly",
) -> list[ExtractedObservation]:
    wanted_period = _period_labels(period_label)
    wanted_value = fold(value_label)
    candidates: list[list[ExtractedObservation]] = []

    for table in parsed.tables:
        for header_index, row in enumerate(table.rows):
            headers = [fold(str(cell.value or "")) for cell in row]
            if any(label not in headers for label in wanted_period) or wanted_value not in headers:
                continue
            if any(headers.count(label) != 1 for label in (*wanted_period, wanted_value)):
                raise WebError(
                    "extraction_schema_mismatch",
                    "Dönem veya değer etiketi başlık satırında birden fazla kez bulunuyor",
                )
            period_indices = tuple(headers.index(label) for label in wanted_period)
            value_index = headers.index(wanted_value)
            extracted: list[ExtractedObservation] = []
            for data_row in table.rows[header_index + 1 :]:
                if max(*period_indices, value_index) >= len(data_row):
                    continue
                period = (
                    _single_period(frequency)(data_row[period_indices[0]].value)
                    if len(period_indices) == 1
                    else _month_from_parts(
                        data_row[period_indices[0]].value,
                        data_row[period_indices[1]].value,
                    )
                )
                if period is None:
                    continue
                value_cell = data_row[value_index]
                extracted.append(
                    ExtractedObservation(
                        period=period,
                        value=_number(value_cell.value, measure_type),
                        locator=value_cell.locator,
                    )
                )
            if extracted:
                candidates.append(extracted)

    if len(candidates) > 1:
        raise WebError(
            "ambiguous_series_table",
            "Etiketler belgede birden fazla tablo veya blokla eşleşti",
        )
    return candidates[0] if candidates else []


def _text_observations(
    parsed: ParsedDocument,
    *,
    period_label: str,
    value_label: str,
    measure_type: MeasureType,
    frequency: SeriesFrequency = "monthly",
) -> list[ExtractedObservation]:
    """Read a labelled delimited block when the parser produced no table."""

    lines = parsed.text.splitlines()
    wanted_period = _period_labels(period_label)
    wanted_value = fold(value_label)
    headers = [
        index
        for index, line in enumerate(lines)
        if all(label in fold(line) for label in wanted_period)
        and wanted_value in fold(line)
    ]
    if len(headers) > 1:
        raise WebError(
            "ambiguous_series_table", "Etiketler birden fazla metin bloğuyla eşleşti"
        )
    if not headers:
        return []

    header_index = headers[0]
    header = lines[header_index]
    delimiter = next((item for item in (";", "\t", ",") if item in header), None)
    if delimiter is None:
        return []
    header_cells = [fold(cell) for cell in header.split(delimiter)]
    if any(header_cells.count(label) != 1 for label in (*wanted_period, wanted_value)):
        raise WebError(
            "extraction_schema_mismatch",
            "Metin bloğundaki dönem/değer başlıkları tekil değil",
        )
    period_indices = tuple(header_cells.index(label) for label in wanted_period)
    value_index = header_cells.index(wanted_value)
    extracted: list[ExtractedObservation] = []
    for line_number, line in enumerate(lines[header_index + 1 :], start=header_index + 2):
        if not line.strip():
            break
        cells = line.split(delimiter)
        if max(*period_indices, value_index) >= len(cells):
            break
        period = (
            _single_period(frequency)(cells[period_indices[0]])
            if len(period_indices) == 1
            else _month_from_parts(cells[period_indices[0]], cells[period_indices[1]])
        )
        if period is None:
            break
        extracted.append(
            ExtractedObservation(
                period=period,
                value=_number(cells[value_index], measure_type),
                locator=f"line:{line_number}",
            )
        )
    return extracted


def extract_monthly_series(
    parsed: ParsedDocument,
    request: MonthlySeriesExtractionRequest,
    *,
    source_url: str,
    source_sha256: str,
    media_type: str,
    extraction_method: str,
) -> ExtractedMonthlySeries:
    """Bind explicit labels to exactly one monthly series or refuse."""

    observations = _table_observations(
        parsed,
        period_label=request.period_label,
        value_label=request.value_label,
        measure_type=request.measure_type,
        frequency=request.frequency,
    )
    if not observations:
        observations = _text_observations(
            parsed,
            period_label=request.period_label,
            value_label=request.value_label,
            measure_type=request.measure_type,
            frequency=request.frequency,
        )
    if len(observations) < 2:
        code = "insufficient_observations" if observations else "extraction_schema_mismatch"
        raise WebError(
            code,
            "Açık dönem/değer etiketleriyle en az iki gözlem çıkarılamadı",
        )

    periods = [item.period for item in observations]
    if len(periods) != len(set(periods)):
        raise WebError("duplicate_period", "Aynı dönem için birden fazla değer bulundu")
    ordered = tuple(sorted(observations, key=lambda item: item.period))
    return ExtractedMonthlySeries(
        series_name=request.series_name,
        unit=request.unit,
        measure_type=request.measure_type,
        source_url=redact_url_for_storage(source_url),
        source_sha256=source_sha256,
        media_type=media_type,
        extraction_method=extraction_method,
        observations=ordered,
        frequency=request.frequency,
    )


def _method(parsed: ParsedDocument) -> str:
    return {
        "html": "static_html",
        "text": "plain_text",
        "csv": "csv_cells",
        "excel": "spreadsheet_cells",
        "pdf": "pdf_text_table",
        "image": "image_inspection",
    }.get(parsed.kind, "deterministic_parser")


def fetch_monthly_series(
    request: MonthlySeriesExtractionRequest,
    *,
    fetcher: SafeFetcher,
    ocr_engine: OcrEngine | None = None,
) -> MonthlySeriesFetch:
    """Fetch and extract one series without publishing or registering it."""

    fetched = fetcher.fetch(
        request.url, expected_content_hint=request.expected_content_hint
    )
    parsed = parse_isolated(
        fetched.content,
        media_type=fetched.media_type,
        source_url=fetched.final_url,
    )
    if parsed.kind == "image" and not parsed.text:
        if ocr_engine is None:
            raise WebError("ocr_required", "Görsel seri çıkarımı için OCR gerekiyor")
        parsed = ParsedDocument(
            kind="image",
            text=ocr_engine.extract(fetched.content, media_type=fetched.media_type),
            metadata={**parsed.metadata, "ocr_engine": ocr_engine.name},
        )
    if parsed.kind == "pdf" and parsed.metadata.get("ocr_required_pages"):
        raise WebError(
            "ocr_required",
            "PDF'nin tabloyu etkileyen taranmış sayfaları OCR gerektiriyor",
        )

    series = extract_monthly_series(
        parsed,
        request,
        source_url=fetched.final_url,
        source_sha256=fetched.sha256,
        media_type=fetched.media_type,
        extraction_method=_method(parsed),
    )
    return MonthlySeriesFetch(fetched=fetched, parsed=parsed, series=series)
