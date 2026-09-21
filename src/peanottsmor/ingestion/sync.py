"""Small, restart-safe chunk planning for immutable source ingestion.

Each chunk remains an independent Bronze ingestion: a process interruption can
never make an incomplete response look ready.  A retry discovers completed
chunk keys from their manifests and schedules only the missing chunks.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Iterator, TypeVar


T = TypeVar("T")


@dataclass(frozen=True)
class MonthChunk:
    """An inclusive calendar-month source request."""

    key: str
    start_year: int
    start_month: int
    end_year: int
    end_month: int


@dataclass(frozen=True)
class DateChunk:
    """An inclusive ISO-date source request."""

    key: str
    start: date
    end: date


def iter_month_chunks(
    start_year: int,
    start_month: int,
    end_year: int,
    end_month: int,
    *,
    months_per_chunk: int,
) -> Iterator[MonthChunk]:
    """Yield contiguous, non-overlapping month chunks in source order."""

    if months_per_chunk < 1:
        raise ValueError("months_per_chunk en az 1 olmalıdır")
    start_index = start_year * 12 + start_month - 1
    end_index = end_year * 12 + end_month - 1
    if start_index > end_index:
        raise ValueError("Başlangıç ayı bitiş ayından sonra olamaz")
    for index in range(start_index, end_index + 1, months_per_chunk):
        final = min(index + months_per_chunk - 1, end_index)
        sy, sm0 = divmod(index, 12)
        ey, em0 = divmod(final, 12)
        sm, em = sm0 + 1, em0 + 1
        yield MonthChunk(
            key=f"{sy:04d}-{sm:02d}_{ey:04d}-{em:02d}",
            start_year=sy,
            start_month=sm,
            end_year=ey,
            end_month=em,
        )


def iter_date_chunks(start: date, end: date, *, days_per_chunk: int) -> Iterator[DateChunk]:
    """Yield contiguous, inclusive date chunks without inventing observations."""

    if days_per_chunk < 1:
        raise ValueError("days_per_chunk en az 1 olmalıdır")
    if start > end:
        raise ValueError("Başlangıç tarihi bitiş tarihinden sonra olamaz")
    current = start
    while current <= end:
        final = min(current + timedelta(days=days_per_chunk - 1), end)
        yield DateChunk(key=f"{current.isoformat()}_{final.isoformat()}", start=current, end=final)
        current = final + timedelta(days=1)


def completed_chunk_keys(
    repo_root: Path,
    *,
    source: str,
    family: str | None,
    dataset_id: str,
) -> set[str]:
    """Read only completed, matching chunk manifests; incomplete runs do not count."""

    manifests = repo_root.resolve() / "data" / "manifests" / "ingestion"
    if not manifests.is_dir():
        return set()
    completed: set[str] = set()
    for path in manifests.glob("*.json"):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if (
            manifest.get("status") != "complete"
            or manifest.get("source") != source
            or manifest.get("family") != family
            or manifest.get("dataset_id") != dataset_id
        ):
            continue
        request = manifest.get("request")
        parameters = request.get("parameters") if isinstance(request, dict) else None
        chunk_key = parameters.get("chunk_key") if isinstance(parameters, dict) else None
        if isinstance(chunk_key, str):
            completed.add(chunk_key)
    return completed


def pending_chunks(chunks: Iterator[T] | list[T], completed: set[str]) -> list[T]:
    """Keep a source-order list of chunks whose manifest is not complete yet."""

    return [chunk for chunk in chunks if getattr(chunk, "key") not in completed]
