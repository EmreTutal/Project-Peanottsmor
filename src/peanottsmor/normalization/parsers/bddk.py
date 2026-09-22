"""BDDK monthly advanced-report parser: raw grid JSON -> `Observation` rows.

The report endpoint returns a jqGrid-style payload whose rows carry a flat
`cell` array. The array positions are NOT self-describing, so the layout is
declared here as `CELL_LAYOUT` and validated on every row. If BDDK changes the
report, this parser fails loudly instead of shifting every number by one column.

Semantics (stock, unit, party) are not inferred from the response. They come
from the reviewed metric config and are carried onto every observation.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime
from html.parser import HTMLParser
from typing import Any, Sequence

from ...contracts import Frequency, Observation, QualityStatus, Source
from .common import ParseError, month_bounds, parse_number, quarter_bounds, week_bounds

#: Meaning of each position in a row's `cell` array, in order. The final entry
#: stands for the value columns that follow. Recorded from the shape in
#: tests/ingestion/test_ingestion.py; re-verify against a real response during D01.
CELL_LAYOUT: tuple[str, ...] = ("party_label", "year", "month", "values")

#: Default currency dimension for the value columns that follow the period.
DEFAULT_VALUE_COLUMNS: tuple[str, ...] = ("TP", "YP", "TOPLAM")


def parse_monthly_report(
    *,
    content: bytes,
    ingest_id: str,
    snapshot_id: str,
    series_id: str,
    unit: str,
    value_columns: Sequence[str] = DEFAULT_VALUE_COLUMNS,
    party: str = "sektor",
    party_label: str | None = None,
) -> list[Observation]:
    """Turn one raw BDDK monthly response into normalized observations.

    One source row becomes one observation per value column, distinguished by
    the `currency` dimension. Period bounds come from the row's own year/month
    cells; they are never guessed from the requested range or the file name.

    A multi-party response repeats every month once per party; `party_label`
    keeps only the rows whose first cell names that party. Without it every row
    is read, and a repeated month refuses the file as before.
    """
    payload, rows = _payload_and_rows(content)
    selected_columns = _selected_columns(payload, value_columns)
    observations: list[Observation] = []
    seen_periods: set[tuple[int, int]] = set()
    wanted = None if party_label is None else _fold(party_label)

    for row_index, row in enumerate(rows):
        cells = _cells(row, row_index)
        if wanted is not None and _fold(cells[0]) != wanted:
            continue
        year, month = _period(cells, row_index)
        if (year, month) in seen_periods:
            raise ParseError(f"Aynı ay birden çok satırda: {year:04d}-{month:02d}")
        seen_periods.add((year, month))
        period_start, period_end = month_bounds(year, month)

        value_offset = len(CELL_LAYOUT) - 1
        available = len(cells) - value_offset
        if available < len(selected_columns):
            raise ParseError(
                f"{row_index}. satırda {len(value_columns)} değer sütunu bekleniyordu, "
                f"{max(available, 0)} bulundu: {cells!r}"
            )

        for column, cell_index in selected_columns:
            value = parse_number(cells[cell_index])
            observations.append(
                Observation(
                    series_id=series_id,
                    source=Source.BDDK,
                    period_start=period_start,
                    period_end=period_end,
                    frequency=Frequency.MONTHLY,
                    value=value,
                    reported_value=value,
                    unit=unit,
                    dimensions={"currency": column, "party": party},
                    snapshot_id=snapshot_id,
                    source_ref=(
                        f"{ingest_id}:Json.data.rows[{row_index}].cell[{cell_index}]"
                    ),
                    quality_status=(
                        QualityStatus.OK if value is not None else QualityStatus.MISSING
                    ),
                )
            )

    if not observations:
        raise ParseError("BDDK yanıtından hiçbir gözlem üretilemedi")
    return observations


def _payload_and_rows(content: bytes) -> tuple[dict[str, Any], list[Any]]:
    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ParseError("BDDK yanıtı geçerli JSON değil") from exc
    if not isinstance(payload, dict):
        raise ParseError(f"BDDK yanıtı nesne değil: {type(payload).__name__}")
    if payload.get("success") is not True:
        raise ParseError(
            f"BDDK raporu başarısız: {payload.get('error', 'bilinmeyen hata')}"
        )
    rows = payload.get("Json", {}).get("data", {}).get("rows")
    if not isinstance(rows, list) or not rows:
        raise ParseError(f"Beklenen satır listesi yok; üst anahtarlar: {sorted(payload)}")
    return payload, rows


def _fold(value: object) -> str:
    text = str(value).replace("Ä°", "I").replace("Ä±", "i")
    return "".join(
        character
        for character in unicodedata.normalize("NFKD", text).casefold()
        if not unicodedata.combining(character)
    ).strip()


def _selected_columns(
    payload: dict[str, Any], requested: Sequence[str]
) -> tuple[tuple[str, int], ...]:
    """Map requested labels to jqGrid positions instead of assuming TP first."""

    names = payload.get("Json", {}).get("colNames")
    if not isinstance(names, list) or not names:
        offset = len(CELL_LAYOUT) - 1
        return tuple((column, offset + index) for index, column in enumerate(requested))

    folded: dict[str, list[int]] = {}
    for index, name in enumerate(names):
        if index < 3 or _fold(name) in {"sira", "sıra"}:
            continue
        folded.setdefault(_fold(name), []).append(index)

    selected: list[tuple[str, int]] = []
    for column in requested:
        matches = folded.get(_fold(column), [])
        if not matches:
            raise ParseError(
                f"BDDK yanÄ±tÄ±nda {column!r} sÃ¼tunu yok; bulunanlar: {names!r}"
            )
        if len(matches) > 1:
            raise ParseError(f"BDDK yanÄ±tÄ±nda {column!r} sÃ¼tunu birden fazla")
        selected.append((column, matches[0]))
    return tuple(selected)


def _cells(row: Any, row_index: int) -> list[Any]:
    if not isinstance(row, dict):
        raise ParseError(f"{row_index}. satır nesne değil: {type(row).__name__}")
    cells = row.get("cell")
    if not isinstance(cells, list):
        raise ParseError(
            f"{row_index}. satırda 'cell' dizisi yok; bulunan anahtarlar: {sorted(row)}"
        )
    if len(cells) < len(CELL_LAYOUT):
        raise ParseError(f"{row_index}. satır {CELL_LAYOUT} düzenine uymuyor: {cells!r}")
    return cells


def _period(cells: list[Any], row_index: int) -> tuple[int, int]:
    year_cell, month_cell = cells[1], cells[2]
    try:
        year, month = int(year_cell), int(month_cell)
    except (TypeError, ValueError) as exc:
        raise ParseError(
            f"{row_index}. satırda yıl/ay okunamadı: {year_cell!r}, {month_cell!r}"
        ) from exc
    month_bounds(year, month)  # Range check; raises ParseError on nonsense values.
    return year, month


def parse_weekly_report(
    *,
    content: bytes,
    ingest_id: str,
    snapshot_id: str,
    series_id: str,
    unit: str,
    item_column: str,
    party: str = "sektor",
    currency: str = "TOPLAM",
    week_anchor: str = "end",
) -> list[Observation]:
    """Turn BDDK's named weekly HTML table into native weekly observations."""

    rows = _weekly_rows(content)
    if len(rows) < 2:
        raise ParseError("BDDK haftalık tablosunda başlık ve veri satırı yok")
    value_index = _weekly_value_index(rows[0])
    observations: list[Observation] = []
    seen_periods: set[str] = set()
    for row_index, row in enumerate(rows[1:], start=1):
        date_index, observed = _weekly_date(row, row_index)
        if value_index >= len(row):
            raise ParseError(f"{row_index}. haftalık satırda toplam sütunu yok")
        period_start, period_end = week_bounds(observed.date(), anchor=week_anchor)
        if period_start in seen_periods:
            raise ParseError(f"Aynı hafta birden çok satırda: {period_start}")
        seen_periods.add(period_start)
        value = _parse_turkish_number(row[value_index])
        observations.append(
            Observation(
                series_id=series_id,
                source=Source.BDDK,
                period_start=period_start,
                period_end=period_end,
                frequency=Frequency.WEEKLY,
                value=value,
                unit=unit,
                dimensions={
                    "item_column": item_column,
                    "party": party,
                    "currency": currency,
                    "date_column": str(date_index),
                },
                snapshot_id=snapshot_id,
                source_ref=f"{ingest_id}:TabloExcelGelismis2.row[{row_index}].cell[{value_index}]",
                quality_status=QualityStatus.OK if value is not None else QualityStatus.MISSING,
            )
        )
    if not observations:
        raise ParseError("BDDK haftalık yanıtından hiçbir gözlem üretilemedi")
    return observations


