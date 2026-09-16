"""Small, provider-neutral contracts for web discovery and document provenance."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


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
    url: HttpUrl
    title: str = Field(min_length=1, max_length=500)
    published_at: datetime | None = None
    backend_id: str = Field(min_length=1, max_length=100)


class SourceLocation(BaseModel):
    """Stable location of extracted bytes or a value inside them."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    url: HttpUrl
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    fetched_at: datetime
    page: int | None = Field(default=None, ge=1)
    sheet: str | None = Field(default=None, max_length=200)
    cell: str | None = Field(default=None, pattern=r"^[A-Z]+[1-9][0-9]*$")
    region: str | None = Field(default=None, max_length=200)
    extraction_method: str = Field(min_length=1, max_length=100)
