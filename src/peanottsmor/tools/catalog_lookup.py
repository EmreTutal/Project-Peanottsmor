"""Pure catalog projections `tools/catalog.py`'s boundary wraps.

Kept separate from the boundary module so the ranking/projection logic can be
unit-tested without going through `ToolResult`/`call_tool` at all.
"""

from __future__ import annotations

from ..catalog.resolve import fold
from ..contracts import CatalogStatus, SeriesMeta


def _projection(series: SeriesMeta) -> dict[str, object]:
    return {
        "id": series.series_id,
        "ad": series.name_tr,
        "birim": series.unit,
        "kaynak": series.source,
        "frekans": series.frequency.value,
        "veri_grubu": series.datagroup_code,
        "olcu_tipi": series.measure_type.value,
        "kapsam": f"{series.coverage_start or '?'}..{series.coverage_end or '?'}",
        "durum": series.status.value,
        "hazir": series.status.usable,
    }


def _tokens(text: str) -> frozenset[str]:
    return frozenset(fold(text).split())


def _score(series: SeriesMeta, query_tokens: frozenset[str]) -> int:
    haystacks = (series.name_tr, *series.aliases)
    return max((len(query_tokens & _tokens(text)) for text in haystacks), default=0)


def search_catalog(
    query: str, *, limit: int, catalog: tuple[SeriesMeta, ...]
) -> tuple[dict[str, object], ...]:
    """Ranked, capped free-text search -- never the whole catalog at once."""

    query_tokens = _tokens(query)
    scored = [(series, _score(series, query_tokens)) for series in catalog]
    scored = [item for item in scored if item[1] > 0]
    scored.sort(key=lambda item: (-item[1], item[0].series_id))
    return tuple(_projection(series) for series, _ in scored[:limit])


def describe_catalog(
    series_ids: tuple[str, ...], *, catalog: tuple[SeriesMeta, ...]
) -> tuple[dict[str, object], ...]:
    """Full projection for exactly the named ids, in the order given.

    An id that is not registered is left out rather than guessed at; the
    caller sees fewer results than ids given and can tell why from the count.
    """

    by_id = {series.series_id: series for series in catalog}
    return tuple(_projection(by_id[sid]) for sid in series_ids if sid in by_id)
