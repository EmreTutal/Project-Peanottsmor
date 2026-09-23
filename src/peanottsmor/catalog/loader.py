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
import hashlib
import json
from functools import lru_cache
from pathlib import Path

from ..contracts import CatalogStatus, SeriesMeta
from ..contracts.common import (
    CumulationType,
    Frequency,
    MeasureType,
    ResetFrequency,
    TrustLevel,
)
from ..validation.dataset import file_sha256
from ..ingestion.evds_inventory import INVENTORY_PATH

REGISTRY_RELATIVE = Path("data") / "handoff" / "day1" / "series_registry.csv"
FULL_V1_REGISTRY_RELATIVE = Path("data") / "catalog" / "series_registry_full_v1.csv"
ALIASES_RELATIVE = Path("data") / "catalog" / "series_aliases.csv"

#: Which registry files make up the catalog, in order, and how far each is
#: trusted. Data, not code: a domain brings its own registries by listing them.
MANIFEST_RELATIVE = Path("data") / "catalog" / "registries.json"
#: Which sources exist and how registries spell them. Also data, not code.
SOURCES_RELATIVE = Path("config") / "catalog" / "sources.json"
_TRUST = {level.value: level for level in TrustLevel}


class CatalogError(RuntimeError):
    """The registry could not be read as a catalog."""


