"""The envelope every tool shares.

Tools return structured results, never prose blobs. Large tables stay on disk;
the model sees a schema, a short summary and an opaque artifact id.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .common import ToolStatus

ToolName = Literal[
    # Presentation-layer tools named by the hackathon brief
    "lakehouse",
    "web_search",
    "web_url",
    "anomaly",
    "causality",
    "change_detection",
    # Internal tools the brief does not name but correctness requires
    "resolve_series",
    "run_recipe",
    "inspect_artifact",
    "build_chart",
    "verify",
]


class ToolRequest(BaseModel):
    """What the orchestrator sends a tool. Arguments are validated per tool."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tool_name: ToolName
    arguments: dict[str, object] = Field(default_factory=dict)
    plan_step_id: str
    run_id: str


class ToolResult(BaseModel):
    """What every tool returns, without exception."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: ToolStatus
    tool_name: ToolName
    artifact_ids: list[str] = Field(default_factory=list)
    summary: dict[str, object] = Field(
        default_factory=dict, description="Small, model-facing digest. Never the full table."
    )
    evidence_ids: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    warnings_tr: list[str] = Field(default_factory=list)
    error_code: str | None = None
    retryable: bool = False
