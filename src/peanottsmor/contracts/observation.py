"""The normalized observation record — the silver layer's row shape.

One row is one measurement of one series in one period. Dimensions (bank group,
currency, province) stay as a typed mapping rather than exploding into columns.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .common import Frequency, QualityStatus, Source, SourceId


class Observation(BaseModel):
    """A single normalized measurement.

    `value` is None when the source genuinely has no figure. It is never zero-filled;
    a missing month must stay visible all the way to the user.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_id: str
    source: SourceId
    period_start: str = Field(description="ISO date of the period start, e.g. 2021-08-01")
    period_end: str = Field(description="ISO date of the period end, e.g. 2021-08-31")
    frequency: Frequency

    value: float | None
    unit: str
    dimensions: dict[str, str] = Field(
        default_factory=dict, description="e.g. {'currency': 'TP', 'party': 'sektor'}"
    )

    snapshot_id: str
    source_ref: str = Field(description="ingest_id plus a locator inside the raw file")
    quality_status: QualityStatus = QualityStatus.OK
    published_at: str | None = Field(
        default=None, description="Publication date, kept apart from the observation period"
    )
    revision_of: str | None = None
