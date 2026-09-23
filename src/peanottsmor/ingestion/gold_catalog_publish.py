"""Admit reviewed BDDK and EVDS Gold series into the acquired catalog.

`bddk_catalog_publish.py` (monthly) reconstructs registrations from a
backfill run report. That does not work here: every `run.json`/`plan.json`
under `data/manifests/bddk_{weekly,finturk}_backfill/` was unpacked from a
release bundle and carries the ZIP epoch (1980-01-01) as its mtime, so
"the latest run" is unrecoverable, and a run report names one Bronze fetch
while the immutable Gold tree is the thing actually being published. This
module builds registrations directly from `data/curated/native/v2/bddk/
{weekly,finturk}_backfill/`, the same pattern §Phase 4 uses for EVDS.

A weekly or FinTürk Gold file holds many series in one physical Parquet
(one weekly file ~300 series, one FinTürk table ~28-217 series x 82 cities).
Every series in a file is discovered from the file's own `series_id`
column -- never reconstructed by combining `items[] x parties[] x columns[]`,
which risks registering a series id that was never actually published for a
particular item/party/column combination. Column semantics (measure_type,
cumulation, unit, table/item names) come from `data/catalog/
bddk_source_classification.csv`, joined on the inventory id embedded in
each series id; every referenced weekly/FinTürk inventory id there is
already `review_status=reviewed` (verified against the ingested corpus
before this module was written).

Every series keeps `dataset_id = series_id` -- the same invariant BDDK
monthly already uses -- even though many series share one physical file;
`lakehouse/tables.py::_read_once` shares the physical read across them by
file path, not by `dataset_id`, so this costs nothing at query time. Every
series carries `row_filter_column="series_id"` /
`row_filter_value=<series_id>`; `lakehouse/binding.py::bind_series` refuses
any binding onto a multi-series file that omits this.

Dry-run is the default; `--apply` requires no extra confirmation (unlike
`bddk_catalog_publish.py`'s `--inventory-id` gate) because there is no
run-derived scope to name explicitly -- the whole family is the unit, and
`--offset`/`--limit` make a large family resumable in reviewable batches.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pyarrow as pa
import pyarrow.parquet as pq

from ..catalog import (
    AcquiredSeriesRegistration,
    admit_acquired_series_batch,
    backfill_aggregation_rule,
)
from ..catalog.resolve import fold
from ..contracts import (
    CatalogStatus,
    CumulationType,
    Frequency,
    MeasureType,
    ResetFrequency,
    TrustLevel,
)
from .bddk_monthly_backfill import _slug
from .common import default_repo_root, repo_root_type

Family = Literal["bddk_weekly", "bddk_finturk", "bddk_monthly", "evds"]

GOLD_ROOTS: dict[Family, Path] = {
    "bddk_weekly": Path("data") / "curated" / "native" / "v2" / "bddk" / "weekly_backfill",
    "bddk_finturk": Path("data") / "curated" / "native" / "v2" / "bddk" / "finturk_backfill",
    "bddk_monthly": Path("data") / "curated" / "native" / "v2" / "bddk" / "monthly_backfill",
    "evds": Path("data") / "curated" / "native" / "v2" / "evds" / "backfill",
}
CLASSIFICATION_PATHS: dict[Family, Path] = {
    "bddk_weekly": Path("data") / "catalog" / "bddk_source_classification.csv",
    "bddk_finturk": Path("data") / "catalog" / "bddk_source_classification.csv",
    "bddk_monthly": Path("data") / "catalog" / "bddk_source_classification.csv",
    "evds": Path("data") / "catalog" / "evds_source_classification.csv",
}

#: FinTürk's abroad total, kept as a row rather than dropped -- see
#: `lakehouse/tables.py`'s `aggregate_entities` handling.
FINTURK_ABROAD_ENTITY = "YURT DIŞI"
FINTURK_ENTITY_COLUMN = "dim_city"
EVDS_SERIES_MARKET_URL = "https://evds2.tcmb.gov.tr/index.php?/evds/serieMarket"


class GoldPublishError(RuntimeError):
    """Existing Gold cannot be safely turned into catalogue registrations."""


@dataclass(frozen=True)
class GoldPublishPlan:
    family: Family
    gold_directories: tuple[str, ...]
    registrations: tuple[AcquiredSeriesRegistration, ...]
    #: Series present in a Gold file with no non-null value; never registered.
    empty_series: tuple[str, ...] = ()


def _load_json(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise GoldPublishError(f"JSON okunamadı: {path}") from exc
    if not isinstance(value, dict):
        raise GoldPublishError(f"JSON nesne olmalı: {path}")
    return value


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise GoldPublishError(f"Eksik metadata: {field}")
    if "�" in value or "\x00" in value:
        raise GoldPublishError(f"Bozuk metadata karakteri: {field}")
    return value


def _load_classification(repo_root: Path, family: Family) -> dict[str, dict[str, str]]:
    path = repo_root / CLASSIFICATION_PATHS[family]
    if not path.is_file():
        raise GoldPublishError(f"Sınıflandırma dosyası yok: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    by_inventory_id = {row["inventory_id"]: row for row in rows if row.get("inventory_id")}
    if not by_inventory_id:
        raise GoldPublishError("Sınıflandırma dosyası boş")
    return by_inventory_id


def _series_coverage(parquet_path: Path) -> dict[str, tuple[str, str] | None]:
    """Every series of one Gold file and the periods it actually has a value for.

    The series list is read, not guessed. A file passes its quality gate as a
    whole, so one series inside a multi-series file can still hold no value
    at all, and a short series would otherwise inherit the file's full span.
    `None` marks a series without a single non-null value.
    """

    try:
        table = pq.read_table(parquet_path, columns=["series_id", "period_end", "value"])
    except (OSError, KeyError, pa.ArrowInvalid) as exc:
        raise GoldPublishError(f"{parquet_path}: series_id/period_end/value okunamadı: {exc}") from exc
    coverage: dict[str, tuple[str, str] | None] = {}
    for series_id, period_end, value in zip(
        table.column("series_id").to_pylist(),
        table.column("period_end").to_pylist(),
        table.column("value").to_pylist(),
        strict=True,
    ):
        if not series_id:
            continue
        current = coverage.setdefault(series_id, None)
        if value is None or value != value:  # NaN is as empty as null
            continue
        period = str(period_end)[:10]
        coverage[series_id] = (
            (period, period) if current is None else (min(current[0], period), max(current[1], period))
        )
    if not coverage:
        raise GoldPublishError(f"{parquet_path}: series_id sütunu boş")
    return dict(sorted(coverage.items()))


def _classification_row(
    classification: dict[str, dict[str, str]], inventory_id: str, series_id: str
) -> dict[str, str]:
    row = classification.get(inventory_id)
    if row is None:
        raise GoldPublishError(
            f"{series_id}: {inventory_id} sınıflandırma tablosunda yok"
        )
    if row.get("review_status") != "reviewed":
        raise GoldPublishError(
            f"{series_id}: {inventory_id} henüz incelenmedi (review_status="
            f"{row.get('review_status')!r})"
        )
    return row


def _weekly_registration(
    repo_root: Path,
    *,
    series_id: str,
    gold_relative: Path,
    observations_sha256: str,
    coverage_start: str,
    coverage_end: str,
    manifest: dict[str, object],
    classification: dict[str, dict[str, str]],
) -> AcquiredSeriesRegistration:
    parts = series_id.split(".")
    if len(parts) != 5 or parts[:2] != ["bddk", "weekly"]:
        raise GoldPublishError(f"Beklenmeyen haftalık BDDK series_id: {series_id}")
    item_hash, party_slug, column_slug = parts[2], parts[3], parts[4]
    inventory_id = f"bddk.weekly.{item_hash}"

    row = _classification_row(classification, inventory_id, series_id)

    parties = manifest.get("parties")
    if not isinstance(parties, list):
        raise GoldPublishError(f"{series_id}: manifest parties listesi yok")
    party_label = next(
        (label for _code, label in parties if _slug(label) == party_slug), None
    )
    if party_label is None:
        raise GoldPublishError(f"{series_id}: parti kodu çözülemedi ({party_slug})")

    columns = manifest.get("columns")
    if not isinstance(columns, list):
        raise GoldPublishError(f"{series_id}: manifest columns listesi yok")
    column_label = next((col for col in columns if _slug(col) == column_slug), None)
    if column_label is None:
        raise GoldPublishError(f"{series_id}: kolon adı çözülemedi ({column_slug})")

    table_name = _text(row.get("table_name"), "table_name")
    item_name = _text(row.get("item_name"), "item_name")
    measure_type = MeasureType(_text(row.get("measure_type"), "measure_type"))
    classification_revision = _text(row.get("classification_revision"), "classification_revision")

    return AcquiredSeriesRegistration(
        series_id=series_id,
        dataset_id=series_id,
        source="bddk",
        official_series_code=f"{row.get('item_code', '')}@taraf={party_label}",
        series_name=f"{table_name} - {item_name} - {party_label} - {column_label}",
        unit=_text(row.get("unit"), "unit"),
        measure_type=measure_type,
        cumulation=CumulationType(_text(row.get("cumulation"), "cumulation")),
        reset_frequency=ResetFrequency(_text(row.get("reset_frequency"), "reset_frequency")),
        requires_prior_period=str(row.get("requires_prior_period", "")).strip().lower() == "true",
        frequency=Frequency.WEEKLY,
        coverage_start=coverage_start,
        coverage_end=coverage_end,
        observations_relative_path=gold_relative.as_posix(),
        source_url=_text(row.get("source_url"), "source_url"),
        observations_sha256=observations_sha256,
        aliases=(
            f"{item_name} {party_label} {column_label}",
            f"{table_name} {item_name} {party_label} {column_label}",
        ),
        trust=TrustLevel.AUTHORITATIVE,
        aggregation_rule=backfill_aggregation_rule(measure_type),
        row_filter_column="series_id",
        row_filter_value=series_id,
        notes=f"BDDK reviewed inventory {inventory_id}; classification {classification_revision}",
    )


def _finturk_registration(
    *,
    series_id: str,
    gold_relative: Path,
    observations_sha256: str,
    coverage_start: str,
    coverage_end: str,
    manifest: dict[str, object],
    classification: dict[str, dict[str, str]],
) -> AcquiredSeriesRegistration:
    parts = series_id.split(".")
    if len(parts) != 4 or parts[:2] != ["bddk", "finturk"]:
        raise GoldPublishError(f"Beklenmeyen FinTürk series_id: {series_id}")
    item_hash, party_slug = parts[2], parts[3]
    inventory_id = f"bddk.finturk.{item_hash}"

    row = _classification_row(classification, inventory_id, series_id)

    parties = manifest.get("parties")
    if not isinstance(parties, list):
        raise GoldPublishError(f"{series_id}: manifest parties listesi yok")
    party_label = next(
        (label for _code, label in parties if _slug(label) == party_slug), None
    )
    if party_label is None:
        raise GoldPublishError(f"{series_id}: parti kodu çözülemedi ({party_slug})")

    table = manifest.get("table")
    if not isinstance(table, dict):
        raise GoldPublishError(f"{series_id}: manifest table metadata yok")
    table_name = _text(table.get("name"), "table.name")
    item_name = _text(row.get("item_name"), "item_name")
    measure_type = MeasureType(_text(row.get("measure_type"), "measure_type"))
    classification_revision = _text(row.get("classification_revision"), "classification_revision")

    return AcquiredSeriesRegistration(
        series_id=series_id,
        dataset_id=series_id,
        source="bddk",
        official_series_code=f"{row.get('item_code', '')}@taraf={party_label}",
        series_name=f"{table_name} - {item_name} - {party_label}",
        unit=_text(row.get("unit"), "unit"),
        measure_type=measure_type,
        cumulation=CumulationType(_text(row.get("cumulation"), "cumulation")),
        reset_frequency=ResetFrequency(_text(row.get("reset_frequency"), "reset_frequency")),
        requires_prior_period=str(row.get("requires_prior_period", "")).strip().lower() == "true",
        frequency=Frequency.QUARTERLY,
        coverage_start=coverage_start,
        coverage_end=coverage_end,
        observations_relative_path=gold_relative.as_posix(),
        source_url=_text(row.get("source_url"), "source_url"),
        observations_sha256=observations_sha256,
        aliases=(
            f"{item_name} {party_label}",
            f"{table_name} {item_name} {party_label}",
        ),
        trust=TrustLevel.AUTHORITATIVE,
        aggregation_rule=backfill_aggregation_rule(measure_type),
        row_filter_column="series_id",
        row_filter_value=series_id,
        dataset_kind="panel",
        entity_column=FINTURK_ENTITY_COLUMN,
        aggregate_entities=FINTURK_ABROAD_ENTITY,
        notes=f"BDDK reviewed inventory {inventory_id}; classification {classification_revision}",
    )


def _monthly_registration(
    *,
    series_id: str,
    gold_relative: Path,
    observations_sha256: str,
    coverage_start: str,
    coverage_end: str,
    manifest: dict[str, object],
    classification: dict[str, dict[str, str]],
) -> AcquiredSeriesRegistration:
    """Register one BDDK monthly Gold file without relying on a run report.

    Monthly series ids encode an inventory hash followed by a variable number
    of party/value-column slugs.  The immutable Silver manifest remains the
    authority for the concrete source column, while the classification row
    supplies its reviewed semantic contract.
    """

    parts = series_id.split(".")
    if len(parts) < 4 or parts[:2] != ["bddk", "monthly"]:
        raise GoldPublishError(f"Beklenmeyen aylık BDDK series_id: {series_id}")
    inventory_id = f"bddk.monthly.{parts[2]}"
    row = _classification_row(classification, inventory_id, series_id)
    source_codes = manifest.get("source_series_codes")
    if not isinstance(source_codes, list) or not source_codes or not all(
        isinstance(code, str) and code.strip() for code in source_codes
    ):
        raise GoldPublishError(f"{series_id}: source_series_codes geçersiz")
    source_column = _text(manifest.get("source_value_column"), "source_value_column")
    party = manifest.get("party")
    party_code = ""
    party_label = ""
    if party is not None:
        if not isinstance(party, dict):
            raise GoldPublishError(f"{series_id}: party metadata geçersiz")
        party_code = _text(party.get("code"), "party.code")
        party_label = _text(party.get("label"), "party.label")
    table_name = _text(row.get("table_name"), "table_name")
    item_name = _text(row.get("item_name"), "item_name")
    measure_type = MeasureType(_text(row.get("measure_type"), "measure_type"))
    classification_revision = _text(row.get("classification_revision"), "classification_revision")

    return AcquiredSeriesRegistration(
        series_id=series_id,
        dataset_id=series_id,
        source="bddk",
        official_series_code=(
            f"{','.join(source_codes)}?{source_column}@taraf={party_code}"
            if party_code
            else f"{','.join(source_codes)}?{source_column}"
        ),
        series_name=" - ".join(
            item for item in (table_name, item_name, party_label, source_column) if item
        ),
        unit=_text(row.get("unit"), "unit"),
        measure_type=measure_type,
        cumulation=CumulationType(_text(row.get("cumulation"), "cumulation")),
        reset_frequency=ResetFrequency(_text(row.get("reset_frequency"), "reset_frequency")),
        requires_prior_period=str(row.get("requires_prior_period", "")).strip().lower() == "true",
        frequency=Frequency.MONTHLY,
        coverage_start=coverage_start,
        coverage_end=coverage_end,
        observations_relative_path=gold_relative.as_posix(),
        source_url=_text(row.get("source_url"), "source_url"),
        observations_sha256=observations_sha256,
        aliases=(
            " ".join(item for item in (item_name, party_label, source_column) if item),
            " ".join(item for item in (table_name, item_name, party_label, source_column) if item),
        ),
        trust=TrustLevel.AUTHORITATIVE,
        aggregation_rule=backfill_aggregation_rule(measure_type),
        notes=f"BDDK reviewed inventory {inventory_id}; classification {classification_revision}",
    )


def _evds_registration(
    *,
    series_id: str,
    gold_relative: Path,
    observations_sha256: str,
    coverage_start: str,
    coverage_end: str,
    classification: dict[str, dict[str, str]],
) -> AcquiredSeriesRegistration | None:
    """Turn one classified EVDS series into a selectable Gold registration.

    `as_is` deliberately means no reviewed conversion method exists.  It is
    not registered even as blocked metadata: leaving it out prevents a future
    policy change from accidentally making an unclassified series executable.
    """

    if not series_id.startswith("evds."):
        raise GoldPublishError(f"Beklenmeyen EVDS series_id: {series_id}")
    row = classification.get(series_id)
    if row is None:
        raise GoldPublishError(f"{series_id}: sınıflandırma tablosunda yok")
    aggregation_rule = (row.get("aggregation_rule") or "").strip()
    if aggregation_rule == "as_is":
        return None
    review_status = (row.get("review_status") or "").strip()
    if review_status not in {"reviewed", "needs_review"}:
        raise GoldPublishError(f"{series_id}: bilinmeyen EVDS review_status={review_status!r}")
    measure_type = MeasureType(_text(row.get("measure_type"), "measure_type"))
    frequency = Frequency(_text(row.get("catalog_frequency"), "catalog_frequency"))
    datagroup_name = _text(row.get("datagroup_name"), "datagroup_name")
    source_name = _text(row.get("series_name"), "series_name")
    # The item name alone is the scored name; the datagroup stays an alias
    # here and becomes `description_tr` in the loader. In the name, its words
    # win partial matches ("benzin fiyatı" -> "... Fiyat Endeksi - ...").
    series_name = source_name
    classification_revision = _text(row.get("classification_revision"), "classification_revision")
    return AcquiredSeriesRegistration(
        series_id=series_id,
        dataset_id=series_id,
        source="evds",
        official_series_code=_text(row.get("series_code"), "series_code"),
        series_name=series_name,
        unit=_text(row.get("unit"), "unit"),
        measure_type=measure_type,
        cumulation=CumulationType(_text(row.get("cumulation"), "cumulation")),
        reset_frequency=ResetFrequency(_text(row.get("reset_frequency"), "reset_frequency")),
        requires_prior_period=str(row.get("requires_prior_period", "")).strip().lower() == "true",
        frequency=frequency,
        coverage_start=coverage_start,
        coverage_end=coverage_end,
        observations_relative_path=gold_relative.as_posix(),
        # Archive datagroups legitimately omit their individual metadata URL.
        # Keep the official EVDS series market as a traceable source rather
        # than rejecting otherwise classified, deliberately blocked rows.
        source_url=(row.get("metadata_link") or "").strip() or EVDS_SERIES_MARKET_URL,
        observations_sha256=observations_sha256,
        aliases=(fold(source_name), fold(f"{datagroup_name} {source_name}")),
        trust=TrustLevel.VERIFIED,
        aggregation_rule=aggregation_rule,
        status=(
            CatalogStatus.READY
            if review_status == "reviewed"
            else CatalogStatus.NEEDS_DEFINITION_CHECK
        ),
        row_filter_column="series_id",
        row_filter_value=series_id,
        notes=(
            f"EVDS semantic classification {classification_revision}; "
            f"{row.get('semantic_rule_id', '')}"
        ).rstrip("; "),
    )


def build_gold_publish_plan(
    repo_root: Path,
    *,
    family: Family,
    offset: int = 0,
    limit: int | None = None,
    category_path_prefix: str | None = None,
) -> GoldPublishPlan:
    """Build registrations for every series in a family's Gold tree."""

    repo_root = repo_root.resolve()
    if family not in GOLD_ROOTS:
        raise GoldPublishError(f"Bilinmeyen aile: {family!r}")
    gold_root = repo_root / GOLD_ROOTS[family]
    if not gold_root.is_dir():
        raise GoldPublishError(f"Gold ağacı yok: {gold_root}")

    # Monthly BDDK files are nested by scope/item/party/column; the other
    # families are one level deep.  The manifest is the stable boundary in
    # both layouts, so discover it recursively rather than reconstructing a
    # directory scheme from a historic backfill report.
    gold_dirs = sorted(
        manifest_path.parent for manifest_path in gold_root.rglob("gold_manifest.json")
    )
    if offset < 0:
        raise GoldPublishError("offset negatif olamaz")
    selected = gold_dirs[offset:] if limit is None else gold_dirs[offset : offset + limit]
    if not selected:
        raise GoldPublishError("Yayınlanacak Gold dizini yok")

    classification = _load_classification(repo_root, family)

    registrations: list[AcquiredSeriesRegistration] = []
    used_dirs: list[str] = []
    empty: list[str] = []
    for gold_dir in selected:
        gold_manifest = _load_json(gold_dir / "gold_manifest.json")
        quality = _load_json(gold_dir / "quality.json")
        if quality.get("status") not in {"pass", "ok"}:
            raise GoldPublishError(f"{gold_dir}: Gold kalite kapısını geçmedi")

        gold = gold_manifest.get("gold")
        if not isinstance(gold, dict):
            raise GoldPublishError(f"{gold_dir}: gold_manifest.gold eksik")
        observations_sha256 = _text(gold.get("observations_sha256"), "gold.observations_sha256")
        observations_name = _text(gold.get("observations_name"), "gold.observations_name")
        gold_relative = (gold_dir / observations_name).relative_to(repo_root)

        silver = gold_manifest.get("silver")
        if not isinstance(silver, dict):
            raise GoldPublishError(f"{gold_dir}: gold_manifest.silver eksik")
        silver_path = repo_root / _text(silver.get("path"), "silver.path")
        silver_manifest = _load_json(silver_path / "normalization_manifest.json")

        coverage = _series_coverage(gold_dir / observations_name)
        if family == "bddk_monthly" and len(coverage) != 1:
            raise GoldPublishError(f"{gold_dir}: aylık Gold dosyası tek seri içermeli")
        directory_registrations: list[AcquiredSeriesRegistration] = []
        for series_id, span in coverage.items():
            if span is None:
                empty.append(series_id)
                continue
            coverage_start, coverage_end = span[0][:7], span[1][:7]
            if family == "bddk_weekly":
                directory_registrations.append(
                    _weekly_registration(
                        repo_root,
                        series_id=series_id,
                        gold_relative=gold_relative,
                        observations_sha256=observations_sha256,
                        coverage_start=coverage_start,
                        coverage_end=coverage_end,
                        manifest=silver_manifest,
                        classification=classification,
                    )
                )
            elif family == "bddk_finturk":
                directory_registrations.append(
                    _finturk_registration(
                        series_id=series_id,
                        gold_relative=gold_relative,
                        observations_sha256=observations_sha256,
                        coverage_start=coverage_start,
                        coverage_end=coverage_end,
                        manifest=silver_manifest,
                        classification=classification,
                    )
                )
            elif family == "bddk_monthly":
                directory_registrations.append(
                    _monthly_registration(
                        series_id=series_id,
                        gold_relative=gold_relative,
                        observations_sha256=observations_sha256,
                        coverage_start=coverage_start,
                        coverage_end=coverage_end,
                        manifest=silver_manifest,
                        classification=classification,
                    )
                )
            else:
                registration = _evds_registration(
                    series_id=series_id,
                    gold_relative=gold_relative,
                    observations_sha256=observations_sha256,
                    coverage_start=coverage_start,
                    coverage_end=coverage_end,
                    classification=classification,
                )
                if registration is not None:
                    directory_registrations.append(registration)

        if category_path_prefix is not None:
            if family != "evds":
                raise GoldPublishError("category_path_prefix yalnız EVDS için kullanılabilir")
            directory_registrations = [
                item
                for item in directory_registrations
                if (classification[item.series_id].get("category_path") or "").startswith(
                    category_path_prefix
                )
            ]
        if directory_registrations:
            used_dirs.append(gold_dir.relative_to(repo_root).as_posix())
            registrations.extend(directory_registrations)

    registrations.sort(key=lambda registration: registration.series_id)
    return GoldPublishPlan(
        family=family,
        gold_directories=tuple(used_dirs),
        registrations=tuple(registrations),
        empty_series=tuple(sorted(empty)),
    )


