"""Atomically admit an immutable Silver series into the acquired catalog."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Mapping, Sequence

from pydantic import BaseModel, ConfigDict, model_validator

from ..contracts import (
    CatalogStatus,
    CumulationType,
    Frequency,
    MeasureType,
    ResetFrequency,
    SeriesMeta,
    TrustLevel,
)
from ..normalization.silver_io import (
    TableReadError,
    read_table_columns,
    read_table_distinct_values,
)
from ..validation.dataset import file_sha256
from .acquired import (
    ACQUIRED_POINTER_RELATIVE,
    ACQUIRED_ROOT_RELATIVE,
    ALIASES_NAME,
    BINDINGS_NAME,
    DATASETS_NAME,
    MANIFEST_NAME,
    SERIES_REGISTRY_NAME,
    active_acquired_paths,
)
from .loader import CatalogError, load_catalog
from .resolve import fold

SERIES_HEADER = (
    "series_id",
    "source",
    "official_series_code",
    "series_name",
    "target_frequency",
    "unit",
    "stock_or_flow",
    "cumulation",
    "reset_frequency",
    "requires_prior_period",
    "aggregation_rule",
    "status",
    "start_date",
    "end_date",
    "trust",
    "source_url",
    "notes",
)
DATASETS_HEADER = (
    "dataset_id",
    "relative_path",
    "kind",
    "period_encoding",
    "period_columns",
    "period_grain",
    "entity_column",
    "aggregate_entities",
)
BINDINGS_HEADER = (
    "series_id",
    "dataset_id",
    "column",
    "row_filter_column",
    "row_filter_value",
    "recompute_dataset_id",
    "recompute_column",
    "notes",
)
ALIASES_HEADER = ("series_id", "alias")


#: The conversion method a backfilled monthly series declares, by what it
#: measures. A stock is read at the period end; a flow is summed, which is
#: right because the backfills store per-month flows (a year-to-date
#: publication is de-cumulated in Silver). A BDDK ratio is a month-end
#: balance-sheet figure, so it too is read at the period end -- the same point
#: in time as the quarter-end stocks it is joined with. Any other measure type
#: declares no conversion until someone reviews it.
BACKFILL_AGGREGATION_RULES: dict[MeasureType, str] = {
    MeasureType.STOCK: "last_observation",
    MeasureType.FLOW: "sum",
    MeasureType.RATIO: "last_observation",
}
NO_CONVERSION_RULE = "as_is_monthly"


def backfill_aggregation_rule(measure_type: MeasureType) -> str:
    """The `aggregation_rule` a backfilled monthly series is registered with."""

    return BACKFILL_AGGREGATION_RULES.get(measure_type, NO_CONVERSION_RULE)


class AcquiredSeriesRegistration(BaseModel):
    """The semantic and physical row published by one promotion."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_id: str
    dataset_id: str
    source: str = "web"
    official_series_code: str = ""
    series_name: str
    unit: str
    measure_type: MeasureType
    cumulation: CumulationType = CumulationType.NONE
    reset_frequency: ResetFrequency = ResetFrequency.NONE
    requires_prior_period: bool = False
    frequency: Frequency = Frequency.MONTHLY
    coverage_start: str
    coverage_end: str
    observations_relative_path: str
    source_url: str
    observations_sha256: str
    #: When `dataset_id` names a file that holds more than this one series
    #: (an EVDS datagroup parquet, a BDDK weekly/FinTürk file), this pair
    #: selects this series' own rows. Empty for a one-series-per-file
    #: dataset. Both must be set together; see `SeriesBinding.has_row_filter`.
    row_filter_column: str = ""
    row_filter_value: str = ""
    aliases: tuple[str, ...] = ()
    trust: TrustLevel = TrustLevel.INFERRED
    status: CatalogStatus = CatalogStatus.READY
    aggregation_rule: str = "as_is_monthly"
    notes: str = "User-approved external source"

    #: Physical dataset shape. `series` (default) is one period column per
    #: row; `panel` additionally carries `entity_column` values (e.g. BDDK
    #: FinTürk's city dimension) that must be aggregated explicitly rather
    #: than summed blindly -- see `aggregate_entities`.
    dataset_kind: str = "series"
    entity_column: str = ""
    aggregate_entities: str = ""

    @model_validator(mode="after")
    def complete_row_filter(self) -> "AcquiredSeriesRegistration":
        if bool(self.row_filter_column) != bool(self.row_filter_value):
            raise ValueError("row_filter_column ve row_filter_value birlikte tanımlanmalı")
        return self


