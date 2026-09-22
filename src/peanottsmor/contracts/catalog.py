"""Series catalog and resolution contracts.

The catalog is the only place a `series_id` may come from. The planner model
picks from candidates produced here; it can never mint an identifier.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .common import (
    CumulationType,
    Frequency,
    MeasureType,
    PriceBasis,
    ResetFrequency,
    Source,
    TrustLevel,
    SourceId,
)


class CatalogStatus(str, Enum):
    """Whether and how a reviewed series may stand behind a published number.

    This is not `TrustLevel`. Trust is about the source: EVDS is authoritative
    whatever we do with it. Status is about fitness for *our* use, and the two
    come apart. `evds.consumer_loans_and_cards.total` is an authoritative series
    that must never answer a consumer-loans question, because it includes credit
    card balances — sourced and wrong is worse than no answer.
    """

    READY = "ready"
    NATIVE_ONLY = "native_only"
    COMPARISON_ONLY = "comparison_only"
    DEFINITION_MISMATCH = "definition_mismatch"
    INSUFFICIENT_COVERAGE = "insufficient_coverage"
    NEEDS_DEFINITION_CHECK = "needs_definition_check"
    PENDING_DIRECT_SOURCE = "pending_direct_source"

    @property
    def usable(self) -> bool:
        """Whether source values may be read without inventing semantics."""
        return self in {CatalogStatus.READY, CatalogStatus.NATIVE_ONLY}


class SeriesMeta(BaseModel):
    """Reviewed metadata for one series. The semantic contract of a number."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_id: str = Field(description="Our stable internal id, safe for file paths")
    source: SourceId
    source_series_code: str = Field(description="The institution's own code, e.g. TP.KTF12")
    source_url: str = ""
    datagroup_code: str | None = None
    name_tr: str
    description_tr: str = ""
    aliases: list[str] = Field(default_factory=list, description="Lexical search synonyms")

    frequency: Frequency
    native_frequency: Frequency | None = Field(
        default=None,
        description="Publication frequency before any conversion; None when unreviewed",
    )
    measure_type: MeasureType
    cumulation: CumulationType = CumulationType.NONE
    reset_frequency: ResetFrequency = ResetFrequency.NONE
    requires_prior_period: bool = False
    price_basis: PriceBasis = PriceBasis.NOT_APPLICABLE

    unit: str = Field(description="Human-readable unit, e.g. 'milyon TL' or 'percent'")
    scale: float = Field(default=1.0, description="Multiplier to reach the base unit")
    currency: str | None = None
    index_base: str | None = Field(default=None, description="e.g. '2025=100'")

    coverage_start: str | None = Field(default=None, description="ISO period, e.g. 2021-08")
    coverage_end: str | None = None

    status: CatalogStatus = Field(
        default=CatalogStatus.READY,
        description=(
            "Fitness for use; native_only may expose source values but not "
            "semantic transforms"
        ),
    )
    aggregation_rule: str = Field(
        default="as_is",
        description="How this series reaches the target frequency; not the model's choice",
    )

    allowed_transforms: list[str] = Field(
        default_factory=list,
        description="Primitive names this series may legally pass through",
    )
    catalog_revision: str = Field(description="Version of the catalog this row came from")
    trust: TrustLevel = TrustLevel.AUTHORITATIVE
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_cumulation_semantics(self) -> "SeriesMeta":
        """Reject combinations that would make de-cumulation ambiguous."""

        if self.cumulation is CumulationType.NONE:
            if self.reset_frequency is not ResetFrequency.NONE:
                raise ValueError("non-cumulative series cannot declare a reset frequency")
            return self
        if self.measure_type is not MeasureType.FLOW:
            raise ValueError("only flow series may be declared cumulative")
        if self.cumulation is CumulationType.YEAR_TO_DATE:
            if self.reset_frequency is not ResetFrequency.YEARLY:
                raise ValueError("year-to-date series must reset yearly")
            return self
        if self.reset_frequency is not ResetFrequency.NEVER:
            raise ValueError("since-inception series must use reset_frequency=never")
        if not self.requires_prior_period:
            raise ValueError("since-inception series must require a prior-period baseline")
        return self


class SeriesCandidate(BaseModel):
    """One retrieval hit shown to the planner model. Kept deliberately small."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_id: str
    name_tr: str
    source: SourceId
    frequency: Frequency
    measure_type: MeasureType
    cumulation: CumulationType = CumulationType.NONE
    reset_frequency: ResetFrequency = ResetFrequency.NONE
    unit: str
    coverage_start: str | None = None
    coverage_end: str | None = None
    score: float = Field(description="Retrieval score; NOT a probability of correctness")
    trust: TrustLevel
    status: CatalogStatus = CatalogStatus.READY
    why_matched: str = Field(default="", description="Which filter/alias produced this hit")


class SeriesResolution(BaseModel):
    """What `resolve_series` concluded about one phrase.

    Four verdicts, not three. `none` and `blocked` are kept apart because they
    lead to different honest answers: "no such series" versus "the series exists
    and here is why it may not be used". Collapsing the second into the first
    would turn a reviewed refusal into a shrug.

    The phrase itself is never carried — only its hash — so a resolution can be
    logged without writing the user's question anywhere.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    verdict: Literal["exact", "ambiguous", "blocked", "none"]
    phrase_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    candidates: tuple[SeriesCandidate, ...] = ()
    reason_tr: str = ""

    @property
    def series_id(self) -> str | None:
        """The resolved id, and only when exactly one survived every rule."""
        return self.candidates[0].series_id if self.verdict == "exact" else None
