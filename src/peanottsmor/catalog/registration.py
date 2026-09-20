"""Catalog registration path for acquired series (Phase B).

Writes newly acquired series to dedicated acquired files:
- data/catalog/series_registry_acquired_v1.csv
- data/catalog/datasets_acquired.csv
- data/catalog/series_bindings_acquired.csv
- data/catalog/series_aliases_acquired.csv

Reviewed handoff registries (day1, full_v1) are never written to.
If acquisition quality is not 'pass'/'ok', status is forced to non-ready (NEEDS_DEFINITION_CHECK)
to uphold the 'sourced and wrong' rule.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Sequence

from pydantic import BaseModel, ConfigDict

from ..contracts import (
    CatalogStatus,
    DatasetKind,
    DatasetSnapshot,
    Frequency,
    MeasureType,
    PeriodEncoding,
    SeriesMeta,
    TrustLevel,
)
from ..lakehouse.acquisition import AcquisitionResult
from ..lakehouse.datasets import load_datasets
from ..lakehouse.schema_snapshot import build_schema_snapshot, verify_dataset_drift
from ..normalization.materialize import quarantine
from .loader import (
    ACQUIRED_REGISTRY_RELATIVE,
    ALIASES_ACQUIRED_RELATIVE,
    CatalogError,
    load_catalog,
)

DATASETS_ACQUIRED_RELATIVE = Path("data") / "catalog" / "datasets_acquired.csv"
BINDINGS_ACQUIRED_RELATIVE = Path("data") / "catalog" / "series_bindings_acquired.csv"

SERIES_REGISTRY_HEADER = [
    "series_id",
    "source",
    "official_series_code",
    "series_name",
    "target_frequency",
    "unit",
    "stock_or_flow",
    "aggregation_rule",
    "status",
    "start_date",
    "end_date",
    "trust",
    "source_url",
    "notes",
]

DATASETS_HEADER = [
    "dataset_id",
    "relative_path",
    "kind",
    "period_encoding",
    "period_columns",
    "period_grain",
    "entity_column",
    "aggregate_entities",
]

BINDINGS_HEADER = [
    "series_id",
    "dataset_id",
    "column",
    "recompute_dataset_id",
    "recompute_column",
    "notes",
]

ALIASES_HEADER = ["series_id", "alias"]

#: What the Silver materialiser writes. Named here so the registry row and the
#: file it points at cannot drift apart silently.
OBSERVATIONS_NAME = "observations.csv"
PERIOD_COLUMN = "period_end"
VALUE_COLUMN = "value"


class AcquiredSeriesRegistration(BaseModel):
    """Metadata required to register a newly acquired series in the catalog."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_id: str
    source: str
    official_series_code: str
    series_name: str
    target_frequency: Frequency
    unit: str
    stock_or_flow: MeasureType
    aggregation_rule: str = "as_is"
    status: CatalogStatus = CatalogStatus.READY
    start_date: str = ""
    end_date: str = ""
    trust: TrustLevel = TrustLevel.INFERRED
    source_url: str = ""
    notes: str = ""
    aliases: tuple[str, ...] = ()


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        lines = [line for line in handle if not line.lstrip().startswith("#")]
    return list(csv.DictReader(lines))


def _write_csv_rows(path: Path, header: Sequence[str], rows: Sequence[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(header))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in header})


def _require_columns(path: Path, columns: Sequence[str], series_id: str) -> None:
    """Refuse a registry row whose file does not have the columns it claims."""

    if not path.is_file():
        raise CatalogError(
            f"{series_id} icin gozlem dosyasi yok: {path.as_posix()}"
        )
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        header = next(csv.reader(handle), [])
    missing = [column for column in columns if column not in header]
    if missing:
        raise CatalogError(
            f"{series_id} gozlem dosyasinda beklenen sutunlar yok: "
            + ", ".join(missing)
        )


