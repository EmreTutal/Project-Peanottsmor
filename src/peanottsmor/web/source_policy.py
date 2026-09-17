"""Classify URLs against the frozen reviewed-official source registry.

Official-ness is a host/path fact in ``config/web/source_policy.v1.json``.
A page title, snippet, or model judgment cannot promote a URL.
Ranking (``official_only`` / ``official_first`` / ``open_web``) is applied
after search, still from host/path — never from title or snippet.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from ..contracts import SearchCandidate
from .errors import WebError

SOURCE_CLASS = Literal["reviewed_official", "official_unreviewed", "open_web"]
SOURCE_POLICY_MODES = frozenset({"official_only", "official_first", "open_web"})
DEFAULT_POLICY_RELATIVE = Path("config") / "web" / "source_policy.v1.json"
_REPO_ROOT = Path(__file__).resolve().parents[3]


class SourcePolicyRecord(BaseModel):
    """One reviewed host, optionally narrowed by path prefix."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: str = Field(min_length=1, max_length=100)
    institution_id: str = Field(min_length=1, max_length=100)
    policy_id: str = Field(min_length=1, max_length=200)
    source_class: SOURCE_CLASS
    host: str = Field(min_length=1, max_length=253)
    path_prefixes: tuple[str, ...] = ()
    notes: str | None = None

    @field_validator("host")
    @classmethod
    def host_is_hostname(cls, value: str) -> str:
        stripped = value.strip().casefold().rstrip(".")
        if stripped.startswith("www."):
            stripped = stripped[4:]
        if not stripped or "/" in stripped or ":" in stripped or "@" in stripped:
            raise ValueError("host must be a bare hostname")
        return stripped

    @field_validator("path_prefixes")
    @classmethod
    def prefixes_are_absolute(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for prefix in value:
            if not prefix.startswith("/"):
                raise ValueError("path prefix must start with /")
        return value


class SourcePolicyDocument(BaseModel):
    """Versioned v1 registry used both to classify URLs and to rank candidates."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str
    policy_id: str
    policy_version: str
    allowed_modes: tuple[str, ...]
    default_mode: Literal["official_only", "official_first", "open_web"]
    records: tuple[SourcePolicyRecord, ...]

    @field_validator("allowed_modes")
    @classmethod
    def modes_are_the_closed_set(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if frozenset(value) != SOURCE_POLICY_MODES:
            raise ValueError("allowed_modes must be official_only, official_first, open_web")
        if len(value) != len(SOURCE_POLICY_MODES):
            raise ValueError("allowed_modes must list each mode once")
        return value


def default_policy_path() -> Path:
    configured = os.environ.get("WEB_SOURCE_POLICY_PATH", "").strip()
    if not configured:
        return _REPO_ROOT / DEFAULT_POLICY_RELATIVE
    path = Path(configured)
    return path if path.is_absolute() else _REPO_ROOT / path


@lru_cache(maxsize=8)
def _load_cached(path: str) -> SourcePolicyDocument:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        return SourcePolicyDocument.model_validate(payload)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise WebError(
            "source_policy_unresolved",
            "Web kaynak politikası okunamadı veya geçersiz",
        ) from exc


def load_source_policy(path: Path | None = None) -> SourcePolicyDocument:
    """Load and validate the frozen v1 registry."""

    return _load_cached(str((path or default_policy_path()).resolve()))


def canonical_host(host: str) -> str:
    """Strip a leading www. so www.bddk.org.tr and bddk.org.tr are the same host."""

    lowered = host.strip().casefold().rstrip(".")
    return lowered[4:] if lowered.startswith("www.") else lowered


def _path_matches(path: str, prefix: str) -> bool:
    if path == prefix:
        return True
    trimmed = prefix.rstrip("/")
    return path == trimmed or path.startswith(trimmed + "/")


def match_source_record(
    url: str,
    *,
    policy: SourcePolicyDocument | None = None,
) -> SourcePolicyRecord | None:
    """Return the most specific registry record for ``url``, or None."""

    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    host = canonical_host(parsed.hostname)
    path = parsed.path or "/"
    if not path.startswith("/"):
        path = "/" + path
    document = policy or load_source_policy()
    host_records = [record for record in document.records if record.host == host]
    if not host_records:
        return None
    specific: list[tuple[int, SourcePolicyRecord]] = []
    general: list[SourcePolicyRecord] = []
    for record in host_records:
        if not record.path_prefixes:
            general.append(record)
            continue
        matched = [
            len(prefix) for prefix in record.path_prefixes if _path_matches(path, prefix)
        ]
        if matched:
            specific.append((max(matched), record))
    if specific:
        specific.sort(key=lambda item: item[0], reverse=True)
        return specific[0][1]
    if general:
        return general[0]
    return None


def classify_url(
    url: str,
    *,
    title: str | None = None,
    policy: SourcePolicyDocument | None = None,
) -> str:
    """Return the source class for ``url``.

    ``title`` is accepted so callers cannot promote a host by heading: it is
    ignored. Unlisted hosts are ``open_web``.
    """

    del title
    record = match_source_record(url, policy=policy)
    if record is None:
        return "open_web"
    return record.source_class


def is_reviewed_official(
    url: str,
    *,
    title: str | None = None,
    policy: SourcePolicyDocument | None = None,
) -> bool:
    return classify_url(url, title=title, policy=policy) == "reviewed_official"


def apply_source_policy(
    candidates: Sequence[SearchCandidate],
    mode: Literal["official_only", "official_first", "open_web"],
) -> tuple[SearchCandidate, ...]:
    """Filter/order search hits. Official-ness is re-read from the URL registry.

    ``official_only`` keeps ``reviewed_official`` hosts; if none remain, raises
    ``source_policy_unresolved``. ``official_first`` is a stable partition:
    reviewed official first, others behind, ``source_class`` unchanged except
    to match the registry. ``open_web`` preserves provider order. Ranks are
    reassigned 1-based after the policy so official_first ranks 1..k are
    official. ``candidate_id`` is not recomputed (it keys off URL, not rank).
    """

    aligned = tuple(_align_source_class(candidate) for candidate in candidates)
    if mode == "official_only":
        kept = tuple(
            candidate
            for candidate in aligned
            if candidate.source_class == "reviewed_official"
        )
        if not kept:
            raise WebError(
                "source_policy_unresolved",
                "Kaynak politikası onaylı resmî aday bırakmadı",
            )
        return _reassign_ranks(kept)
    if mode == "official_first":
        official = [
            candidate
            for candidate in aligned
            if candidate.source_class == "reviewed_official"
        ]
        others = [
            candidate
            for candidate in aligned
            if candidate.source_class != "reviewed_official"
        ]
        return _reassign_ranks((*official, *others))
    if mode == "open_web":
        return _reassign_ranks(aligned)
    raise WebError("source_policy_unresolved", "Kaynak politikası tanınmıyor")


def _align_source_class(candidate: SearchCandidate) -> SearchCandidate:
    actual = classify_url(str(candidate.url), title=candidate.title)
    if actual == candidate.source_class:
        return candidate
    return candidate.model_copy(update={"source_class": actual})


def _reassign_ranks(candidates: Sequence[SearchCandidate]) -> tuple[SearchCandidate, ...]:
    return tuple(
        candidate.model_copy(update={"rank": index})
        for index, candidate in enumerate(candidates, start=1)
    )