def parse_finturk_report(
    *,
    content: bytes,
    ingest_id: str,
    snapshot_id: str,
    series_id: str,
    unit: str,
    table_id: str,
    value_column: str,
    party: str = "10001",
    aggregate_entities: Sequence[str] = ("HEPSİ", "TOPLAM", "TÜRKİYE"),
) -> list[Observation]:
    """Normalize one FinTürk panel while retaining its province/total entity key."""

    payload = _finturk_payload(content)
    columns = _finturk_columns(payload)
    rows = payload["Json"]["data"]["rows"]
    year_index = _column_index(columns, ("yil", "year"), "yıl")
    month_index = _column_index(columns, ("ay", "month"), "ay")
    entity_index = _column_index(columns, ("sehir", "il", "province", "city"), "il/şehir")
    value_index = _column_index(columns, (_column_name(value_column),), "değer")
    group_index = _optional_column_index(columns, ("grup", "group"))
    party_index = _optional_column_index(columns, ("eftodu", "taraf", "party"))
    aggregate_keys = {_column_name(item) for item in aggregate_entities}
    observations: list[Observation] = []
    seen: set[tuple[str, str, str]] = set()

    for row_index, row in enumerate(rows):
        cells = _cells(row, row_index)
        if len(cells) != len(columns):
            raise ParseError(
                f"FinTürk {row_index}. satırında {len(columns)} hücre bekleniyordu, {len(cells)} bulundu"
            )
        try:
            year, month = int(cells[year_index]), int(cells[month_index])
        except (TypeError, ValueError) as exc:
            raise ParseError(f"FinTürk {row_index}. satırda yıl/ay okunamadı") from exc
        period_start, period_end = quarter_bounds(year, month)
        entity = _required_text(cells[entity_index], "il/şehir", row_index)
        entity_key = _column_name(entity)
        group = _text_or_default(cells[group_index] if group_index is not None else None, "unspecified")
        if (period_start, entity_key, group) in seen:
            raise ParseError(
                f"FinTürk aynı dönem/entity/grup iki kez geldi: {period_start} / {entity} / {group}"
            )
        seen.add((period_start, entity_key, group))
        dimensions = {
            "entity": entity,
            "entity_key": entity_key,
            "entity_kind": "aggregate" if entity_key in aggregate_keys else "province",
            "table_id": table_id,
            "party": _text_or_default(cells[party_index] if party_index is not None else None, party),
        }
        if group_index is not None:
            dimensions["group"] = group
        value = _parse_turkish_number(cells[value_index])
        observations.append(
            Observation(
                series_id=series_id,
                source=Source.BDDK,
                period_start=period_start,
                period_end=period_end,
                frequency=Frequency.QUARTERLY,
                value=value,
                unit=unit,
                dimensions=dimensions,
                snapshot_id=snapshot_id,
                source_ref=f"{ingest_id}:Json.data.rows[{row_index}].cell[{value_index}]",
                quality_status=QualityStatus.OK if value is not None else QualityStatus.MISSING,
            )
        )
    if not observations:
        raise ParseError("FinTürk yanıtından hiçbir gözlem üretilemedi")
    return observations