class AcquiredSemanticRevision(BaseModel):
    """Human-reviewed semantics for one immutable acquired series."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    measure_type: MeasureType
    cumulation: CumulationType = CumulationType.NONE
    reset_frequency: ResetFrequency = ResetFrequency.NONE
    requires_prior_period: bool = False
    aggregation_rule: str
    unit: str | None = None
    reviewer: str
    evidence_url: str
    review_id: str

    @model_validator(mode="after")
    def valid_semantics(self) -> "AcquiredSemanticRevision":
        if self.measure_type is MeasureType.UNKNOWN:
            raise ValueError("reviewed measure_type unknown olamaz")
        if not self.reviewer.strip() or not self.review_id.strip():
            raise ValueError("reviewer ve review_id zorunludur")
        if not self.evidence_url.startswith("https://"):
            raise ValueError("evidence_url HTTPS olmalıdır")
        if self.unit is not None and not self.unit.strip():
            raise ValueError("reviewed unit boş olamaz")
        if self.cumulation is CumulationType.NONE:
            if self.reset_frequency is not ResetFrequency.NONE or self.requires_prior_period:
                raise ValueError("non-cumulative review reset/baseline isteyemez")
        elif self.measure_type is not MeasureType.FLOW:
            raise ValueError("yalnız flow serisi cumulative olabilir")
        elif self.cumulation is CumulationType.YEAR_TO_DATE:
            if self.reset_frequency is not ResetFrequency.YEARLY:
                raise ValueError("year_to_date review yearly reset ister")
        elif self.reset_frequency is not ResetFrequency.NEVER or not self.requires_prior_period:
            raise ValueError("since_inception review never reset ve prior period ister")
        return self


def _read_rows(path: Path | None) -> list[dict[str, str]]:
    if path is None or not path.is_file():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _read_binding_rows(path: Path | None) -> list[dict[str, str]]:
    """Read old and new binding CSV revisions with the same in-memory shape."""

    rows = _read_rows(path)
    for row in rows:
        row.setdefault("row_filter_column", "")
        row.setdefault("row_filter_value", "")
    return rows


def _csv_bytes(header: Sequence[str], rows: Sequence[dict[str, str]]) -> bytes:
    import io

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(header), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({name: row.get(name, "") for name in header})
    return buffer.getvalue().encode("utf-8")


def _json_bytes(payload: object) -> bytes:
    return (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")


def _require_columns(path: Path, required: tuple[str, ...]) -> None:
    if not path.is_file():
        raise CatalogError(f"Acquired gözlem dosyası yok: {path.as_posix()}")
    try:
        header = read_table_columns(path)
    except TableReadError as exc:
        raise CatalogError(f"Acquired gözlem dosyası okunamadı: {exc}") from exc
    missing = [name for name in required if name not in header]
    if missing:
        raise CatalogError(
            "Acquired gözlem dosyasında beklenen sütunlar yok: " + ", ".join(missing)
        )


def _filter_values(path: Path, column: str) -> set[str]:
    try:
        return read_table_distinct_values(path, column)
    except TableReadError as exc:
        raise CatalogError(f"Acquired satır filtresi okunamadı: {exc}") from exc


def _require_immutable_snapshot_quality(repo_root: Path, observations_path: Path) -> None:
    """Refuse admission unless the snapshot's own quality gate already passed.

    Works identically for a Silver directory (`write_immutable(..., stage="silver")`)
    and a Gold directory (`write_immutable(..., stage="gold")`, see
    `curation/native.py`): both write a `quality.json` with `status` and a
    `CHECKSUMS.sha256` covering their own observations and quality files.
    Admission never re-derives quality; it only checks that someone already did.
    """

    directory = observations_path.parent
    quality_path = directory / "quality.json"
    checksums_path = directory / "CHECKSUMS.sha256"
    if not quality_path.is_file() or not checksums_path.is_file():
        raise CatalogError("Kalite raporu veya checksum manifesti yok")
    try:
        quality = json.loads(quality_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CatalogError("Kalite raporu okunamadı") from exc
    if quality.get("status") not in {"pass", "ok"}:
        raise CatalogError("Kalite kapısını geçmedi; kataloga alınamaz")

    covered: dict[Path, str] = {}
    for line in checksums_path.read_text(encoding="utf-8").splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            covered[(repo_root / parts[1].strip().lstrip("*")).resolve()] = parts[0]
    for path in (observations_path.resolve(), quality_path.resolve()):
        expected = covered.get(path)
        if expected is None or file_sha256(path) != expected:
            raise CatalogError("Checksum doğrulaması geçmedi")


@contextmanager
def _catalog_lock(repo_root: Path) -> Iterator[None]:
    """One publisher at a time; the OS releases the lock if the process exits."""

    state_dir = repo_root / "runtime" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    path = state_dir / "catalog_admission.lock"
    with path.open("a+b") as handle:
        handle.seek(0)
        if not handle.read(1):
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _replace_pointer(source: Path, target: Path) -> None:
    """Small seam used by the failure-injection test."""

    os.replace(source, target)


def _publish_bundle(
    repo_root: Path, files: dict[str, bytes], root_relative: Path = ACQUIRED_ROOT_RELATIVE
) -> str:
    root = repo_root / root_relative
    root.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(
        b"".join(name.encode("utf-8") + b"\0" + files[name] for name in sorted(files))
    ).hexdigest()
    target = root / digest
    manifest = {
        "schema_version": "1.1",
        "revision": digest,
        "files": {name: hashlib.sha256(content).hexdigest() for name, content in files.items()},
    }
    manifest_bytes = _json_bytes(manifest)

    if not target.exists():
        staging = Path(tempfile.mkdtemp(prefix=".acquired-", dir=root))
        try:
            for name, content in files.items():
                (staging / name).write_bytes(content)
            (staging / MANIFEST_NAME).write_bytes(manifest_bytes)
            staging.rename(target)
        except Exception:
            import shutil

            if staging.exists():
                shutil.rmtree(staging)
            raise
    else:
        for name, content in {**files, MANIFEST_NAME: manifest_bytes}.items():
            path = target / name
            if not path.is_file() or path.read_bytes() != content:
                raise CatalogError("Aynı acquired revizyon kimliğinde farklı içerik var")

    pointer = {
        "revision": digest,
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
    }
    pointer_path = root / "current.json"
    pointer_temp = root / f".current-{os.getpid()}.tmp"
    pointer_temp.write_bytes(_json_bytes(pointer))
    try:
        _replace_pointer(pointer_temp, pointer_path)
    finally:
        if pointer_temp.exists():
            pointer_temp.unlink()
    return digest


def rebind_acquired_series_snapshots(
    repo_root: Path, replacements: dict[str, str]
) -> str:
    """Atomically point existing series at verified, immutable Silver snapshots.

    Semantic registry rows and aliases are copied byte for byte. The old bundle
    remains available for rollback; only the acquired pointer changes.
    """
    if not replacements:
        raise CatalogError("Yeniden bağlanacak seri yok")
    repo_root = repo_root.resolve()
    with _catalog_lock(repo_root):
        paths = active_acquired_paths(repo_root)
        registry = _read_rows(paths.get(SERIES_REGISTRY_NAME))
        datasets = _read_rows(paths.get(DATASETS_NAME))
        bindings = _read_binding_rows(paths.get(BINDINGS_NAME))
        known = {row["series_id"] for row in registry}
        if unknown := set(replacements) - known:
            raise CatalogError(f"Acquired katalogda olmayan seri: {sorted(unknown)[0]}")
        binding_by_id = {row["series_id"]: row for row in bindings}
        dataset_by_id = {row["dataset_id"]: row for row in datasets}
        for series_id, relative in sorted(replacements.items()):
            path = (repo_root / relative).resolve()
            if not path.is_relative_to(repo_root):
                raise CatalogError(f"Silver yolu çalışma alanının dışında: {series_id}")
            _require_immutable_snapshot_quality(repo_root, path)
            _require_columns(path, ("series_id", "period_end", "value"))
            if series_id not in _filter_values(path, "series_id"):
                raise CatalogError(f"Yeni Silver'da seri yok: {series_id}")
            old_binding = binding_by_id.get(series_id)
            if old_binding is None:
                raise CatalogError(f"Serinin mevcut bağı yok: {series_id}")
            old_dataset = dataset_by_id.get(old_binding["dataset_id"])
            if old_dataset is None:
                raise CatalogError(f"Serinin mevcut veri kümesi yok: {series_id}")
            dataset_id = "evds_history_" + hashlib.sha256(relative.encode()).hexdigest()[:24]
            dataset_by_id[dataset_id] = {
                **old_dataset,
                "dataset_id": dataset_id,
                "relative_path": relative,
            }
            binding_by_id[series_id] = {
                **old_binding,
                "dataset_id": dataset_id,
                "row_filter_column": "series_id",
                "row_filter_value": series_id,
            }
        files = {
            SERIES_REGISTRY_NAME: paths[SERIES_REGISTRY_NAME].read_bytes(),
            ALIASES_NAME: paths[ALIASES_NAME].read_bytes(),
            DATASETS_NAME: _csv_bytes(DATASETS_HEADER, sorted(dataset_by_id.values(), key=lambda row: row["dataset_id"])),
            BINDINGS_NAME: _csv_bytes(BINDINGS_HEADER, sorted(binding_by_id.values(), key=lambda row: row["series_id"])),
        }
        pointer_path = repo_root / ACQUIRED_POINTER_RELATIVE
        previous_pointer = pointer_path.read_bytes()
        try:
            revision = _publish_bundle(repo_root, files)
            from ..lakehouse.binding import load_bindings

            _clear_read_caches()
            actual = load_bindings(repo_root)
            if any(actual[series_id].dataset_id != binding_by_id[series_id]["dataset_id"] for series_id in replacements):
                raise CatalogError("Yeni katalog bağları doğrulanamadı")
            return revision
        except Exception:
            rollback = pointer_path.with_name(f".rollback-{os.getpid()}.tmp")
            rollback.write_bytes(previous_pointer)
            os.replace(rollback, pointer_path)
            _clear_read_caches()
            raise


def _clear_read_caches() -> None:
    """Forget the catalog, datasets and bindings read before a pointer swap."""

    from ..lakehouse.binding import load_bindings
    from ..lakehouse.datasets import load_datasets

    load_datasets.cache_clear()
    load_catalog.cache_clear()
    load_bindings.cache_clear()


def admit_acquired_series(
    repo_root: Path,
    registration: AcquiredSeriesRegistration,
    *,
    root_relative: Path = ACQUIRED_ROOT_RELATIVE,
) -> SeriesMeta:
    """Publish one new acquired row set behind a single atomic pointer swap.

    `root_relative` is the bundle root written: the core acquired catalog by
    default. External data goes through `admit_session_series` instead, which
    passes the active session's temporary catalog root.
    """

    repo_root = repo_root.resolve()
    observations_path = repo_root / registration.observations_relative_path
    try:
        observations_path.resolve().relative_to(repo_root)
    except ValueError as exc:
        raise CatalogError("Acquired gözlem yolu repository dışında") from exc
    _require_columns(observations_path, ("period_end", "value"))
    _require_immutable_snapshot_quality(repo_root, observations_path)
    if file_sha256(observations_path) != registration.observations_sha256:
        raise CatalogError("Silver snapshot hash'i admission isteğiyle uyuşmuyor")
    if registration.row_filter_column:
        _require_columns(observations_path, (registration.row_filter_column,))
        if registration.row_filter_value not in _filter_values(
            observations_path, registration.row_filter_column
        ):
            raise CatalogError(
                f"{registration.series_id}: Silver satır filtresi hiçbir kayıt seçmiyor"
            )

    with _catalog_lock(repo_root):
        paths = active_acquired_paths(repo_root, root_relative)
        registry_rows = _read_rows(paths.get(SERIES_REGISTRY_NAME))
        dataset_rows = _read_rows(paths.get(DATASETS_NAME))
        binding_rows = _read_binding_rows(paths.get(BINDINGS_NAME))
        alias_rows = _read_rows(paths.get(ALIASES_NAME))

        acquired_ids = {row.get("series_id", "") for row in registry_rows}
        for existing in load_catalog(repo_root):
            if existing.series_id == registration.series_id and existing.series_id not in acquired_ids:
                raise CatalogError(
                    f"Seri incelenmiş katalogda zaten var: {registration.series_id}"
                )

        registry_row = {
            "series_id": registration.series_id,
            "source": registration.source,
            "official_series_code": registration.official_series_code or registration.series_id.rsplit(".", 1)[-1],
            "series_name": registration.series_name,
            "target_frequency": registration.frequency.value,
            "unit": registration.unit,
            "stock_or_flow": registration.measure_type.value,
            "cumulation": registration.cumulation.value,
            "reset_frequency": registration.reset_frequency.value,
            "requires_prior_period": str(registration.requires_prior_period).lower(),
            "aggregation_rule": registration.aggregation_rule,
            "status": registration.status.value,
            "start_date": registration.coverage_start,
            "end_date": registration.coverage_end,
            "trust": registration.trust.value,
            "source_url": registration.source_url,
            "notes": registration.notes,
        }
        current = next(
            (row for row in registry_rows if row.get("series_id") == registration.series_id),
            None,
        )
        if current is not None and current != registry_row:
            raise CatalogError(
                f"Acquired seri farklı içerikle zaten kayıtlı: {registration.series_id}"
            )
        registry_rows = [
            row for row in registry_rows if row.get("series_id") != registration.series_id
        ]
        registry_rows.append(registry_row)

        dataset_row = {
            "dataset_id": registration.dataset_id,
            "relative_path": registration.observations_relative_path,
            "kind": registration.dataset_kind,
            "period_encoding": "iso_date",
            "period_columns": "period_end",
            "period_grain": registration.frequency.value,
            "entity_column": registration.entity_column,
            "aggregate_entities": registration.aggregate_entities,
        }
        current_dataset = next(
            (row for row in dataset_rows if row.get("dataset_id") == registration.dataset_id),
            None,
        )
        if current_dataset is not None and current_dataset != dataset_row:
            raise CatalogError(
                f"Acquired dataset farklı snapshot ile zaten kayıtlı: {registration.dataset_id}"
            )
        dataset_rows = [
            row for row in dataset_rows if row.get("dataset_id") != registration.dataset_id
        ]
        dataset_rows.append(dataset_row)

        binding_row = {
            "series_id": registration.series_id,
            "dataset_id": registration.dataset_id,
            "column": "value",
            "row_filter_column": registration.row_filter_column,
            "row_filter_value": registration.row_filter_value,
            "recompute_dataset_id": "",
            "recompute_column": "",
            "notes": "Acquired immutable Silver snapshot",
        }
        current_binding = next(
            (row for row in binding_rows if row.get("series_id") == registration.series_id),
            None,
        )
        if current_binding is not None and current_binding != binding_row:
            raise CatalogError(
                f"Acquired binding farklı hedefle zaten kayıtlı: {registration.series_id}"
            )
        binding_rows = [
            row for row in binding_rows if row.get("series_id") != registration.series_id
        ]
        binding_rows.append(binding_row)

        aliases = {fold(registration.series_name), *(fold(item) for item in registration.aliases)}
        alias_rows = [
            row for row in alias_rows if row.get("series_id") != registration.series_id
        ]
        alias_rows.extend(
            {"series_id": registration.series_id, "alias": alias}
            for alias in sorted(aliases)
            if alias
        )

        files = {
            SERIES_REGISTRY_NAME: _csv_bytes(
                SERIES_HEADER, sorted(registry_rows, key=lambda row: row["series_id"])
            ),
            DATASETS_NAME: _csv_bytes(
                DATASETS_HEADER, sorted(dataset_rows, key=lambda row: row["dataset_id"])
            ),
            BINDINGS_NAME: _csv_bytes(
                BINDINGS_HEADER, sorted(binding_rows, key=lambda row: row["series_id"])
            ),
            ALIASES_NAME: _csv_bytes(
                ALIASES_HEADER,
                sorted(alias_rows, key=lambda row: (row["series_id"], row["alias"])),
            ),
        }

        pointer_path = repo_root / root_relative / "current.json"
        previous_pointer = pointer_path.read_bytes() if pointer_path.is_file() else None
        try:
            _publish_bundle(repo_root, files, root_relative)
            from ..lakehouse.binding import load_bindings
            from ..lakehouse.datasets import load_datasets

            # `load_catalog`/`load_bindings`/`load_datasets` are all
            # process-lifetime lru_caches (Phase 1.3: 64k-series `load_catalog`
            # costs ~1s uncached, worth memoising). Every one of them must be
            # cleared before the very next call re-reads it, in-process, or a
            # freshly published series stays invisible until a new process
            # starts.
            if root_relative == ACQUIRED_ROOT_RELATIVE:
                # A session layer is keyed by its own revision, so its
                # loaders refresh without dropping the costly core caches.
                load_datasets.cache_clear()
                load_catalog.cache_clear()
                load_bindings.cache_clear()
            refreshed = load_catalog(repo_root)
            datasets = load_datasets(repo_root)
            bindings = load_bindings(repo_root)
            if registration.dataset_id not in datasets or registration.series_id not in bindings:
                raise CatalogError("Acquired dataset veya binding yayından sonra görünmüyor")
            # The registry pins files on first use; pin the new one now, so a
            # missing or mis-hashed file rolls the publication back.
            datasets[registration.dataset_id]
            registered = next(
                (item for item in refreshed if item.series_id == registration.series_id), None
            )
            if registered is None:
                raise CatalogError("Acquired seri yayından sonra katalogda görünmüyor")
            return registered
        except Exception:
            rollback = pointer_path.with_name(f".rollback-{os.getpid()}.tmp")
            if previous_pointer is None:
                if pointer_path.exists():
                    pointer_path.unlink()
            else:
                rollback.write_bytes(previous_pointer)
                os.replace(rollback, pointer_path)
            from ..lakehouse.binding import load_bindings
            from ..lakehouse.datasets import load_datasets

            if root_relative == ACQUIRED_ROOT_RELATIVE:
                # A session layer is keyed by its own revision, so its
                # loaders refresh without dropping the costly core caches.
                load_datasets.cache_clear()
                load_catalog.cache_clear()
                load_bindings.cache_clear()
            raise


def admit_session_series(
    repo_root: Path, registration: AcquiredSeriesRegistration
) -> SeriesMeta:
    """Admit external data into the active session's temporary catalog only.

    Goal.md §3: data from the web, a URL or a document is never written into
    the core lakehouse. Without an active session this refuses.
    """

    from .session import SessionError, require_session

    try:
        scope = require_session(repo_root)
    except SessionError as exc:
        raise CatalogError(str(exc)) from exc
    observations = (repo_root.resolve() / registration.observations_relative_path).resolve()
    try:
        observations.relative_to(scope.root.resolve())
    except ValueError as exc:
        raise CatalogError("Oturum serisinin gözlemleri oturum alanının dışında") from exc
    return admit_acquired_series(
        repo_root, registration, root_relative=scope.catalog_relative
    )


def admit_acquired_series_batch(
    repo_root: Path, registrations: Sequence[AcquiredSeriesRegistration]
) -> tuple[SeriesMeta, ...]:
    """Publish many quality-passed Silver series with one atomic pointer swap."""

    repo_root = repo_root.resolve()
    if not registrations:
        return ()
    ids = [item.series_id for item in registrations]
    duplicate_ids = sorted({item for item in ids if ids.count(item) > 1})
    if duplicate_ids:
        raise CatalogError(
            "Acquired batch repeats series ids: " + ", ".join(duplicate_ids)
        )

    verified_snapshots: dict[Path, str] = {}
    filter_values: dict[tuple[Path, str], set[str]] = {}
    for registration in registrations:
        observations_path = repo_root / registration.observations_relative_path
        try:
            observations_path.resolve().relative_to(repo_root)
        except ValueError as exc:
            raise CatalogError("Acquired observation path is outside repository") from exc
        observed_hash = verified_snapshots.get(observations_path)
        if observed_hash is None:
            _require_columns(observations_path, ("period_end", "value"))
            _require_immutable_snapshot_quality(repo_root, observations_path)
            observed_hash = file_sha256(observations_path)
            verified_snapshots[observations_path] = observed_hash
        if observed_hash != registration.observations_sha256:
            raise CatalogError(
                f"{registration.series_id}: Silver snapshot hash does not match admission"
            )
        if registration.row_filter_column:
            key = (observations_path, registration.row_filter_column)
            if key not in filter_values:
                _require_columns(observations_path, (registration.row_filter_column,))
                filter_values[key] = _filter_values(
                    observations_path, registration.row_filter_column
                )
            if registration.row_filter_value not in filter_values[key]:
                raise CatalogError(
                    f"{registration.series_id}: Silver satır filtresi hiçbir kayıt seçmiyor"
                )

    with _catalog_lock(repo_root):
        paths = active_acquired_paths(repo_root)
        registry_rows = _read_rows(paths.get(SERIES_REGISTRY_NAME))
        dataset_rows = _read_rows(paths.get(DATASETS_NAME))
        binding_rows = _read_binding_rows(paths.get(BINDINGS_NAME))
        alias_rows = _read_rows(paths.get(ALIASES_NAME))
        acquired_ids = {row.get("series_id", "") for row in registry_rows}
        # Keyed once, so each registration is a lookup rather than a rescan of
        # every published row: a monthly backfill admits ~20k series at once.
        registry_by_id = {row.get("series_id", ""): row for row in registry_rows}
        dataset_by_id = {row.get("dataset_id", ""): row for row in dataset_rows}
        binding_by_id = {row.get("series_id", ""): row for row in binding_rows}
        aliases_by_id: dict[str, list[dict[str, str]]] = {}
        for row in alias_rows:
            aliases_by_id.setdefault(row.get("series_id", ""), []).append(row)
        static_ids = {
            item.series_id for item in load_catalog(repo_root)
            if item.series_id not in acquired_ids
        }

        for registration in registrations:
            if registration.series_id in static_ids:
                raise CatalogError(
                    f"Series already exists in reviewed catalog: {registration.series_id}"
                )
            registry_row = {
                "series_id": registration.series_id,
                "source": registration.source,
                "official_series_code": registration.official_series_code
                or registration.series_id.rsplit(".", 1)[-1],
                "series_name": registration.series_name,
                "target_frequency": registration.frequency.value,
                "unit": registration.unit,
                "stock_or_flow": registration.measure_type.value,
                "cumulation": registration.cumulation.value,
                "reset_frequency": registration.reset_frequency.value,
                "requires_prior_period": str(registration.requires_prior_period).lower(),
                "aggregation_rule": registration.aggregation_rule,
                "status": registration.status.value,
                "start_date": registration.coverage_start,
                "end_date": registration.coverage_end,
                "trust": registration.trust.value,
                "source_url": registration.source_url,
                "notes": registration.notes,
            }
            current = registry_by_id.get(registration.series_id)
            if current is not None and current != registry_row:
                # A Gold-tree publisher can enrich a previously admitted
                # series' display name/official code once the authoritative
                # Silver manifest exposes a party label.  This is a metadata
                # repair, never a snapshot repoint: all semantic, status and
                # provenance fields must still be byte-for-byte equivalent.
                # Dataset and binding checks below separately pin the same
                # physical file and hash before any row is replaced.
                semantic_columns = (
                    "source", "target_frequency", "unit", "stock_or_flow",
                    "cumulation", "reset_frequency", "requires_prior_period",
                    "aggregation_rule", "status", "start_date", "end_date",
                    "trust", "source_url", "notes",
                )
                if any(current.get(name, "") != registry_row.get(name, "") for name in semantic_columns):
                    raise CatalogError(
                        f"Acquired series already exists with different content: {registration.series_id}"
                    )
            registry_by_id[registration.series_id] = registry_row

            dataset_row = {
                "dataset_id": registration.dataset_id,
                "relative_path": registration.observations_relative_path,
                "kind": registration.dataset_kind,
                "period_encoding": "iso_date",
                "period_columns": "period_end",
                "period_grain": registration.frequency.value,
                "entity_column": registration.entity_column,
                "aggregate_entities": registration.aggregate_entities,
            }
            current_dataset = dataset_by_id.get(registration.dataset_id)
            if current_dataset is not None and current_dataset != dataset_row:
                raise CatalogError(
                    f"Acquired dataset already points elsewhere: {registration.dataset_id}"
                )
            dataset_by_id[registration.dataset_id] = dataset_row

            binding_row = {
                "series_id": registration.series_id,
                "dataset_id": registration.dataset_id,
                "column": "value",
                "row_filter_column": registration.row_filter_column,
                "row_filter_value": registration.row_filter_value,
                "recompute_dataset_id": "",
                "recompute_column": "",
                "notes": (
                    "Immutable filtered Silver snapshot"
                    if registration.row_filter_column
                    else "Immutable BDDK Silver snapshot"
                ),
            }
            current_binding = binding_by_id.get(registration.series_id)
            if current_binding is not None and current_binding != binding_row:
                # A binding note is prose, not the physical contract.  Early
                # monthly Gold admissions used a different note literal than
                # the batch publisher; preserve that immutable audit text
                # when every executable field still agrees.
                functional_columns = tuple(name for name in BINDINGS_HEADER if name != "notes")
                if any(current_binding.get(name, "") != binding_row.get(name, "") for name in functional_columns):
                    raise CatalogError(
                        f"Acquired binding already points elsewhere: {registration.series_id}"
                    )
                binding_by_id[registration.series_id] = current_binding
            else:
                binding_by_id[registration.series_id] = binding_row

            aliases = {
                fold(registration.series_name),
                *(fold(item) for item in registration.aliases),
            }
            aliases_by_id[registration.series_id] = [
                {"series_id": registration.series_id, "alias": alias}
                for alias in sorted(aliases)
                if alias
            ]

        registry_rows = list(registry_by_id.values())
        dataset_rows = list(dataset_by_id.values())
        binding_rows = list(binding_by_id.values())
        alias_rows = [row for rows in aliases_by_id.values() for row in rows]

        files = {
            SERIES_REGISTRY_NAME: _csv_bytes(
                SERIES_HEADER, sorted(registry_rows, key=lambda row: row["series_id"])
            ),
            DATASETS_NAME: _csv_bytes(
                DATASETS_HEADER, sorted(dataset_rows, key=lambda row: row["dataset_id"])
            ),
            BINDINGS_NAME: _csv_bytes(
                BINDINGS_HEADER, sorted(binding_rows, key=lambda row: row["series_id"])
            ),
            ALIASES_NAME: _csv_bytes(
                ALIASES_HEADER,
                sorted(alias_rows, key=lambda row: (row["series_id"], row["alias"])),
            ),
        }
        pointer_path = repo_root / ACQUIRED_POINTER_RELATIVE
        previous_pointer = pointer_path.read_bytes() if pointer_path.is_file() else None
        try:
            _publish_bundle(repo_root, files)
            from ..lakehouse.datasets import load_datasets
            from ..lakehouse.binding import load_bindings

            load_datasets.cache_clear()
            load_catalog.cache_clear()
            load_bindings.cache_clear()
            refreshed = {item.series_id: item for item in load_catalog(repo_root)}
            datasets = load_datasets(repo_root)
            bindings = load_bindings(repo_root)
            for registration in registrations:
                if registration.series_id not in refreshed:
                    raise CatalogError(
                        f"Series missing after batch publication: {registration.series_id}"
                    )
                if registration.dataset_id not in datasets:
                    raise CatalogError(
                        f"Dataset missing after batch publication: {registration.dataset_id}"
                    )
                # Pinned now (present, checksum, hash) so a bad file rolls back.
                datasets[registration.dataset_id]
                if registration.series_id not in bindings:
                    raise CatalogError(
                        f"Binding missing after batch publication: {registration.series_id}"
                    )
            return tuple(refreshed[item.series_id] for item in registrations)
        except Exception:
            rollback = pointer_path.with_name(f".rollback-{os.getpid()}.tmp")
            if previous_pointer is None:
                if pointer_path.exists():
                    pointer_path.unlink()
            else:
                rollback.write_bytes(previous_pointer)
                os.replace(rollback, pointer_path)
            from ..lakehouse.binding import load_bindings
            from ..lakehouse.datasets import load_datasets

            load_datasets.cache_clear()
            load_catalog.cache_clear()
            load_bindings.cache_clear()
            raise


def _stored_values_are_per_period(repo_root: Path, relative_path: str) -> bool:
    """Whether every Silver row was de-cumulated (`normalization/cumulation.py`)."""

    from ..normalization.cumulation import DECUMULATED_TRANSFORMATION_RULES
    from ..normalization.silver_io import read_table_rows

    path = repo_root / relative_path
    try:
        _, rows = read_table_rows(path)
    except (OSError, TableReadError) as exc:
        raise CatalogError(f"Acquired gözlem dosyası okunamadı: {relative_path}") from exc
    rules = {row.get("transformation_rule") for row in rows}
    return bool(rules) and rules <= DECUMULATED_TRANSFORMATION_RULES


def revise_acquired_aggregation_rules(
    repo_root: Path, rules: dict[str, str]
) -> tuple[SeriesMeta, ...]:
    """Re-declare the conversion method of already admitted series, and nothing else.

    Admission refuses a series that comes back with different content, so a
    snapshot can never be silently repointed. The conversion method is a
    reviewed declaration about how to read the same numbers, not a new
    snapshot: this changes only `aggregation_rule`, leaves the dataset,
    binding and alias rows byte-for-byte as they are, and publishes through
    the same immutable bundle and atomic pointer swap. Each new rule is checked
    against the frequency policy for the values actually stored.
    """

    from ..policy.frequency import load_frequency_policy

    repo_root = repo_root.resolve()
    if not rules:
        return ()
    policy = load_frequency_policy(repo_root)
    aliases = policy.document.legacy_aggregation_rule_aliases

    with _catalog_lock(repo_root):
        paths = active_acquired_paths(repo_root)
        if SERIES_REGISTRY_NAME not in paths:
            raise CatalogError("Acquired katalog yayımlanmamış; düzeltilecek kayıt yok")
        registry_rows = _read_rows(paths.get(SERIES_REGISTRY_NAME))
        dataset_rows = _read_rows(paths.get(DATASETS_NAME))
        by_id = {row.get("series_id", ""): row for row in registry_rows}
        dataset_by_id = {row.get("dataset_id", ""): row for row in dataset_rows}
        binding_by_series = {
            row.get("series_id", ""): row
            for row in _read_binding_rows(paths.get(BINDINGS_NAME))
        }

        unknown = sorted(set(rules) - set(by_id))
        if unknown:
            raise CatalogError("Acquired katalogda olmayan seri: " + ", ".join(unknown[:5]))

        revised: list[dict[str, str]] = []
        for row in registry_rows:
            series_id = row.get("series_id", "")
            if series_id not in rules:
                revised.append(row)
                continue
            rule = rules[series_id].strip()
            if rule not in aliases:
                raise CatalogError(f"{series_id}: aggregation_rule taninmiyor: {rule!r}")
            method = aliases[rule]
            if method is not None:
                measure_type = MeasureType(row.get("stock_or_flow", ""))
                cumulation = CumulationType(row.get("cumulation") or CumulationType.NONE.value)
                if cumulation is not CumulationType.NONE:
                    binding = binding_by_series.get(series_id) or {}
                    dataset = dataset_by_id.get(binding.get("dataset_id", "")) or {}
                    if _stored_values_are_per_period(repo_root, dataset.get("relative_path", "")):
                        cumulation = CumulationType.NONE
                allowed = policy.allowed_methods(measure_type, cumulation)
                if method not in allowed:
                    raise CatalogError(
                        f"{series_id}: {rule!r} {measure_type.value}/{cumulation.value} "
                        "için onaylı bir dönüşüm yöntemi değil"
                    )
            revised.append({**row, "aggregation_rule": rule})

        files = {
            name: paths[name].read_bytes()
            for name in (DATASETS_NAME, BINDINGS_NAME, ALIASES_NAME)
            if name in paths
        }
        files[SERIES_REGISTRY_NAME] = _csv_bytes(
            SERIES_HEADER, sorted(revised, key=lambda row: row["series_id"])
        )
        pointer_path = repo_root / ACQUIRED_POINTER_RELATIVE
        previous_pointer = pointer_path.read_bytes()
        try:
            _publish_bundle(repo_root, files)
            load_catalog.cache_clear()
            refreshed = {item.series_id: item for item in load_catalog(repo_root)}
            for series_id, rule in rules.items():
                if refreshed[series_id].aggregation_rule != rule.strip():
                    raise CatalogError(f"{series_id}: düzeltme yayından sonra görünmüyor")
            return tuple(refreshed[series_id] for series_id in sorted(rules))
        except Exception:
            rollback = pointer_path.with_name(f".rollback-{os.getpid()}.tmp")
            rollback.write_bytes(previous_pointer)
            os.replace(rollback, pointer_path)
            load_catalog.cache_clear()
            raise


def promote_acquired_series_semantics(
    repo_root: Path, revisions: dict[str, AcquiredSemanticRevision]
) -> tuple[SeriesMeta, ...]:
    """Atomically promote reviewed native-only rows without moving their data."""

    from ..policy.frequency import load_frequency_policy

    repo_root = repo_root.resolve()
    if not revisions:
        return ()
    policy = load_frequency_policy(repo_root)
    aliases = policy.document.legacy_aggregation_rule_aliases

    with _catalog_lock(repo_root):
        paths = active_acquired_paths(repo_root)
        if SERIES_REGISTRY_NAME not in paths:
            raise CatalogError("Acquired katalog yayımlanmamış; terfi edilecek kayıt yok")
        registry_rows = _read_rows(paths.get(SERIES_REGISTRY_NAME))
        by_id = {row.get("series_id", ""): row for row in registry_rows}
        unknown = sorted(set(revisions) - set(by_id))
        if unknown:
            raise CatalogError("Acquired katalogda olmayan seri: " + ", ".join(unknown[:5]))

        revised: list[dict[str, str]] = []
        for row in registry_rows:
            series_id = row.get("series_id", "")
            decision = revisions.get(series_id)
            if decision is None:
                revised.append(row)
                continue
            rule = decision.aggregation_rule.strip()
            if row.get("status") == CatalogStatus.READY.value:
                already_applied = (
                    row.get("stock_or_flow") == decision.measure_type.value
                    and row.get("cumulation") == decision.cumulation.value
                    and row.get("reset_frequency") == decision.reset_frequency.value
                    and row.get("requires_prior_period")
                    == str(decision.requires_prior_period).lower()
                    and row.get("aggregation_rule") == rule
                    and (decision.unit is None or row.get("unit") == decision.unit)
                    and f"semantic_review={decision.review_id}" in row.get("notes", "")
                )
                if already_applied:
                    revised.append(row)
                    continue
                raise CatalogError(
                    f"{series_id}: ready seri farklı semantik kararla değiştirilemez"
                )
            if row.get("status") != CatalogStatus.NATIVE_ONLY.value:
                raise CatalogError(f"{series_id}: yalnız native_only seri semantik terfi alabilir")
            if rule not in aliases:
                raise CatalogError(f"{series_id}: aggregation_rule taninmiyor: {rule!r}")
            method = aliases[rule]
            if method is not None:
                allowed = policy.allowed_methods(decision.measure_type, decision.cumulation)
                if method not in allowed:
                    raise CatalogError(
                        f"{series_id}: {rule!r} {decision.measure_type.value}/"
                        f"{decision.cumulation.value} için onaylı değil"
                    )
            old_notes = row.get("notes", "").strip()
            review_note = (
                f"semantic_review={decision.review_id}; reviewer={decision.reviewer.strip()}; "
                f"evidence={decision.evidence_url}"
            )
            revised.append(
                {
                    **row,
                    "stock_or_flow": decision.measure_type.value,
                    "cumulation": decision.cumulation.value,
                    "reset_frequency": decision.reset_frequency.value,
                    "requires_prior_period": str(decision.requires_prior_period).lower(),
                    "aggregation_rule": rule,
                    "unit": decision.unit if decision.unit is not None else row.get("unit", ""),
                    "status": CatalogStatus.READY.value,
                    "notes": f"{old_notes}; {review_note}" if old_notes else review_note,
                }
            )

        files = {
            name: paths[name].read_bytes()
            for name in (DATASETS_NAME, BINDINGS_NAME, ALIASES_NAME)
            if name in paths
        }
        files[SERIES_REGISTRY_NAME] = _csv_bytes(
            SERIES_HEADER, sorted(revised, key=lambda row: row["series_id"])
        )
        pointer_path = repo_root / ACQUIRED_POINTER_RELATIVE
        previous_pointer = pointer_path.read_bytes()
        try:
            _publish_bundle(repo_root, files)
            _clear_read_caches()
            refreshed = {item.series_id: item for item in load_catalog(repo_root)}
            for series_id, decision in revisions.items():
                item = refreshed[series_id]
                if (
                    item.status is not CatalogStatus.READY
                    or item.measure_type is not decision.measure_type
                    or item.aggregation_rule != decision.aggregation_rule.strip()
                    or (decision.unit is not None and item.unit != decision.unit)
                ):
                    raise CatalogError(f"{series_id}: semantik terfi yayından sonra görünmüyor")
            return tuple(refreshed[series_id] for series_id in sorted(revisions))
        except Exception:
            rollback = pointer_path.with_name(f".rollback-{os.getpid()}.tmp")
            rollback.write_bytes(previous_pointer)
            os.replace(rollback, pointer_path)
            _clear_read_caches()
            raise


def rebind_acquired_series_to_gold(
    repo_root: Path, gold_observations: Mapping[str, str]
) -> tuple[SeriesMeta, ...]:
    """Atomically point acquired series at verified immutable Gold snapshots.

    This changes only physical dataset paths and binding notes.  Semantic
    registrations, aliases and aggregation rules stay byte-identical, and an
    incomplete or mismatched Gold snapshot cannot become visible.
    """

    repo_root = repo_root.resolve()
    if not gold_observations:
        return ()
    with _catalog_lock(repo_root):
        paths = active_acquired_paths(repo_root)
        if not all(name in paths for name in (SERIES_REGISTRY_NAME, DATASETS_NAME, BINDINGS_NAME, ALIASES_NAME)):
            raise CatalogError("Acquired katalog eksik; Gold'a bağlanamaz")
        registry_rows = _read_rows(paths[SERIES_REGISTRY_NAME])
        dataset_rows = _read_rows(paths[DATASETS_NAME])
        binding_rows = _read_rows(paths[BINDINGS_NAME])
        registry_by_id = {row.get("series_id", ""): row for row in registry_rows}
        dataset_by_id = {row.get("dataset_id", ""): row for row in dataset_rows}
        binding_by_id = {row.get("series_id", ""): row for row in binding_rows}
        unknown = sorted(set(gold_observations) - set(registry_by_id))
        if unknown:
            raise CatalogError("Acquired katalogda olmayan seri: " + ", ".join(unknown[:5]))

        for series_id, relative_path in gold_observations.items():
            target = (repo_root / relative_path).resolve()
            try:
                target.relative_to(repo_root)
            except ValueError as exc:
                raise CatalogError(f"{series_id}: Gold yolu repository dışında") from exc
            manifest_path = target.parent / "gold_manifest.json"
            quality_path = target.parent / "quality.json"
            if not manifest_path.is_file() or not quality_path.is_file():
                raise CatalogError(f"{series_id}: Gold manifesti veya kalite kaydı yok")
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                quality = json.loads(quality_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise CatalogError(f"{series_id}: Gold kayıtları okunamıyor") from exc
            # A datagroup/weekly Gold file holds many series and names them in
            # `series_ids`; such a file is only safe to bind through a row filter.
            listed = manifest.get("series_ids")
            shared = manifest.get("series_id") != series_id
            if manifest.get("layer") != "gold" or (
                shared and not (isinstance(listed, list) and series_id in listed)
            ):
                raise CatalogError(f"{series_id}: Gold manifesti seriyle uyuşmuyor")
            if quality.get("status") not in {"pass", "ok"}:
                raise CatalogError(f"{series_id}: Gold kalite kapısını geçmedi")
            gold = manifest.get("gold") or {}
            if (
                not target.is_file()
                or file_sha256(target) != gold.get("observations_sha256")
                or file_sha256(quality_path) != gold.get("quality_sha256")
            ):
                raise CatalogError(f"{series_id}: Gold checksum doğrulaması geçmedi")
            _require_columns(target, ("period_end", "value"))
            binding = binding_by_id.get(series_id)
            if binding is None or binding.get("dataset_id", "") not in dataset_by_id:
                raise CatalogError(f"{series_id}: mevcut dataset veya binding yok")
            if shared and (
                binding.get("row_filter_column") != "series_id"
                or binding.get("row_filter_value") != series_id
            ):
                raise CatalogError(
                    f"{series_id}: çok serili Gold dosyasına satır filtresi olmadan bağlanamaz"
                )

        for series_id, relative_path in gold_observations.items():
            binding = binding_by_id[series_id]
            dataset_id = binding["dataset_id"]
            dataset_by_id[dataset_id] = {
                **dataset_by_id[dataset_id],
                "relative_path": relative_path,
            }
            binding_by_id[series_id] = {
                **binding,
                "notes": "Immutable quality-gated Gold snapshot",
            }

        files = {
            SERIES_REGISTRY_NAME: _csv_bytes(SERIES_HEADER, sorted(registry_rows, key=lambda row: row["series_id"])),
            DATASETS_NAME: _csv_bytes(DATASETS_HEADER, sorted(dataset_by_id.values(), key=lambda row: row["dataset_id"])),
            BINDINGS_NAME: _csv_bytes(BINDINGS_HEADER, sorted(binding_by_id.values(), key=lambda row: row["series_id"])),
            ALIASES_NAME: paths[ALIASES_NAME].read_bytes(),
        }
        pointer_path = repo_root / ACQUIRED_POINTER_RELATIVE
        previous_pointer = pointer_path.read_bytes()
        try:
            _publish_bundle(repo_root, files)
            from ..lakehouse.datasets import load_datasets
            from ..lakehouse.binding import load_bindings

            load_datasets.cache_clear()
            load_catalog.cache_clear()
            load_bindings.cache_clear()
            refreshed = {item.series_id: item for item in load_catalog(repo_root)}
            datasets = load_datasets(repo_root)
            bindings = load_bindings(repo_root)
            for series_id, relative_path in gold_observations.items():
                dataset_id = bindings[series_id].dataset_id
                if series_id not in refreshed or datasets[dataset_id].relative_path != relative_path:
                    raise CatalogError(f"{series_id}: Gold binding yayından sonra görünmüyor")
            return tuple(refreshed[series_id] for series_id in sorted(gold_observations))
        except Exception:
            rollback = pointer_path.with_name(f".rollback-{os.getpid()}.tmp")
            rollback.write_bytes(previous_pointer)
            os.replace(rollback, pointer_path)
            from ..lakehouse.binding import load_bindings
            from ..lakehouse.datasets import load_datasets

            load_datasets.cache_clear()
            load_catalog.cache_clear()
            load_bindings.cache_clear()
            raise


def prune_acquired_revisions(repo_root: Path, *, keep: int = 2) -> tuple[str, ...]:
    """Delete superseded acquired bundle revisions, keeping the current one.

    Every admission publish writes a full immutable bundle directory under
    `data/catalog/acquired/<revision>/` and only swaps the `current.json`
    pointer -- old revisions are never deleted by the writers themselves, by
    design (`_publish_bundle`'s docstring: a snapshot can never be silently
    repointed). At admission scale that is a real disk cost: chunked
    admission of tens of thousands of series across many batches leaves one
    superseded revision per batch. This is the explicit, separate cleanup
    step -- never run implicitly by a publish.

    Keeps the revision `current.json` points at (whatever it is, even if not
    among the `keep` most recently modified) plus the `keep` most recently
    modified other revision directories; deletes the rest. Returns the
    deleted revision ids, sorted.
    """

    repo_root = repo_root.resolve()
    if keep < 0:
        raise CatalogError("keep negatif olamaz")
    root = repo_root / ACQUIRED_ROOT_RELATIVE
    if not root.is_dir():
        return ()

    with _catalog_lock(repo_root):
        pointer_path = repo_root / ACQUIRED_POINTER_RELATIVE
        current_revision = None
        if pointer_path.is_file():
            try:
                current_revision = str(
                    json.loads(pointer_path.read_text(encoding="utf-8"))["revision"]
                )
            except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
                raise CatalogError("Acquired katalog işaretçisi okunamadı") from exc

        revisions = [
            entry for entry in root.iterdir()
            if entry.is_dir() and re.fullmatch(r"[0-9a-f]{64}", entry.name)
        ]
        others = sorted(
            (entry for entry in revisions if entry.name != current_revision),
            key=lambda entry: entry.stat().st_mtime,
            reverse=True,
        )
        to_delete = others[keep:]

        deleted: list[str] = []
        for entry in to_delete:
            shutil.rmtree(entry)
            deleted.append(entry.name)
        return tuple(sorted(deleted))
