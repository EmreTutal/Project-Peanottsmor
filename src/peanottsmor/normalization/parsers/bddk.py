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
import unicodedata
from typing import Any, Sequence

from ...contracts import Frequency, Observation, QualityStatus, Source
from .common import ParseError, month_bounds, parse_number

#: Meaning of each position in a row's `cell` array, in order. The final entry
#: stands for the value columns that follow. Recorded from the shape in
#: tests/test_ingestion.py; re-verify against a real response during D01.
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
