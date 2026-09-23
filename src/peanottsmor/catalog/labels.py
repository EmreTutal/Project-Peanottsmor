"""Readable labels for table and chart columns.

A table column is named after its series (`lakehouse.binding.column_name`:
`bddk.total_credit.weekly` -> `bddk_total_credit_weekly`) and an operator's
output after its input plus a fixed suffix (`analytics/operators`:
`_pct_change`, `_delta`, `_share_of_<denominator>`, `_index_<base>`,
`_real_<base>`). Those names are what `sql`, the verifiers and the model
address, so they never change; this module only reads them back into the
catalog's own words for a person.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from ..contracts import SeriesMeta

UNIT_LABELS_TR: Mapping[str, str] = {
    "TRY": "TL",
    "TRY_thousand": "bin TL",
    "TRY_million": "milyon TL",
    "TRY_billion": "milyar TL",
    "USD": "ABD doları",
    "USD_thousand": "bin ABD doları",
    "USD_million": "milyon ABD doları",
    "TRY_per_USD": "TL/ABD doları",
    "TRY_per_EUR": "TL/Euro",
    "TRY_per_gram": "TL/gram",
    "percent": "%",
    "index": "endeks",
    "count": "adet",
}

_UNSAFE = re.compile(r"[^a-z0-9]+")
_PERIOD = re.compile(r"^(\d{4})_(\d{2})$")


def _column_name(series_id: str) -> str:
    return _UNSAFE.sub("_", series_id.lower()).strip("_")


def unit_label(unit: str | None) -> str:
    """The catalog unit as a person writes it; an unknown unit as it is."""

    return UNIT_LABELS_TR.get(unit or "", unit or "")


def label_index(catalog: Iterable[SeriesMeta]) -> dict[str, SeriesMeta]:
    """Column name -> series, built once for many `column_label` calls."""

    return {_column_name(series.series_id): series for series in catalog}


#: (catalog revision, series count) -> index. The UI script is re-executed on
#: every Streamlit rerun, so a cache inside it starts empty each time and the
#: 63k-series index (~0.2 s) was rebuilt on every click. The revision carries
#: the registry files' hashes (and a session layer's), so a changed catalog
#: never meets an old index.
_INDEX_BY_REVISION: dict[tuple[str, int], dict[str, SeriesMeta]] = {}


def catalog_label_index(catalog: tuple[SeriesMeta, ...]) -> dict[str, SeriesMeta]:
    """`label_index(catalog)`, built once per catalog revision."""

    key = (catalog[0].catalog_revision if catalog else "", len(catalog))
    index = _INDEX_BY_REVISION.get(key)
    if index is None:
        if len(_INDEX_BY_REVISION) >= 4:
            _INDEX_BY_REVISION.clear()
        index = _INDEX_BY_REVISION[key] = label_index(catalog)
    return index


def _split(column: str, index: Mapping[str, SeriesMeta]) -> tuple[SeriesMeta, str] | None:
    """The longest series column `column` starts with, and what follows it."""

    for position in range(len(column), 0, -1):
        if position < len(column) and column[position] != "_":
            continue
        series = index.get(column[:position])
        if series is not None:
            return series, column[position:].lstrip("_")
    return None


def _label(column: str, index: Mapping[str, SeriesMeta]) -> tuple[str, str | None]:
    """(label without unit, unit label or None)."""

    split = _split(column, index)
    if split is None:
        return column.replace("_", " "), None
    series, rest = split
    base, unit = series.name_tr, unit_label(series.unit) or None
    if not rest:
        return base, unit
    if rest == "pct_change":
        return f"{base} – yüzde değişim", "%"
    if rest == "delta":
        return f"{base} – değişim", unit
    if rest.startswith("share_of_"):
        denominator, _ = _label(rest.removeprefix("share_of_"), index)
        return f"{base} / {denominator}", None
    for prefix in ("index_", "real_"):
        match = _PERIOD.match(rest.removeprefix(prefix)) if rest.startswith(prefix) else None
        if match:
            period = f"{match.group(1)}-{match.group(2)}"
            if prefix == "index_":
                return f"{base} – endeks ({period}=100)", None
            return f"{base} – reel ({period} fiyatlarıyla)", unit
    return f"{base} – {rest.replace('_', ' ')}", unit


def column_label(column: str, catalog: Iterable[SeriesMeta] | Mapping[str, SeriesMeta]) -> str:
    """`column` in the catalog's words, with its unit when one applies.

    `catalog` is the series list or an index from `label_index`; pass the
    index when labelling many columns.
    """

    if column == "period":
        return "Dönem"
    index = catalog if isinstance(catalog, Mapping) else label_index(catalog)
    label, unit = _label(column, index)
    return f"{label} ({unit})" if unit else label
