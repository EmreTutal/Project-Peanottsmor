"""The claim chain: requirement -> assertion -> verified value -> reported claim.

A recipe running without error does NOT mean the user's question was answered.
A requirement is satisfied only when its mandatory assertions pass and evidence
is bound. The narrator may only mention numbers that exist as VerifiedValue.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .common import AssertionStatus, EvidenceGrade


class AnalysisRequirement(BaseModel):
    """Something the user wants answered."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    requirement_id: str
    text_tr: str
    mandatory: bool = True


class AnalysisAssertion(BaseModel):
    """A testable acceptance criterion for a requirement, plus its outcome."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    assertion_id: str
    requirement_id: str
    check_name: str = Field(description="Registered check, e.g. 'unit_compatible'")
    status: AssertionStatus
    observed_value: str | float | int | bool | None = None
    rule: str = Field(default="", description="Threshold or rule that was applied")
    artifact_ref: str | None = None
    method_version: str = ""
    explanation_code: str = Field(
        default="", description="Stable code for UI text; not free prose"
    )


class VerifiedValue(BaseModel):
    """A number the narrator is allowed to state, with its provenance."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    value_id: str
    name: str = Field(description="Stable name, e.g. 'selected_lag' or 'p_value'")
    value: float | int | str
    unit: str = ""
    tolerance: float = Field(
        default=0.0, description="Allowed drift when matching narrator text to this value"
    )
    artifact_ref: str
    computed_by: str = Field(description="Primitive or recipe version that produced it")


class EvidenceBinding(BaseModel):
    """Links a finding back to data, transform and method."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_id: str
    series_ids: list[str] = Field(default_factory=list)
    snapshot_ids: list[str] = Field(default_factory=list)
    source_refs: list[str] = Field(
        default_factory=list,
        description="Raw file, URL, PDF page or spreadsheet cell locations",
    )
    transform_chain: list[str] = Field(default_factory=list)
    method_version: str = ""
    assertion_ids: list[str] = Field(default_factory=list)


class ReportedClaim(BaseModel):
    """A sentence the system is permitted to show the user."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    claim_id: str
    requirement_id: str
    text_tr: str
    grade: EvidenceGrade
    verified_value_ids: list[str] = Field(default_factory=list)
    evidence_id: str
    caveats_tr: list[str] = Field(default_factory=list)


class Finding(BaseModel):
    """One analytical result with everything needed to defend it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    finding_id: str
    run_id: str
    grade: EvidenceGrade
    claims: list[ReportedClaim] = Field(default_factory=list)
    verified_values: list[VerifiedValue] = Field(default_factory=list)
    assertions: list[AnalysisAssertion] = Field(default_factory=list)
    evidence: EvidenceBinding
    warnings_tr: list[str] = Field(default_factory=list)
