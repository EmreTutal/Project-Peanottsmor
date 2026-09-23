"""Small, provider-neutral contracts for web discovery and document provenance."""

from __future__ import annotations

import hashlib
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AnyUrl, BaseModel, ConfigDict, Field, HttpUrl, UrlConstraints, model_validator

from .common import MeasureType
from .mvp import ArtifactRef
from .script import ScriptRef

#: Reviewed official hosts live in ``config/web/source_policy.v1.json``.
#: Title, snippet, or model judgment cannot promote a URL.
SourceClass = Literal["reviewed_official", "official_unreviewed", "open_web"]

#: Placeholder ``run_id`` the fixture search backend stamps when the caller
#: has not supplied one. W4-2's run-scope store will pass the real run id.
FIXTURE_SEARCH_RUN_ID = "run_fixture"


def derive_candidate_id(run_id: str, backend_id: str, canonical_url: str) -> str:
    """Deterministic candidate id: ``sha256(run_id + backend_id + canonical_url)``.

    Fields are joined with NUL so a suffix of one cannot collide with a prefix
    of the next. The hex digest matches ``SearchCandidate.candidate_id``.
    """

    payload = f"{run_id}\0{backend_id}\0{canonical_url}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class WebSearchArgs(BaseModel):
    """Arguments accepted by ``web_search``.

    Search results are candidates, never evidence.  The deliberately small
    result cap keeps discovery out of the evidence and context budgets.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    query: str = Field(min_length=3, max_length=500)
    date_range: tuple[date, date] | None = None
    source_policy: Literal["official_only", "official_first", "open_web"] = (
        "official_first"
    )
    max_results: int = Field(default=5, ge=1, le=5)

    @model_validator(mode="after")
    def validate_date_range(self) -> "WebSearchArgs":
        if self.date_range is not None and self.date_range[0] > self.date_range[1]:
            raise ValueError("date_range başlangıcı bitişten sonra olamaz")
        return self


class WebUrlArgs(BaseModel):
    """Arguments accepted by ``web_url``; exactly one source selector is set."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    url: HttpUrl | None = None
    candidate_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]+$")
    expected_content_hint: Literal[
        "auto", "html", "text", "excel", "pdf", "image"
    ] = "auto"

    @model_validator(mode="after")
    def require_one_selector(self) -> "WebUrlArgs":
        if (self.url is None) == (self.candidate_id is None):
            raise ValueError("url veya candidate_id alanlarından tam biri gerekir")
        return self


class SearchCandidate(BaseModel):
    """One provider result awaiting a full ``web_url`` read."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    candidate_id: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    run_id: str = Field(min_length=1)
    rank: int = Field(ge=1)
    url: HttpUrl
    title: str = Field(min_length=1, max_length=500)
    published_at: datetime | None = None
    backend_id: str = Field(min_length=1, max_length=100)
    source_class: SourceClass


class SearchCandidateRecord(BaseModel):
    """Persistent run-scope candidate row used by the SQLite candidate store.

    ``candidate_id`` is ``derive_candidate_id(run_id, backend_id, canonical url)``.
    This record is not evidence.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    candidate_id: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    run_id: str = Field(min_length=1)
    rank: int = Field(ge=1)
    url: HttpUrl
    title: str = Field(min_length=1, max_length=500)
    source_class: SourceClass
    published_at: datetime | None = None
    backend_id: str = Field(min_length=1, max_length=100)
    created_at: datetime


class SourceLocation(BaseModel):
    """Stable location of extracted bytes or a value inside them.

    ``url`` is the final fetched URL, or ``upload://<sha256>/<name>`` for a
    file the user handed over in the UI (`tools/upload.py`); no other scheme
    is accepted. ``sha256`` is the raw content hash.
    ``fetched_at`` is fetch time. ``extraction_method`` names the parser.
    ``page`` / ``sheet`` / ``cell`` / ``region`` stay; ``locator`` is the
    optional HTML/PDF text anchor. Old payloads without ``locator`` still
    validate.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    url: Annotated[AnyUrl, UrlConstraints(allowed_schemes=["http", "https", "upload"])]
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    fetched_at: datetime
    page: int | None = Field(default=None, ge=1)
    sheet: str | None = Field(default=None, max_length=200)
    cell: str | None = Field(default=None, pattern=r"^[A-Z]+[1-9][0-9]*$")
    region: str | None = Field(default=None, max_length=200)
    locator: str | None = Field(default=None, max_length=500)
    extraction_method: str = Field(min_length=1, max_length=100)


class ExtractedValue(BaseModel):
    """One normalised value with its raw text, semantics, and source location."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    value_id: str = Field(min_length=1)
    field_id: str = Field(min_length=1)
    raw_text: str
    normalized_value: Decimal | str
    period: str | None = None
    unit: str | None = None
    currency: str | None = None
    measure_type: MeasureType | None = None
    source: SourceLocation
    extractor_ref: ScriptRef


class WebDataset(BaseModel):
    """Bounded extraction bound to the immutable document artifact it came from."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document_artifact: ArtifactRef
    schema_id: str = Field(min_length=1)
    values: tuple[ExtractedValue, ...]
    warnings_tr: tuple[str, ...] = ()