class _WeeklyTableParser(HTMLParser):
    """Extract just the reviewed BDDK table; no links or scripts are followed."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._in_table = False
        self._in_row = False
        self._in_cell = False
        self._cell_parts: list[str] = []
        self._row: list[str] = []
        self.rows: list[list[str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "table" and attributes.get("id") == "TabloExcelGelismis2":
            self._in_table = True
        elif self._in_table and tag == "tr":
            self._in_row = True
            self._row = []
        elif self._in_row and tag in {"td", "th"}:
            self._in_cell = True
            self._cell_parts = []

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._in_cell and tag in {"td", "th"}:
            self._row.append(" ".join("".join(self._cell_parts).split()))
            self._in_cell = False
        elif self._in_table and tag == "tr":
            self.rows.append(self._row)
            self._in_row = False
        elif self._in_table and tag == "table":
            self._in_table = False


def _weekly_rows(content: bytes) -> list[list[str]]:
    parser = _WeeklyTableParser()
    parser.feed(content.decode("utf-8", errors="replace"))
    parser.close()
    return [row for row in parser.rows if row]


def _weekly_value_index(header: list[str]) -> int:
    for index, cell in enumerate(header):
        if _column_name(cell) in {"toplam", "total"}:
            return index
    if len(header) < 2:
        raise ParseError("BDDK haftalık tablo başlığı değer sütunu taşımıyor")
    return len(header) - 1


def _weekly_date(row: list[str], row_index: int) -> tuple[int, datetime]:
    for index, cell in enumerate(row):
        try:
            return index, datetime.strptime(cell.strip(), "%d.%m.%Y")
        except ValueError:
            continue
    raise ParseError(f"{row_index}. haftalık satırda GG.AA.YYYY tarihi yok: {row!r}")


def _finturk_payload(content: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ParseError("FinTürk yanıtı geçerli JSON değil") from exc
    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise ParseError("FinTürk raporu başarılı bir yanıt değil")
    json_block = payload.get("Json")
    rows = json_block.get("data", {}).get("rows") if isinstance(json_block, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ParseError("FinTürk yanıtında veri satırı yok")
    return payload


def _finturk_columns(payload: dict[str, Any]) -> list[str]:
    raw_columns = payload["Json"].get("colNames")
    if not isinstance(raw_columns, list) or not raw_columns:
        raise ParseError("FinTürk yanıtında colNames listesi yok")
    columns: list[str] = []
    for value in raw_columns:
        if isinstance(value, str):
            columns.append(value)
        elif isinstance(value, dict) and isinstance(value.get("name"), str):
            columns.append(value["name"])
        else:
            raise ParseError(f"FinTürk sütun adı okunamadı: {value!r}")
    return columns


def _column_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", normalized.lower()).strip("_")


def _column_index(columns: list[str], candidates: Sequence[str], label: str) -> int:
    index = _optional_column_index(columns, candidates)
    if index is None:
        raise ParseError(f"FinTürk yanıtında {label} sütunu yok: {columns!r}")
    return index


def _optional_column_index(columns: list[str], candidates: Sequence[str]) -> int | None:
    normalized = [_column_name(column) for column in columns]
    for candidate in candidates:
        try:
            return normalized.index(_column_name(candidate))
        except ValueError:
            continue
    return None


def _parse_turkish_number(raw: object) -> float | None:
    if isinstance(raw, str):
        text = raw.strip().replace("\u00a0", "").replace(" ", "")
        if text not in {"", "-", "null", "NULL", "ND", "nd"} and "," in text:
            return parse_number(text.replace(".", "").replace(",", "."))
    return parse_number(raw)


def _required_text(raw: object, label: str, row_index: int) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise ParseError(f"FinTürk {row_index}. satırda {label} anahtarı boş")
    return raw.strip()


def _text_or_default(raw: object, default: str) -> str:
    return raw.strip() if isinstance(raw, str) and raw.strip() else default
