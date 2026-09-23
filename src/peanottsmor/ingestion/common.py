"""Shared, dependency-free primitives for immutable raw ingestion."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, TypeVar


SAFE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")

T = TypeVar("T")


def repo_root_type(value: str) -> Path:
    """argparse `type=` for `--repo-root`.

    argparse only applies `type=` to a value actually given on the command
    line, never to a non-string `default` -- so this alone does not protect
    a bare `default=Path.cwd()`. Pair it with `default_repo_root()` so an
    unqualified run of an ingestion CLI never writes the medallion tree into
    whatever directory the caller happened to be standing in.
    """

    root = Path(value).resolve()
    if not (root / "config").is_dir() or not (root / "data").is_dir():
        raise argparse.ArgumentTypeError("Repo kökü config ve data içermelidir")
    return root


def default_repo_root(module_file: str) -> Path:
    """The repo root anchored to one module's own path, not the caller's cwd.

    Every `ingestion/*.py` CLI lives at `src/peanottsmor/ingestion/<file>.py`,
    three directories under the repo root -- the same depth
    `config/settings.py`'s `Settings` default already uses.
    """

    return Path(module_file).resolve().parents[3]


class RateLimiter:
    """Space calls evenly across threads so a bulk run stays polite to a source."""

    def __init__(self, calls_per_minute: int) -> None:
        if calls_per_minute < 1:
            raise ValueError("calls_per_minute pozitif olmalı")
        self._interval = 60.0 / calls_per_minute
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = max(0.0, self._next - now)
            self._next = max(now, self._next) + self._interval
        if delay:
            time.sleep(delay)


def call_with_retries(
    call: Callable[[], T],
    *,
    attempts: int = 3,
    backoff_seconds: float = 2.0,
    limiter: RateLimiter | None = None,
    retry_on: tuple[type[BaseException], ...] = (OSError, TimeoutError),
) -> T:
    """Run a network call, retrying transient failures with linear backoff.

    Only `retry_on` errors are retried; a bad response (`ValueError` from a
    validator) fails at once, because asking again will not change it.
    """

    for attempt in range(attempts):
        if limiter is not None:
            limiter.wait()
        try:
            return call()
        except retry_on as exc:
            # An existing ingest id is a state conflict, not a flaky network.
            if isinstance(exc, FileExistsError) or attempt + 1 == attempts:
                raise
            time.sleep(backoff_seconds * (attempt + 1))
    raise AssertionError("unreachable")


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
    data_root: Path | None = None,
) -> StoredResponse:
    """Write exact response bytes and a secret-free manifest.

    Raw content is never overwritten. A collision is treated as an error rather
    than silently mutating a previous ingestion run. `data_root` defaults to the
    core `data/`; session-scoped external data passes its session's own root.
    """

    source = require_safe_id(source, "source")
    dataset_id = require_safe_id(dataset_id, "dataset_id")
    if family is not None:
        family = require_safe_id(family, "family")
    if not re.fullmatch(r"\.[a-z0-9]{1,10}", extension):
        raise ValueError(f"Geçersiz dosya uzantısı: {extension!r}")

    run_id = ingest_id or new_ingest_id()
    require_safe_id(run_id.lower(), "ingest_id")
    data_root = (data_root or repo_root.resolve() / "data").resolve()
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