def _observed_coverage(
    repo_root: Path,
    acquisition_result: AcquisitionResult,
) -> tuple[str, str]:
    """The period range the acquired observations actually cover.

    Read from the Silver quality report the materialiser writes, never from what
    the request asked for and never from a default. A coverage window nobody
    measured is the catalog telling a reader that data exists where it does not,
    and every later refusal that depends on coverage would be computed from it.
    """

    quality_path = (
        repo_root
        / acquisition_result.silver_ref.directory_relative_path
        / "quality.json"
    )
    if not quality_path.is_file():
        raise CatalogError(
            f"Edinilen serinin kalite raporu yok, kapsam okunamadi: {quality_path.as_posix()}"
        )
    try:
        report = json.loads(quality_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CatalogError(f"Edinilen serinin kalite raporu okunamadi: {exc}") from exc

    start = str(report.get("first_period_end") or "").strip()
    end = str(report.get("last_period_end") or "").strip()
    if not start or not end:
        raise CatalogError(
            "Edinilen serinin kalite raporu ilk ve son dönemi bildirmiyor; "
            "kapsam uydurulmaz"
        )
    return start, end


def register_acquired_series(
    repo_root: Path,
    acquisition_result: AcquisitionResult,
    *,
    registration: AcquiredSeriesRegistration,
) -> SeriesMeta:
    """Register an acquired series into dedicated catalog and lakehouse tables.

    Guarantees:
    - Never modifies reviewed handoff CSVs (day1, full_v1).
    - If quality checks failed, marks status as NEEDS_DEFINITION_CHECK (fail-closed).
    - Prevents collision with reviewed catalog series.
    - Writes to series_registry_acquired_v1.csv, datasets_acquired.csv, series_bindings_acquired.csv.
    """
    repo_root = repo_root.resolve()

    # 1. Collision check against reviewed registries. A catalog that cannot be
    #    read is not an empty catalog: its error propagates rather than being
    #    read as "no collision", which would let an acquired row shadow a
    #    reviewed series nobody could see.
    for existing in load_catalog(repo_root):
        if existing.series_id != registration.series_id:
            continue
        if existing.trust in {TrustLevel.AUTHORITATIVE, TrustLevel.VERIFIED}:
            raise CatalogError(
                "Seri kimliği incelenmiş katalogda zaten mevcut; üzerine "
                f"yazılamaz: {registration.series_id}"
            )

    # 2. Quality gate ("sourced and wrong" rule). `acquire_series` refuses a
    #    failing report before it gets here, so this is the gate for any other
    #    caller. It records the series rather than refusing it: a row nobody may
    #    publish from is still something a reviewer should be able to see, and
    #    `resolve_series` blocks it while `bind_series` refuses it by status.
    if acquisition_result.quality_report.status not in {"pass", "ok"}:
        effective_status = CatalogStatus.NEEDS_DEFINITION_CHECK
    else:
        effective_status = registration.status

    # 3. Coverage is what the observations hold, not what the request asked for.
    start_date, end_date = _observed_coverage(repo_root, acquisition_result)

    # 4. Provenance is recorded or the registration stops. A series whose source
    #    address we had to invent is exactly the row a later reviewer would trust.
    source_url = (
        registration.source_url.strip()
        or acquisition_result.bronze_ref.request_url.strip()
    )
    if not source_url:
        raise CatalogError(
            f"{registration.series_id} icin kaynak adresi yok; kaynagi bilinmeyen "
            "seri kataloga yazilmaz"
        )

    # 5. Schema drift gate: Check whether the acquired dataset structurally drifted
    #    from its stored baseline schema. If drift is detected, quarantine the Silver
    #    directory and fail closed without writing anything to the catalog.
    from ..lakehouse.datasets import LakehouseError

    new_snapshot = DatasetSnapshot(
        dataset_id=acquisition_result.silver_ref.dataset_id,
        relative_path=f"{acquisition_result.silver_ref.directory_relative_path}/observations.csv",
        kind=DatasetKind.SERIES,
        period_encoding=PeriodEncoding.ISO_DATE,
        period_columns=("period_end",),
        period_grain=acquisition_result.silver_ref.frequency,
        sha256=acquisition_result.silver_ref.observations_sha256,
    )
    new_schema_ref = build_schema_snapshot(
        repo_root,
        acquisition_result.silver_ref.dataset_id,
        snapshot=new_snapshot,
    )
    try:
        verify_dataset_drift(repo_root, new_schema_ref)
    except LakehouseError as drift_exc:
        quarantine(
            repo_root,
            source=registration.source,
            ingest_id=acquisition_result.bronze_ref.ingest_id,
            stage="silver",
            error=drift_exc,
            evidence={
                "dataset_id": acquisition_result.silver_ref.dataset_id,
                "directory": acquisition_result.silver_ref.directory_relative_path,
            },
        )
        raise

    # 6. Write to series_registry_acquired_v1.csv
    series_reg_path = repo_root / ACQUIRED_REGISTRY_RELATIVE
    reg_rows = _read_csv_rows(series_reg_path)
    new_reg_row = {
        "series_id": registration.series_id,
        "source": registration.source,
        "official_series_code": registration.official_series_code,
        "series_name": registration.series_name,
        "target_frequency": registration.target_frequency.value,
        "unit": registration.unit,
        "stock_or_flow": registration.stock_or_flow.value,
        "aggregation_rule": registration.aggregation_rule,
        "status": effective_status.value,
        "start_date": start_date,
        "end_date": end_date,
        "trust": registration.trust.value,
        "source_url": source_url,
        "notes": registration.notes or f"Acquired from ingest {acquisition_result.bronze_ref.ingest_id}",
    }
    updated_reg_rows = [r for r in reg_rows if r.get("series_id") != registration.series_id]
    updated_reg_rows.append(new_reg_row)
    _write_csv_rows(series_reg_path, SERIES_REGISTRY_HEADER, updated_reg_rows)

    # 5. Write to datasets_acquired.csv. The row is checked against the file it
    #    describes: a registry entry naming a column the observations do not
    #    have fails when someone later reads the series, which is far from here.
    observations_relative = (
        f"{acquisition_result.silver_ref.directory_relative_path}/{OBSERVATIONS_NAME}"
    )
    _require_columns(
        repo_root / observations_relative,
        (PERIOD_COLUMN, VALUE_COLUMN),
        registration.series_id,
    )
    datasets_path = repo_root / DATASETS_ACQUIRED_RELATIVE
    ds_rows = _read_csv_rows(datasets_path)
    new_ds_row = {
        "dataset_id": acquisition_result.silver_ref.dataset_id,
        "relative_path": observations_relative,
        "kind": "series",
        "period_encoding": "iso_date",
        "period_columns": PERIOD_COLUMN,
        "period_grain": acquisition_result.silver_ref.frequency.value,
        "entity_column": "",
        "aggregate_entities": "",
    }
    updated_ds_rows = [r for r in ds_rows if r.get("dataset_id") != new_ds_row["dataset_id"]]
    updated_ds_rows.append(new_ds_row)
    _write_csv_rows(datasets_path, DATASETS_HEADER, updated_ds_rows)

    # 6. Write to series_bindings_acquired.csv
    bindings_path = repo_root / BINDINGS_ACQUIRED_RELATIVE
    b_rows = _read_csv_rows(bindings_path)
    new_b_row = {
        "series_id": registration.series_id,
        "dataset_id": acquisition_result.silver_ref.dataset_id,
        "column": VALUE_COLUMN,
        "recompute_dataset_id": "",
        "recompute_column": "",
        "notes": f"Acquired from {acquisition_result.bronze_ref.ingest_id}",
    }
    updated_b_rows = [r for r in b_rows if r.get("series_id") != registration.series_id]
    updated_b_rows.append(new_b_row)
    _write_csv_rows(bindings_path, BINDINGS_HEADER, updated_b_rows)

    # 7. Write aliases to series_aliases_acquired.csv if provided
    if registration.aliases:
        aliases_path = repo_root / ALIASES_ACQUIRED_RELATIVE
        a_rows = _read_csv_rows(aliases_path)
        existing_aliases = {(r.get("series_id"), r.get("alias")) for r in a_rows}
        for alias in registration.aliases:
            if (registration.series_id, alias) not in existing_aliases:
                a_rows.append({"series_id": registration.series_id, "alias": alias})
                existing_aliases.add((registration.series_id, alias))
        _write_csv_rows(aliases_path, ALIASES_HEADER, a_rows)

    # 8. Invalidate dataset cache so load_datasets picks up the new snapshot
    load_datasets.cache_clear()

    # 9. Reload catalog and return registered SeriesMeta
    refreshed_catalog = load_catalog(repo_root)
    for meta in refreshed_catalog:
        if meta.series_id == registration.series_id:
            return meta

    raise CatalogError(
        f"{registration.series_id} kaydedildi ancak yüklenen katalogda bulunamadı"
    )
