"""BDDK Monthly Bulletin extractor: label-anchored housing-loan stocks.

The bulletin publishes month-end balances. This extractor never emits
originations; ``measure_type`` is always stock when the document is accepted.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from ...contracts import (
    ArtifactRef,
    ExtractedValue,
    MeasureType,
    ScriptRef,
    SourceLocation,
    WebDataset,
)
from ..errors import WebError
from ..parsers import ExtractedCell, ParsedDocument
from .base import Extractor, ExtractorSpec

SCRIPT_REF = ScriptRef(script_id="bddk_monthly", version="1.0.0")
EXTRACTOR_SPEC = ExtractorSpec(
    script_ref=SCRIPT_REF,
    accepted_kinds=frozenset({"excel"}),
    accepted_media_types=frozenset(
        {
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/vnd.ms-excel",
        }
    ),
    schema_id="web.bddk_monthly.v1",
    expected_fields=(),
    min_rows=12,
    max_rows=12,
    verifier_ids=(
        "web_bddk.document_integrity",
        "web_bddk.period_cells",
        "web_bddk.measure_semantics",
    ),
)

PERIOD_RE = re.compile(r"^(20\d{2})-(0[1-9]|1[0-2])$")
CELL_RE = re.compile(r"^([A-Z]+)([1-9][0-9]*)$")
KONUT_LABELS = ("Konut",)
STOCK_LABELS = ("stok", "ay sonu bakiye")
MILLION_TRY_RE = re.compile(r"\bmilyon\s+(?:tl|türk\s+liras[ıi])\b", re.IGNORECASE)
FLOW_TOKENS = (
    "kullandırım",
    "kullandirim",
    "origination",
    "akım",
    "akim",
)


class BddkMonthlyExtractor(Extractor):
    spec = EXTRACTOR_SPEC

    def __init__(self, *, required_year: int = 2024) -> None:
        self.required_year = required_year

    def _extract(
        self,
        parsed: ParsedDocument,
        *,
        document_artifact: ArtifactRef,
        source: SourceLocation,
    ) -> WebDataset:
        corpus = _label_corpus(parsed)
        self.require_labels(corpus, KONUT_LABELS)
        if not _has_stock_label(corpus):
            raise WebError(
                "extraction_schema_mismatch",
                "Belgede stok / ay sonu bakiye etiketi bulunamadı",
            )
        if not MILLION_TRY_RE.search(corpus):
            raise WebError(
                "extraction_schema_mismatch",
                "Belgede milyon TL birim etiketi bulunamadı",
            )

        located = _located_cells(parsed)
        if not located:
            raise WebError(
                "extraction_schema_mismatch",
                "Extractor beklenen alanları bulamadı",
            )

        observations = _extract_konut_stock(located, required_year=self.required_year)
        values = tuple(
            _to_extracted_value(
                item,
                document_artifact=document_artifact,
                source=source,
                unit="TRY_million",
                extractor_ref=self.spec.script_ref,
            )
            for item in observations
        )
        return WebDataset(
            document_artifact=document_artifact,
            schema_id=self.spec.schema_id,
            values=values,
        )


def _label_corpus(parsed: ParsedDocument) -> str:
    parts = [parsed.text]
    for table in parsed.tables:
        parts.append(table.name)
        for row in table.rows:
            for cell in row:
                if cell.value is not None and cell.value != "":
                    parts.append(str(cell.value))
    return "\n".join(parts)


def _has_stock_label(corpus: str) -> bool:
    lowered = corpus.lower()
    if any(label.lower() in lowered for label in STOCK_LABELS):
        return True
    if any(token in lowered for token in FLOW_TOKENS):
        return False
    return "konut" in lowered and "(milyon tl)" in lowered and "toplam" in lowered


def _located_cells(parsed: ParsedDocument) -> tuple["_Cell", ...]:
    cells: list[_Cell] = []
    for table in parsed.tables:
        for row in table.rows:
            for cell in row:
                parsed_cell = _parse_cell(cell, default_sheet=table.name)
                if parsed_cell is not None:
                    cells.append(parsed_cell)
    return tuple(cells)


def _extract_konut_stock(
    cells: tuple["_Cell", ...], *, required_year: int
) -> tuple["_Observation", ...]:
    official = _try_year_month_export(cells, required_year=required_year)
    if official is not None:
        return official
    wide = _try_wide(cells, required_year=required_year)
    if wide is not None:
        return wide
    tall = _try_tall(cells, required_year=required_year)
    if tall is not None:
        return tall
    raise WebError(
        "extraction_schema_mismatch",
        "Konut kredisi stok satırı etiketle bulunamadı",
    )


def _try_year_month_export(
    cells: tuple["_Cell", ...], *, required_year: int
) -> tuple["_Observation", ...] | None:
    """Official GelismisExceleAktar layout: year + month columns, Konut Toplam."""

    by_row: dict[tuple[str, int], list[_Cell]] = {}
    for cell in cells:
        by_row.setdefault((cell.sheet, cell.row), []).append(cell)

    header_key: tuple[str, int] | None = None
    value_col: str | None = None
    for key, row_cells in by_row.items():
        for cell in row_cells:
            text = cell.text.lower()
            if (
                "konut" in text
                and "(milyon tl)" in text
                and "toplam" in text
                and not _is_flow_label(text)
            ):
                header_key = key
                value_col = cell.col
                break
        if header_key is not None:
            break
    if header_key is None or value_col is None:
        return None

    observations: list[_Observation] = []
    for key, row_cells in by_row.items():
        if key == header_key:
            continue
        year_cell = next(
            (cell for cell in row_cells if _as_year(cell.value) == required_year),
            None,
        )
        if year_cell is None:
            continue
        month_cell = next(
            (
                cell
                for cell in row_cells
                if cell.col != year_cell.col
                and cell.col != value_col
                and _as_month(cell.value) is not None
            ),
            None,
        )
        value_cell = next(
            (
                cell
                for cell in row_cells
                if cell.col == value_col and _as_decimal(cell.value) is not None
            ),
            None,
        )
        if month_cell is None or value_cell is None:
            continue
        month = _as_month(month_cell.value)
        number = _as_decimal(value_cell.value)
        if month is None or number is None:
            continue
        period = f"{required_year:04d}-{month:02d}"
        observations.append(
            _Observation(
                period=period,
                number=number,
                cell=value_cell,
                raw_text=str(value_cell.value),
            )
        )
    if not observations:
        return None
    _require_year_coverage(tuple(item.period for item in observations), required_year)
    return tuple(sorted(observations, key=lambda item: item.period))


def _try_wide(
    cells: tuple["_Cell", ...], *, required_year: int
) -> tuple["_Observation", ...] | None:
    by_row: dict[tuple[str, int], list[_Cell]] = {}
    for cell in cells:
        by_row.setdefault((cell.sheet, cell.row), []).append(cell)

    header_key: tuple[str, int] | None = None
    header_periods: dict[str, str] = {}
    for key, row_cells in by_row.items():
        periods = _period_by_column(row_cells, required_year=required_year)
        if len(periods) > len(header_periods):
            header_key = key
            header_periods = periods
    if header_key is None or not header_periods:
        return None

    duplicates = _duplicate_periods(header_periods.values())
    if duplicates:
        raise WebError(
            "extraction_schema_mismatch",
            f"Yinelenen dönem: {duplicates[0]}",
        )

    konut_row: list[_Cell] | None = None
    best_numeric = 0
    for key, row_cells in by_row.items():
        if key == header_key:
            continue
        if not any(_is_konut_label(cell.text) for cell in row_cells):
            continue
        numeric = _period_value_count(row_cells, header_periods)
        if numeric > best_numeric:
            best_numeric = numeric
            konut_row = row_cells
    if konut_row is None or best_numeric == 0:
        return None

    return _observations_for_columns(
        konut_row, header_periods, required_year=required_year
    )


def _try_tall(
    cells: tuple["_Cell", ...], *, required_year: int
) -> tuple["_Observation", ...] | None:
    by_col: dict[tuple[str, str], list[_Cell]] = {}
    for cell in cells:
        by_col.setdefault((cell.sheet, cell.col), []).append(cell)

    period_col: tuple[str, str] | None = None
    period_by_row: dict[int, str] = {}
    for key, col_cells in by_col.items():
        mapping = {
            cell.row: cell.text.strip()
            for cell in col_cells
            if PERIOD_RE.match(cell.text.strip())
            and int(cell.text.strip()[:4]) == required_year
        }
        if len(mapping) > len(period_by_row):
            period_col = key
            period_by_row = mapping
    if period_col is None or not period_by_row:
        return None

    duplicates = _duplicate_periods(period_by_row.values())
    if duplicates:
        raise WebError(
            "extraction_schema_mismatch",
            f"Yinelenen dönem: {duplicates[0]}",
        )

    value_col: tuple[str, str] | None = None
    for key, col_cells in by_col.items():
        if key == period_col:
            continue
        if any(_is_konut_label(cell.text) for cell in col_cells):
            value_col = key
            break
    if value_col is None:
        return None

    value_by_row = {
        cell.row: cell
        for cell in by_col[value_col]
        if _as_decimal(cell.value) is not None
    }
    observations: list[_Observation] = []
    seen: dict[str, _Cell] = {}
    for row_number, period in sorted(period_by_row.items()):
        cell = value_by_row.get(row_number)
        if cell is None:
            continue
        if period in seen:
            raise WebError(
                "extraction_schema_mismatch",
                f"Yinelenen dönem: {period}",
            )
        seen[period] = cell
        number = _as_decimal(cell.value)
        if number is None:
            continue
        observations.append(
            _Observation(period=period, number=number, cell=cell, raw_text=str(cell.value))
        )
    _require_year_coverage(tuple(item.period for item in observations), required_year)
    return tuple(observations)


def _observations_for_columns(
    row_cells: list["_Cell"],
    header_periods: dict[str, str],
    *,
    required_year: int,
) -> tuple["_Observation", ...]:
    by_col = {cell.col: cell for cell in row_cells}
    observations: list[_Observation] = []
    seen: dict[str, str] = {}
    for col, period in header_periods.items():
        if period in seen:
            raise WebError(
                "extraction_schema_mismatch",
                f"Yinelenen dönem: {period}",
            )
        seen[period] = col
        cell = by_col.get(col)
        if cell is None:
            continue
        number = _as_decimal(cell.value)
        if number is None:
            continue
        observations.append(
            _Observation(period=period, number=number, cell=cell, raw_text=str(cell.value))
        )
    _require_year_coverage(tuple(item.period for item in observations), required_year)
    return tuple(observations)


def _period_by_column(row_cells: list["_Cell"], *, required_year: int) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for cell in row_cells:
        text = cell.text.strip()
        if not PERIOD_RE.match(text):
            continue
        if int(text[:4]) != required_year:
            continue
        mapping[cell.col] = text
    return mapping


def _period_value_count(row_cells: list["_Cell"], header_periods: dict[str, str]) -> int:
    by_col = {cell.col: cell for cell in row_cells}
    numeric = 0
    for col in header_periods:
        cell = by_col.get(col)
        if cell is not None and _as_decimal(cell.value) is not None:
            numeric += 1
    return numeric


def _require_year_coverage(periods: tuple[str, ...], required_year: int) -> None:
    expected = tuple(f"{required_year:04d}-{month:02d}" for month in range(1, 13))
    unique = tuple(sorted(set(periods)))
    if len(periods) != len(set(periods)):
        repeated = next(period for period in periods if periods.count(period) > 1)
        raise WebError(
            "extraction_schema_mismatch",
            f"Yinelenen dönem: {repeated}",
        )
    missing = [period for period in expected if period not in unique]
    if missing:
        raise WebError(
            "extraction_schema_mismatch",
            f"{required_year} yılı için eksik ay: {missing[0]}",
        )
    extra = [period for period in unique if period not in expected]
    if extra:
        raise WebError(
            "extraction_schema_mismatch",
            f"Beklenmeyen dönem: {extra[0]}",
        )


def _duplicate_periods(periods: object) -> tuple[str, ...]:
    seen: set[str] = set()
    duplicates: list[str] = []
    for period in periods:  # type: ignore[attr-defined]
        if period in seen and period not in duplicates:
            duplicates.append(period)
        seen.add(period)
    return tuple(duplicates)


def _is_konut_label(text: str) -> bool:
    return "konut" in text.lower()


def _is_flow_label(text: str) -> bool:
    lowered = text.lower()
    return any(token in lowered for token in FLOW_TOKENS)


def _as_year(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and 1990 <= value <= 2100:
        return value
    if isinstance(value, float) and value.is_integer() and 1990 <= int(value) <= 2100:
        return int(value)
    text = str(value).strip() if value is not None else ""
    if text.isdigit() and 1990 <= int(text) <= 2100:
        return int(text)
    return None


def _as_month(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and 1 <= value <= 12:
        return value
    if isinstance(value, float) and value.is_integer() and 1 <= int(value) <= 12:
        return int(value)
    text = str(value).strip() if value is not None else ""
    if text.isdigit() and 1 <= int(text) <= 12:
        return int(text)
    return None


def _as_decimal(value: object) -> Decimal | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    if _is_flow_label(str(value)):
        return None
    try:
        if isinstance(value, Decimal):
            number = value
        elif isinstance(value, (int, float)):
            number = Decimal(str(value))
        else:
            text = str(value).strip().replace(" ", "")
            if PERIOD_RE.match(text) or _is_konut_label(text):
                return None
            number = Decimal(text.replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite():
        return None
    return number


def _parse_cell(cell: ExtractedCell, *, default_sheet: str) -> _Cell | None:
    locator = cell.locator
    sheet = default_sheet
    cell_ref = ""
    if "!" in locator:
        sheet, cell_ref = locator.split("!", 1)
    else:
        cell_ref = locator
    match = CELL_RE.match(cell_ref)
    if match is None:
        return None
    return _Cell(
        sheet=sheet,
        cell=f"{match.group(1)}{match.group(2)}",
        col=match.group(1),
        row=int(match.group(2)),
        value=cell.value,
        text="" if cell.value is None else str(cell.value),
        locator=locator,
    )


def _to_extracted_value(
    item: "_Observation",
    *,
    document_artifact: ArtifactRef,
    source: SourceLocation,
    unit: str,
    extractor_ref: ScriptRef,
) -> ExtractedValue:
    del document_artifact
    return ExtractedValue(
        value_id=f"housing_stock_{item.period}",
        field_id="housing_loans_stock",
        raw_text=item.raw_text,
        normalized_value=item.number,
        period=item.period,
        unit=unit,
        currency="TRY",
        measure_type=MeasureType.STOCK,
        source=SourceLocation(
            url=source.url,
            sha256=source.sha256,
            fetched_at=source.fetched_at,
            sheet=item.cell.sheet,
            cell=item.cell.cell,
            locator=item.cell.locator,
            extraction_method=extractor_ref.script_id,
        ),
        extractor_ref=extractor_ref,
    )


class _Cell:
    __slots__ = ("sheet", "cell", "col", "row", "value", "text", "locator")

    def __init__(
        self,
        *,
        sheet: str,
        cell: str,
        col: str,
        row: int,
        value: object,
        text: str,
        locator: str,
    ) -> None:
        self.sheet = sheet
        self.cell = cell
        self.col = col
        self.row = row
        self.value = value
        self.text = text
        self.locator = locator


class _Observation:
    __slots__ = ("period", "number", "cell", "raw_text")

    def __init__(
        self, *, period: str, number: Decimal, cell: _Cell, raw_text: str
    ) -> None:
        self.period = period
        self.number = number
        self.cell = cell
        self.raw_text = raw_text
