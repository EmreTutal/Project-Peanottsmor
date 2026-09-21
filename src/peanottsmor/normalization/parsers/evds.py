"""EVDS3 series parser: raw JSON items -> `Observation` rows.

EVDS returns one item per observation date and names each value column after
the series code with dots replaced by underscores (`TP.KTF12` -> `TP_KTF12`).
One response may carry many series; they share the item dates.

The native frequency is preserved. A weekly rate stays weekly here; turning it
into a monthly figure is a curated-layer transform with its own recorded policy,
not something a parser may do quietly.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Sequence

from ...contracts import Frequency, Observation, QualityStatus, Source
from .common import (
    ParseError,
    month_bounds,
    parse_number,
    parse_source_date,
    quarter_bounds,
    week_bounds,
)

#: Source date granularity -> the frequencies it can legitimately describe.
GRAIN_FREQUENCIES: dict[str, tuple[Frequency, ...]] = {
    "day": (Frequency.DAILY, Frequency.WEEKLY),
    "month": (Frequency.MONTHLY, Frequency.QUARTERLY),
    "quarter": (Frequency.QUARTERLY,),
    "year": (Frequency.YEARLY,),
}


@dataclass(frozen=True)
class SeriesSpec:
    """One series to read out of a (possibly multi-series) response."""

    series_id: str
    series_code: str
    unit: str


def value_column(series_code: str) -> str:
    """Return the item key EVDS uses for a series code."""
    return series_code.replace(".", "_")


def parse_series_response(
    *,
    content: bytes,
    ingest_id: str,
    snapshot_id: str,
    series_id: str,
    series_code: str,
    frequency: Frequency,
    unit: str,
    week_anchor: str = "end",
) -> list[Observation]:
    """Turn one raw EVDS response into normalized observations.

    `frequency` is the reviewed native frequency from the catalog, not a guess
    made from the data. The parser checks that the source's date granularity can
    actually carry that frequency and refuses the file when it cannot.
    """
    return _parse_column(
        _items(content),
        ingest_id=ingest_id,
        snapshot_id=snapshot_id,
        spec=SeriesSpec(series_id=series_id, series_code=series_code, unit=unit),
        frequency=frequency,
        week_anchor=week_anchor,
    )


def parse_multi_series_response(
    *,
    content: bytes,
    ingest_id: str,
    snapshot_id: str,
    series: Sequence[SeriesSpec],
    frequency: Frequency,
    week_anchor: str = "end",
) -> list[Observation]:
    """All series of one response, parsed once, in request order.

    Every series is held to the single-series rules; one malformed column
    refuses the whole response rather than publishing the others around it.
    """
    if not series:
        raise ParseError("En az bir seri gerekir")
    items = _items(content)
    observations: list[Observation] = []
    for spec in series:
        observations.extend(
            _parse_column(
                items,
                ingest_id=ingest_id,
                snapshot_id=snapshot_id,
                spec=spec,
                frequency=frequency,
                week_anchor=week_anchor,
            )
        )
    return observations


def _period(observed, grain: str, frequency: Frequency, week_anchor: str) -> tuple[str, str]:
    if frequency not in GRAIN_FREQUENCIES.get(grain, ()):
        raise ParseError(
            f"{observed.isoformat()} tarihi {grain!r} çözünürlüğünde; "
            f"{frequency.value!r} frekansı bu kaynaktan doğrulanamaz"
        )
    if frequency is Frequency.WEEKLY:
        return week_bounds(observed, anchor=week_anchor)
    if frequency is Frequency.DAILY:
        return observed.isoformat(), observed.isoformat()
    if frequency is Frequency.MONTHLY:
        return month_bounds(observed.year, observed.month)
    if frequency is Frequency.QUARTERLY:
        return quarter_bounds(observed.year, observed.month)
    if frequency is Frequency.YEARLY:
        return f"{observed.year:04d}-01-01", f"{observed.year:04d}-12-31"
    raise ParseError(f"{frequency.value!r} frekansı için dönem kuralı tanımlı değil")


def _parse_column(
    items: list[Any],
    *,
    ingest_id: str,
    snapshot_id: str,
    spec: SeriesSpec,
    frequency: Frequency,
    week_anchor: str,
) -> list[Observation]:
    column = value_column(spec.series_code)
    observations: list[Observation] = []
    seen_periods: set[str] = set()

    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ParseError(f"{index}. gözlem nesne değil: {type(item).__name__}")
        if column not in item:
            raise ParseError(
                f"{index}. gözlemde {column!r} sütunu yok; bulunanlar: {sorted(item)}"
            )
        observed, grain = parse_source_date(item.get("Tarih"))
        period_start, period_end = _period(observed, grain, frequency, week_anchor)

        if period_start in seen_periods:
            raise ParseError(f"Aynı dönem birden çok gözlemde: {period_start}")
        seen_periods.add(period_start)

        value = parse_number(item[column])
        observations.append(
            Observation(
                series_id=spec.series_id,
                source=Source.EVDS,
                period_start=period_start,
                period_end=period_end,
                frequency=frequency,
                value=value,
                reported_value=value,
                unit=spec.unit,
                dimensions={},
                snapshot_id=snapshot_id,
                source_ref=f"{ingest_id}:items[{index}].{column}",
                quality_status=(
                    QualityStatus.OK if value is not None else QualityStatus.MISSING
                ),
            )
        )

    if not observations:
        raise ParseError("EVDS yanıtından hiçbir gözlem üretilemedi")
    return observations


def _items(content: bytes) -> list[Any]:
    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ParseError("EVDS yanıtı geçerli JSON değil") from exc
    if not isinstance(payload, dict):
        raise ParseError(f"EVDS yanıtı nesne değil: {type(payload).__name__}")
    if payload.get("error"):
        raise ParseError(f"EVDS hatası: {payload['error']}")
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        raise ParseError(
            f"Beklenen 'items' listesi yok; üst anahtarlar: {sorted(payload)}"
        )
    return items
