"""Lakehouse SourceAdapter protocol and data models (C1).

Every external data source entering the Lakehouse conforms to this contract.
No source bypasses Bronze manifest verification, Silver quality reporting,
or explicit source policy enforcement.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from ...contracts import Frequency


class SourceDescriptor(BaseModel):
    """Metadata describing a data source and its capabilities."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: str
    display_name: str
    description: str
    supported_frequencies: tuple[Frequency, ...]
    requires_auth: bool
    default_base_url: str


class SourcePolicy(BaseModel):
    """Policy rules governing access, rate limits, and network safety."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    allowed_hosts: tuple[str, ...]
    auth_type: str = "header"  # "header", "none", "token", "query"
    max_range_months: int = 120
    rate_limit_per_minute: int = 60
    require_confirmation: bool = True
    allowed_datasets: tuple[str, ...] = ()
    series_code_pattern: str | None = None


class SourceFetchRequest(BaseModel):
    """A concrete request to fetch raw data into the Bronze layer."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: str
    dataset_id: str
    series_id: str | None = None
    series_codes: tuple[str, ...]
    start_date: str
    end_date: str
    unit: str = "unit"
    frequency: Frequency = Frequency.MONTHLY
    confirmed: bool = False
    extra_params: dict[str, str] = Field(default_factory=dict)


class BronzeRef(BaseModel):
    """Immutable reference to raw response bytes in Bronze."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ingest_id: str
    dataset_id: str
    raw_sha256: str
    raw_path: str
    manifest_path: str
    size_bytes: int
    fetched_at: str
    request_url: str
    series_id: str | None = None
    series_code: str | None = None
    unit: str = "unit"
    frequency: Frequency = Frequency.MONTHLY
    dimensions: dict[str, str] = Field(default_factory=dict)


class SilverRef(BaseModel):
    """Immutable reference to typed normalized observations in Silver."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    dataset_id: str
    directory_relative_path: str
    observations_sha256: str
    row_count: int
    frequency: Frequency
    quality_status: str
    bronze_ingest_id: str


class QualityReport(BaseModel):
    """Silver/Gold quality assessment report."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    dataset_id: str
    status: str  # "pass", "ok", "suspect", "quarantined"
    total_observations: int
    missing_count: int
    duplicate_count: int
    suspect_count: int
    checks: tuple[str, ...] = ()


@runtime_checkable
class SourceAdapter(Protocol):
    """Contract for onboarding data sources into the Lakehouse."""

    @property
    def descriptor(self) -> SourceDescriptor:
        """Source identity and supported capabilities."""
        ...

    @property
    def policy(self) -> SourcePolicy:
        """Access policy, allowed endpoints, and safety limits."""
        ...

    def fetch_raw(self, repo_root: Path, request: SourceFetchRequest) -> BronzeRef:
        """Fetch raw payload and record Bronze manifest."""
        ...

    def normalize(self, repo_root: Path, bronze_ref: BronzeRef) -> SilverRef:
        """Transform Bronze raw bytes into typed Silver observations."""
        ...

    def quality_report(self, repo_root: Path, silver_ref: SilverRef) -> QualityReport:
        """Assess and report quality of the normalized Silver dataset."""
        ...
