"""Result fields shared by public tools and internal scripts."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .common import ExecutionStatus


class ExecutionResult(BaseModel):
    """Common immutable envelope without a tool or script identity."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: ExecutionStatus
    artifact_ids: list[str] = Field(default_factory=list)
    summary: dict[str, object] = Field(
        default_factory=dict,
        description="Small, model-facing digest. Never the full table.",
    )
    evidence_ids: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    warnings_tr: list[str] = Field(default_factory=list)
    error_code: str | None = None
    retryable: bool = False