def publish_gold_plan(
    repo_root: Path, plan: GoldPublishPlan, *, chunk_size: int = 4000
) -> dict[str, object]:
    """Publish a plan's registrations in resumable, atomically-published chunks.

    Each chunk is one `admit_acquired_series_batch` call -- one flock, one
    atomic pointer swap. Re-running an already-published chunk is a no-op
    (identical registrations compare equal and only the pointer is
    re-swapped), so resuming after an interruption is running the same
    command again.
    """

    if chunk_size < 1:
        raise GoldPublishError("chunk_size en az 1 olmalı")
    registrations = list(plan.registrations)
    chunks = [registrations[i : i + chunk_size] for i in range(0, len(registrations), chunk_size)]
    published = 0
    for chunk in chunks:
        admitted = admit_acquired_series_batch(repo_root, chunk)
        published += len(admitted)
    return {
        "family": plan.family,
        "gold_directories": len(plan.gold_directories),
        "series_count": len(plan.registrations),
        "chunk_count": len(chunks),
        "chunk_size": chunk_size,
        "published_series_count": published,
    }


def _summary(plan: GoldPublishPlan, *, applied: bool, result: dict[str, object] | None = None) -> dict[str, object]:
    base = {
        "mode": "apply" if applied else "dry_run",
        "family": plan.family,
        "gold_directory_count": len(plan.gold_directories),
        "series_count": len(plan.registrations),
        "sample_series_ids": [item.series_id for item in plan.registrations[:20]],
        "empty_series_count": len(plan.empty_series),
        "sample_empty_series_ids": list(plan.empty_series[:20]),
    }
    if result is not None:
        base["publish_result"] = result
    return base


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BDDK/EVDS Gold serilerini kontrollü olarak kataloğa yayınla")
    parser.add_argument("--family", choices=sorted(GOLD_ROOTS), required=True)
    parser.add_argument(
        "--repo-root", type=repo_root_type, default=default_repo_root(__file__)
    )
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--category-path-prefix")
    parser.add_argument("--chunk-size", type=int, default=4000)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    try:
        plan = build_gold_publish_plan(
            args.repo_root,
            family=args.family,
            offset=args.offset,
            limit=args.limit,
            category_path_prefix=args.category_path_prefix,
        )
        result = (
            publish_gold_plan(args.repo_root, plan, chunk_size=args.chunk_size)
            if args.apply
            else None
        )
    except (GoldPublishError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(_summary(plan, applied=args.apply, result=result), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
