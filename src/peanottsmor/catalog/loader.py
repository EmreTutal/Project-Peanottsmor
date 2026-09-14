"""Read the reviewed series registry into typed metadata.

Two files, and the split is deliberate. `data/handoff/day1/series_registry.csv`
belongs to whoever reviews the data; nothing here writes to it. The phrases a
question might use for a series are ours, so they live in
`data/catalog/series_aliases.csv` and can change without touching a reviewed
artefact.

The loader is strict on purpose. An unrecognised `status` raises rather than
falling back to something usable: a status nobody has taught this code about is
exactly the case where guessing "probably fine" publishes a number a reviewer
had flagged. Same for an alias pointing at a series that does not exist, which
otherwise fails silently as a phrase that never matches.
"""

from __future__ import annotations

import csv
from pathlib import Path

from ..contracts import CatalogStatus, SeriesMeta
from ..contracts.common import Frequency, MeasureType, Source, TrustLevel
from ..validation.dataset import file_sha256

REGISTRY_RELATIVE = Path("data") / "handoff" / "day1" / "series_registry.csv"
ALIASES_RELATIVE = Path("data") / "catalog" / "series_aliases.csv"

_SOURCES = {"TCMB EVDS": Source.EVDS, "BDDK": Source.BDDK}


class CatalogError(RuntimeError):
    """The registry could not be read as a catalog."""


def _rows(path: Path) -> list[dict[str, str]]:
    """Read a CSV, skipping the `#` header block an alias file may carry."""

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        lines = [line for line in handle if not line.lstrip().startswith("#")]
    return list(csv.DictReader(lines))


def _enum(kind, value: str, *, field: str, series_id: str):
    try:
        return kind(value)
    except ValueError as exc:
        raise CatalogError(f"{series_id}: {field} taninmiyor: {value!r}") from exc


def _aliases(path: Path, known: set[str]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    for row in _rows(path):
        series_id = (row.get("series_id") or "").strip()
        alias = (row.get("alias") or "").strip()
        if not series_id or not alias:
            continue
        if series_id not in known:
            raise CatalogError(f"Kayitli olmayan seri icin esanlamli: {series_id}")
        grouped.setdefault(series_id, []).append(alias)
    return grouped


def load_catalog(repo_root: Path) -> tuple[SeriesMeta, ...]:
    """Return every reviewed series, blocked ones included.

    Blocked series are kept rather than filtered out here, because the resolver
    needs them: a question that lands on a series a reviewer rejected should be
    answered with that reason, not with "no such series".

    `catalog_revision` is the registry file's own hash, so a metadata row can
    always be traced back to the exact bytes it was read from.
    """

    registry_path = repo_root / REGISTRY_RELATIVE
    if not registry_path.is_file():
        raise CatalogError(f"Seri kaydi bulunamadi: {REGISTRY_RELATIVE.as_posix()}")
    revision = f"day1@{file_sha256(registry_path)[:12]}"

    rows = _rows(registry_path)
    known = {(row.get("series_id") or "").strip() for row in rows}
    alias_path = repo_root / ALIASES_RELATIVE
    aliases = _aliases(alias_path, known) if alias_path.is_file() else {}

    catalog: list[SeriesMeta] = []
    for row in rows:
        series_id = (row.get("series_id") or "").strip()
        if not series_id:
            continue
        source_label = (row.get("source") or "").strip()
        if source_label not in _SOURCES:
            raise CatalogError(f"{series_id}: kaynak taninmiyor: {source_label!r}")
        notes = (row.get("notes") or "").strip()
        catalog.append(
            SeriesMeta(
                series_id=series_id,
                source=_SOURCES[source_label],
                source_series_code=(row.get("official_series_code") or "").strip(),
                name_tr=(row.get("series_name") or "").strip(),
                aliases=aliases.get(series_id, []),
                frequency=_enum(
                    Frequency,
                    (row.get("target_frequency") or "").strip(),
                    field="target_frequency",
                    series_id=series_id,
                ),
                measure_type=_enum(
                    MeasureType,
                    (row.get("stock_or_flow") or "").strip(),
                    field="stock_or_flow",
                    series_id=series_id,
                ),
                unit=(row.get("unit") or "").strip(),
                coverage_start=(row.get("start_date") or "").strip()[:7] or None,
                coverage_end=(row.get("end_date") or "").strip()[:7] or None,
                catalog_revision=revision,
                trust=TrustLevel.AUTHORITATIVE,
                status=_enum(
                    CatalogStatus,
                    (row.get("status") or "").strip(),
                    field="status",
                    series_id=series_id,
                ),
                aggregation_rule=(row.get("aggregation_rule") or "").strip() or "as_is",
                notes=[notes] if notes else [],
            )
        )
    if not catalog:
        raise CatalogError("Seri kaydi bos")
    return tuple(catalog)
