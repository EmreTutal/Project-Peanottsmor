"""Atomically admit an immutable Silver series into the acquired catalog."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Sequence

from pydantic import BaseModel, ConfigDict

from ..contracts import CatalogStatus, Frequency, MeasureType, SeriesMeta, TrustLevel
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
    "recompute_dataset_id",
    "recompute_column",
    "notes",
)
ALIASES_HEADER = ("series_id", "alias")


class AcquiredSeriesRegistration(BaseModel):
    """The semantic and physical row published by one promotion."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_id: str
    dataset_id: str
    series_name: str
    unit: str
    measure_type: MeasureType
    frequency: Frequency = Frequency.MONTHLY
    coverage_start: str
    coverage_end: str
    observations_relative_path: str
    source_url: str
    observations_sha256: str
    aliases: tuple[str, ...] = ()


def _read_rows(path: Path | None) -> list[dict[str, str]]:
    if path is None or not path.is_file():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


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
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        header = tuple(next(csv.reader(handle), ()))
    missing = [name for name in required if name not in header]
    if missing:
        raise CatalogError(
            "Acquired gözlem dosyasında beklenen sütunlar yok: " + ", ".join(missing)
        )


def _require_silver_quality(repo_root: Path, observations_path: Path) -> None:
    directory = observations_path.parent
    quality_path = directory / "quality.json"
    checksums_path = directory / "CHECKSUMS.sha256"
    if not quality_path.is_file() or not checksums_path.is_file():
        raise CatalogError("Silver kalite raporu veya checksum manifesti yok")
    try:
        quality = json.loads(quality_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CatalogError("Silver kalite raporu okunamadı") from exc
    if quality.get("status") not in {"pass", "ok"}:
        raise CatalogError("Silver kalite kapısını geçmedi; kataloga alınamaz")

    covered: dict[Path, str] = {}
    for line in checksums_path.read_text(encoding="utf-8").splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            covered[(repo_root / parts[1].strip().lstrip("*")).resolve()] = parts[0]
    for path in (observations_path.resolve(), quality_path.resolve()):
        expected = covered.get(path)
        if expected is None or file_sha256(path) != expected:
            raise CatalogError("Silver checksum doğrulaması geçmedi")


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


def _publish_bundle(repo_root: Path, files: dict[str, bytes]) -> str:
    root = repo_root / ACQUIRED_ROOT_RELATIVE
    root.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(
        b"".join(name.encode("utf-8") + b"\0" + files[name] for name in sorted(files))
    ).hexdigest()
    target = root / digest
    manifest = {
        "schema_version": "1.0",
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
    pointer_path = repo_root / ACQUIRED_POINTER_RELATIVE
    pointer_temp = root / f".current-{os.getpid()}.tmp"
    pointer_temp.write_bytes(_json_bytes(pointer))
    try:
        _replace_pointer(pointer_temp, pointer_path)
    finally:
        if pointer_temp.exists():
            pointer_temp.unlink()
    return digest


def admit_acquired_series(
    repo_root: Path, registration: AcquiredSeriesRegistration
) -> SeriesMeta:
    """Publish one new acquired row set behind a single atomic pointer swap."""

    repo_root = repo_root.resolve()
    observations_path = repo_root / registration.observations_relative_path
    try:
        observations_path.resolve().relative_to(repo_root)
    except ValueError as exc:
        raise CatalogError("Acquired gözlem yolu repository dışında") from exc
    _require_columns(observations_path, ("period_end", "value"))
    _require_silver_quality(repo_root, observations_path)
    if file_sha256(observations_path) != registration.observations_sha256:
        raise CatalogError("Silver snapshot hash'i admission isteğiyle uyuşmuyor")

    with _catalog_lock(repo_root):
        paths = active_acquired_paths(repo_root)
        registry_rows = _read_rows(paths.get(SERIES_REGISTRY_NAME))
        dataset_rows = _read_rows(paths.get(DATASETS_NAME))
        binding_rows = _read_rows(paths.get(BINDINGS_NAME))
        alias_rows = _read_rows(paths.get(ALIASES_NAME))

        acquired_ids = {row.get("series_id", "") for row in registry_rows}
        for existing in load_catalog(repo_root):
            if existing.series_id == registration.series_id and existing.series_id not in acquired_ids:
                raise CatalogError(
                    f"Seri incelenmiş katalogda zaten var: {registration.series_id}"
                )

        registry_row = {
            "series_id": registration.series_id,
            "source": "web",
            "official_series_code": registration.series_id.rsplit(".", 1)[-1],
            "series_name": registration.series_name,
            "target_frequency": registration.frequency.value,
            "unit": registration.unit,
            "stock_or_flow": registration.measure_type.value,
            "aggregation_rule": "as_is_monthly",
            "status": CatalogStatus.READY.value,
            "start_date": registration.coverage_start,
            "end_date": registration.coverage_end,
            "trust": TrustLevel.INFERRED.value,
            "source_url": registration.source_url,
            "notes": "Kullanıcının onayladığı dış kaynaktan edinildi",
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
            "kind": "series",
            "period_encoding": "iso_date",
            "period_columns": "period_end",
            "period_grain": registration.frequency.value,
            "entity_column": "",
            "aggregate_entities": "",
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

        pointer_path = repo_root / ACQUIRED_POINTER_RELATIVE
        previous_pointer = pointer_path.read_bytes() if pointer_path.is_file() else None
        try:
            _publish_bundle(repo_root, files)
            from ..lakehouse.datasets import load_datasets

            load_datasets.cache_clear()
            refreshed = load_catalog(repo_root)
            datasets = load_datasets(repo_root)
            from ..lakehouse.binding import load_bindings

            bindings = load_bindings(repo_root)
            if registration.dataset_id not in datasets or registration.series_id not in bindings:
                raise CatalogError("Acquired dataset veya binding yayından sonra görünmüyor")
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
            from ..lakehouse.datasets import load_datasets

            load_datasets.cache_clear()
            raise
