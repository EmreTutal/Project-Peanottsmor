"""Series catalog and resolution contracts.

The catalog is the only place a `series_id` may come from. The planner model
picks from candidates produced here; it can never mint an identifier.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .common import (
    CumulationType,
    Frequency,
    MeasureType,
    PriceBasis,
    Source,
    TrustLevel,
)


class SeriesMeta(BaseModel):
    """Reviewed metadata for one series. The semantic contract of a number."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_id: str = Field(description="Our stable internal id, safe for file paths")
    source: Source
    source_series_code: str = Field(description="The institution's own code, e.g. TP.KTF12")
    name_tr: str
    description_tr: str = ""
    aliases: list[str] = Field(default_factory=list, description="Lexical search synonyms")

    frequency: Frequency
    measure_type: MeasureType
    cumulation: CumulationType = CumulationType.NONE
    price_basis: PriceBasis = PriceBasis.NOT_APPLICABLE

    unit: str = Field(description="Human-readable unit, e.g. 'milyon TL' or 'percent'")
    scale: float = Field(default=1.0, description="Multiplier to reach the base unit")
    currency: str | None = None
    index_base: str | None = Field(default=None, description="e.g. '2025=100'")

    coverage_start: str | None = Field(default=None, description="ISO period, e.g. 2021-08")
    coverage_end: str | None = None

    allowed_transforms: list[str] = Field(
        default_factory=list,
        description="Primitive names this series may legally pass through",
    )
    catalog_revision: str = Field(description="Version of the catalog this row came from")
    trust: TrustLevel = TrustLevel.AUTHORITATIVE
    notes: list[str] = Field(default_factory=list)


class SeriesCandidate(BaseModel):
    """One retrieval hit shown to the planner model. Kept deliberately small."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_id: str
    name_tr: str
    source: Source
    frequency: Frequency
    measure_type: MeasureType
    unit: str
    coverage_start: str | None = None
    coverage_end: str | None = None
    score: float = Field(description="Retrieval score; NOT a probability of correctness")
    trust: TrustLevel
    why_matched: str = Field(default="", description="Which filter/alias produced this hit")
