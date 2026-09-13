"""Shared, dependency-free primitives for immutable raw ingestion."""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SAFE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")


@dataclass(frozen=True)
class StoredResponse:
    ingest_id: str
    raw_path: Path
    manifest_path: Path
    sha256: str
    size_bytes: int


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_ingest_id(now: datetime | None = None) -> str:
    current = now or utc_now()
    return f"{current:%Y%m%dT%H%M%SZ}_{uuid.uuid4().hex[:8]}"


def require_safe_id(value: str, field: str) -> str:
    if not SAFE_ID_RE.fullmatch(value):
        raise ValueError(f"{field} güvenli bir kimlik değil: {value!r}")
    return value


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def write_raw_and_manifest(
    *,
    repo_root: Path,
    source: str,
    family: str | None,
    dataset_id: str,
    content: bytes,
    extension: str,
    request_record: dict[str, Any],
    response_record: dict[str, Any],
    started_at: datetime,
    ingest_id: str | None = None,
) -> StoredResponse:
    """Write exact response bytes and a secret-free manifest.

    Raw content is never overwritten. A collision is treated as an error rather
    than silently mutating a previous ingestion run.
    """

    source = require_safe_id(source, "source")
    dataset_id = require_safe_id(dataset_id, "dataset_id")
    if family is not None:
        family = require_safe_id(family, "family")
    if not re.fullmatch(r"\.[a-z0-9]{1,10}", extension):
        raise ValueError(f"Geçersiz dosya uzantısı: {extension!r}")

    run_id = ingest_id or new_ingest_id()
    require_safe_id(run_id.lower(), "ingest_id")
    data_root = repo_root.resolve() / "data"
    raw_root = data_root / "raw" / source
    if family:
        raw_root = raw_root / family
    run_dir = raw_root / run_id
    raw_path = run_dir / f"part-0001{extension}"
    manifest_path = data_root / "manifests" / "ingestion" / f"{run_id}.json"
    if raw_path.exists() or manifest_path.exists():
        raise FileExistsError(f"ingest_id zaten var: {run_id}")

    digest = sha256_bytes(content)
    completed_at = utc_now()
    relative_raw = raw_path.relative_to(repo_root.resolve()).as_posix()
    manifest = {
        "schema_version": "1.0",
        "ingest_id": run_id,
        "status": "complete",
        "source": source,
        "family": family,
        "dataset_id": dataset_id,
        "started_at_utc": started_at.isoformat(),
        "completed_at_utc": completed_at.isoformat(),
        "request": request_record,
        "response": {
            **response_record,
            "size_bytes": len(content),
            "sha256": digest,
        },
        "files": [
            {
                "role": "raw_response",
                "path": relative_raw,
                "size_bytes": len(content),
                "sha256": digest,
            }
        ],
    }

    run_dir.mkdir(parents=True, exist_ok=False)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_bytes(content)
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + os.linesep,
        encoding="utf-8",
    )
    return StoredResponse(run_id, raw_path, manifest_path, digest, len(content))