def _json(path: Path, what: str) -> dict:
    if not path.is_file():
        raise CatalogError(f"{what} bulunamadi: {path.as_posix()}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CatalogError(f"{what} okunamadi: {exc}") from exc
    if not isinstance(payload, dict):
        raise CatalogError(f"{what} bir JSON nesnesi degil")
    return payload


def source_labels(repo_root: Path) -> dict[str, str]:
    """Every spelling a registry may use for a source, mapped to its source id.

    The ids come from `config/catalog/sources.json`; a registry row naming a
    source that file does not declare stops the load instead of being guessed.
    """

    payload = _json(repo_root / SOURCES_RELATIVE, "Kaynak kaydi")
    labels: dict[str, str] = {}
    for item in payload.get("sources") or []:
        source_id = str(item.get("source_id") or "").strip()
        if not source_id:
            raise CatalogError("Kaynak kaydinda source_id bos")
        for label in (source_id, *(str(value).strip() for value in item.get("labels") or [])):
            if label in labels and labels[label] != source_id:
                raise CatalogError(f"Kaynak etiketi iki kaynaga isaret ediyor: {label!r}")
            labels[label] = source_id
    return labels


def registry_sources(repo_root: Path) -> list[tuple[Path, str, TrustLevel]]:
    """The registry files the manifest lists, as (path, label, default trust).

    A `required` registry that is missing stops the load; an optional one is
    skipped. Nothing about finance is known here -- which files make a catalog
    is the manifest's to say.
    """

    payload = _json(repo_root / MANIFEST_RELATIVE, "Katalog manifesti")
    found: list[tuple[Path, str, TrustLevel]] = []
    for item in payload.get("registries") or []:
        path = repo_root / str(item.get("path") or "")
        label = str(item.get("label") or "").strip()
        trust_label = str(item.get("default_trust") or "").strip()
        if not label or trust_label not in _TRUST:
            raise CatalogError(f"Manifest kaydi eksik veya gecersiz: {item!r}")
        if not path.is_file():
            if item.get("required"):
                raise CatalogError(f"Seri kaydi bulunamadi: {item.get('path')}")
            continue
        found.append((path, label, _TRUST[trust_label]))
    from .acquired import SERIES_REGISTRY_NAME, active_acquired_paths

    acquired = active_acquired_paths(repo_root)
    if SERIES_REGISTRY_NAME in acquired:
        found.append((acquired[SERIES_REGISTRY_NAME], "acquired", TrustLevel.INFERRED))
    if not found:
        raise CatalogError("Katalog manifesti hicbir seri kaydi listelemiyor")
    return found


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


#: A reviewer writes this literal when the native cadence has not been
#: determined yet (e.g. `evds.policy_rate.reference`, `status=needs_definition_check`).
#: It is data saying "unknown", not a typo, so it maps to `None` instead of
#: stopping the load; any other unparseable value still raises.
_NATIVE_FREQUENCY_UNDETERMINED = "unknown"


def _native_frequency(row: dict[str, str], *, series_id: str) -> Frequency | None:
    raw = (row.get("original_frequency") or "").strip()
    if not raw or raw == _NATIVE_FREQUENCY_UNDETERMINED:
        return None
    return _enum(Frequency, raw, field="original_frequency", series_id=series_id)


def _bool(value: str, *, field: str, series_id: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"true", "1", "yes"}:
        return True
    if normalized in {"false", "0", "no", ""}:
        return False
    raise CatalogError(f"{series_id}: {field} boolean degil: {value!r}")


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


def _series_meta(
    row: dict[str, str],
    *,
    revision: str,
    aliases: dict[str, list[str]],
    default_trust: TrustLevel,
    sources: dict[str, str],
) -> SeriesMeta:
    series_id = (row.get("series_id") or "").strip()
    source_label = (row.get("source") or "").strip()
    if source_label not in sources:
        raise CatalogError(f"{series_id}: kaynak taninmiyor: {source_label!r}")
    trust_label = (row.get("trust") or "").strip()
    if trust_label and trust_label not in _TRUST:
        raise CatalogError(f"{series_id}: guven duzeyi taninmiyor: {trust_label!r}")
    notes = (row.get("notes") or "").strip()
    measure_type = _enum(
        MeasureType,
        (row.get("stock_or_flow") or "").strip(),
        field="stock_or_flow",
        series_id=series_id,
    )
    resolved_source = sources[source_label]
    if (
        resolved_source == "bddk"
        and measure_type is MeasureType.FLOW
        and not (row.get("cumulation") or "").strip()
    ):
        raise CatalogError(
            f"{series_id}: BDDK akim serisinde cumulation acikca belirtilmeli"
        )
    cumulation_label = (row.get("cumulation") or CumulationType.NONE.value).strip()
    reset_label = (row.get("reset_frequency") or ResetFrequency.NONE.value).strip()
    return SeriesMeta(
        series_id=series_id,
        source=resolved_source,
        source_series_code=(row.get("official_series_code") or "").strip(),
        source_url=(row.get("source_url") or "").strip(),
        name_tr=(row.get("series_name") or "").strip(),
        aliases=aliases.get(series_id, []),
        frequency=_enum(
            Frequency,
            (row.get("target_frequency") or "").strip(),
            field="target_frequency",
            series_id=series_id,
        ),
        native_frequency=_native_frequency(row, series_id=series_id),
        measure_type=measure_type,
        cumulation=_enum(
            CumulationType,
            cumulation_label,
            field="cumulation",
            series_id=series_id,
        ),
        reset_frequency=_enum(
            ResetFrequency,
            reset_label,
            field="reset_frequency",
            series_id=series_id,
        ),
        requires_prior_period=_bool(
            row.get("requires_prior_period") or "",
            field="requires_prior_period",
            series_id=series_id,
        ),
        unit=(row.get("unit") or "").strip(),
        coverage_start=(row.get("start_date") or "").strip()[:7] or None,
        coverage_end=(row.get("end_date") or "").strip()[:7] or None,
        catalog_revision=revision,
        trust=_TRUST[trust_label] if trust_label else default_trust,
        status=_enum(
            CatalogStatus,
            (row.get("status") or "").strip(),
            field="status",
            series_id=series_id,
        ),
        aggregation_rule=(row.get("aggregation_rule") or "").strip() or "as_is",
        notes=[notes] if notes else [],
    )


@lru_cache(maxsize=4)
def _load_core_catalog(repo_root: Path) -> tuple[SeriesMeta, ...]:
    """Return every reviewed series, blocked ones included.

    Two registries are read, and neither may overwrite the other. The day1 file
    is the data team's and its rows load as `authoritative`. The `full_v1` file
    is ours, generated from the handoff package's own manifest, and its rows
    carry their own `trust` column so a registration nobody has reviewed line by
    line does not claim the same standing as one that was.

    An id appearing in both stops the load. Silent precedence between two
    registrations of one id is the failure this whole package exists to prevent:
    the answer would depend on file order, and nothing downstream could see it.

    Blocked series are kept rather than filtered out, because the resolver needs
    them: a question landing on a series a reviewer rejected should be answered
    with that reason, not with "no such series".

    `catalog_revision` carries both files' hashes, so a metadata row can always
    be traced back to the exact bytes it was read from.
    """

    sources = registry_sources(repo_root)
    labels = source_labels(repo_root)

    all_rows: list[tuple[dict[str, str], str, TrustLevel]] = []
    revision_parts: list[str] = []
    for path, label, default_trust in sources:
        revision_parts.append(f"{label}@{file_sha256(path)[:12]}")
        for row in _rows(path):
            if (row.get("series_id") or "").strip():
                all_rows.append((row, label, default_trust))
    revision = "+".join(revision_parts)

    seen: dict[str, str] = {}
    for row, label, _trust in all_rows:
        series_id = (row["series_id"] or "").strip()
        if series_id in seen:
            raise CatalogError(
                f"{series_id} iki kayit defterinde birden var: {seen[series_id]} ve {label}"
            )
        seen[series_id] = label

    alias_paths = [repo_root / ALIASES_RELATIVE]
    from .acquired import ALIASES_NAME, active_acquired_paths

    acquired = active_acquired_paths(repo_root)
    if ALIASES_NAME in acquired:
        alias_paths.append(acquired[ALIASES_NAME])
    aliases: dict[str, list[str]] = {}
    for alias_path in alias_paths:
        if not alias_path.is_file():
            continue
        for series_id, values in _aliases(alias_path, set(seen)).items():
            aliases.setdefault(series_id, []).extend(values)

    catalog = [
        _series_meta(
            row, revision=revision, aliases=aliases, default_trust=trust, sources=labels
        )
        for row, _label, trust in all_rows
    ]
    # The EVDS admission audit also contains discoverable but unpublished
    # series. Keep them visible with an unusable status and no dataset binding.
    audit_path = repo_root / "data/manifests/evds_catalog_audit/evds_catalog_admission_v1.json"
    inventory_path = repo_root / INVENTORY_PATH
    if audit_path.is_file() and inventory_path.is_file():
        audit = _json(audit_path, "EVDS kabul denetimi")
        categories = audit.get("categories")
        if not isinstance(categories, dict):
            raise CatalogError("EVDS kabul denetimi kategorileri eksik")
        missing_unit = set(categories.get("unit_missing_with_values", []))
        no_values = set(categories.get("no_values_with_unit", [])) | set(
            categories.get("no_values_and_unit_missing", [])
        )
        recovered: set[str] = set()
        recheck_paths = sorted((repo_root / "data/manifests/evds_backfill").glob(
            "evds_no_values_recheck_*/no_values_summary.json"
        ))
        for recheck_path in recheck_paths:
            recheck = _json(recheck_path, "EVDS tarih kontrolü")
            if (recheck.get("audit_sha256") != file_sha256(audit_path)
                    or recheck.get("inventory_sha256") != file_sha256(inventory_path)):
                continue
            ids = set(recheck.get("recovered_ids", []))
            if not ids <= no_values:
                raise CatalogError("EVDS tarih kontrolü denetim dışı seri içeriyor")
            recovered.update(ids)
        with inventory_path.open("r", encoding="utf-8-sig", newline="") as handle:
            inventory = {row["inventory_id"]: row for row in csv.DictReader(handle)}
        inventory_revision = hashlib.sha256(
            (file_sha256(audit_path) + file_sha256(inventory_path)
             + "".join(file_sha256(path) for path in recheck_paths)).encode("ascii")
        ).hexdigest()[:12]
        revision += f"+evds_inventory@{inventory_revision}"
        # The datagroup is context, not name: `name_tr` is what the lexical
        # resolver scores, and datagroup words there win partial matches.
        catalog = [
            item.model_copy(update={"datagroup_code": inventory[item.series_id]["datagroup_code"],
                                    "description_tr": item.description_tr
                                    or inventory[item.series_id].get("datagroup_name", ""),
                                    "catalog_revision": revision})
            if item.series_id in inventory else item.model_copy(update={"catalog_revision": revision})
            for item in catalog
        ]
        for series_id in sorted(missing_unit | no_values):
            if series_id in seen:
                continue
            row = inventory.get(series_id)
            if row is None:
                raise CatalogError(f"EVDS kabul denetiminde envantersiz seri: {series_id}")
            catalog.append(SeriesMeta(
                series_id=series_id,
                source="evds",
                source_series_code=row["series_code"],
                source_url=row.get("metadata_link", ""),
                name_tr=row["series_name"],
                description_tr=row.get("datagroup_name", ""),
                datagroup_code=row["datagroup_code"],
                frequency=Frequency(row["catalog_frequency"]),
                native_frequency=Frequency(row["catalog_frequency"]),
                measure_type=MeasureType.UNKNOWN,
                unit=row.get("unit", ""),
                coverage_start=(row.get("coverage_start") or "")[:7] or None,
                coverage_end=(row.get("coverage_end") or "")[:7] or None,
                status=(CatalogStatus.INSUFFICIENT_COVERAGE if series_id in no_values - recovered
                        else CatalogStatus.NEEDS_DEFINITION_CHECK),
                aggregation_rule="as_is",
                catalog_revision=revision,
                trust=TrustLevel.AUTHORITATIVE,
                notes=["EVDS tarih kontrolünde değer bulundu; semantik kabul bekliyor"
                       if series_id in recovered else
                       "EVDS kabul denetimi: sayısal kullanım için henüz uygun değil"],
            ))
    if not catalog:
        raise CatalogError("Seri kaydi bos")
    return tuple(catalog)


@lru_cache(maxsize=16)
def _load_session_catalog(
    repo_root: Path, session_key: tuple[str, str]
) -> tuple[SeriesMeta, ...]:
    """The core catalog plus one session's temporary series.

    Cached separately from the core, so admitting a web series into a session
    never re-reads the core registries. A session id that also exists in the
    core stops the load, exactly as two core registries sharing an id do.
    """

    from .acquired import ALIASES_NAME, SERIES_REGISTRY_NAME, session_acquired_paths

    core = _load_core_catalog(repo_root)
    paths = session_acquired_paths(repo_root)
    registry = paths.get(SERIES_REGISTRY_NAME)
    if registry is None:
        return core
    core_ids = {series.series_id for series in core}
    rows = [row for row in _rows(registry) if (row.get("series_id") or "").strip()]
    session_ids = {(row["series_id"] or "").strip() for row in rows}
    clash = sorted(core_ids & session_ids)
    if clash:
        raise CatalogError(f"{clash[0]} hem cekirdek katalogda hem oturum katalogunda var")
    aliases: dict[str, list[str]] = {}
    alias_path = paths.get(ALIASES_NAME)
    if alias_path is not None and alias_path.is_file():
        aliases = _aliases(alias_path, session_ids)
    core_revision = core[0].catalog_revision if core else ""
    revision = f"{core_revision}+session@{file_sha256(registry)[:12]}"
    labels = source_labels(repo_root)
    session = [
        _series_meta(
            row, revision=revision, aliases=aliases, default_trust=TrustLevel.INFERRED, sources=labels
        )
        for row in rows
    ]
    return core + tuple(session)


def load_core_catalog(repo_root: Path) -> tuple[SeriesMeta, ...]:
    """The core catalog only, whatever session is active (e.g. for the embedding index)."""

    return _load_core_catalog(repo_root)


def load_catalog(repo_root: Path) -> tuple[SeriesMeta, ...]:
    """Every reviewed series, plus the active session's temporary ones.

    See `_load_core_catalog` for the core rules. The session layer
    (`catalog/session.py`) is added only while a session for this root is
    active; its series carry trust `inferred` and a `+session@` revision.
    """

    from .acquired import session_layer_key

    key = session_layer_key(repo_root)
    if key is None or not key[1]:
        return _load_core_catalog(repo_root)
    return _load_session_catalog(repo_root, key)


def _clear_catalog_caches() -> None:
    _load_core_catalog.cache_clear()
    _load_session_catalog.cache_clear()


load_catalog.cache_clear = _clear_catalog_caches  # type: ignore[attr-defined]
