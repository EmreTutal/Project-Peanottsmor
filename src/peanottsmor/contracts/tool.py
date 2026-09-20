"""The envelope every tool shares.

Tools return structured results, never prose blobs. Large tables stay on disk;
the model sees a schema, a short summary and an opaque artifact id.
"""

from __future__ import annotations

from typing import Literal, TypeAlias

from pydantic import BaseModel, ConfigDict, Field

from .execution import ExecutionResult

ToolName = Literal[
    # Public, agent-visible presentation-layer tools named by the brief.
    "lakehouse",
    "web_search",
    "web_url",
    "anomaly",
    "causality",
    "change_detection",
    "acquire_source_series",
    "promote_external_series",
    # Agentic-loop addition (not in the original brief's six): applies one
    # registered operator (ratio/pct_change/delta/rebase_index/deflate) to the
    # active table. Without this the loop can fetch data but never derive the
    # column most questions ask about, so it is a seventh public tool name
    # rather than a script id the model would otherwise have no way to reach.
    "compute",
]

InternalActionName = Literal[
    # Orchestrator actions are not public tools and never enter ToolResult.tool_name.
    "resolve_series",
    "run_recipe",
    # An operator is an internal script, not a public tool: section 1 keeps
    # script names out of `ToolResult.tool_name`, so composing a pipeline is one
    # orchestrator action rather than six new tools.
    "apply_operator",
    "inspect_artifact",
    "build_chart",
    "verify",
]

ActionName: TypeAlias = ToolName | InternalActionName


class ToolRequest(BaseModel):
    """What the orchestrator sends a tool. Arguments are validated per tool."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tool_name: ToolName
    arguments: dict[str, object] = Field(default_factory=dict)
    plan_step_id: str
    run_id: str


class ToolResult(ExecutionResult):
    """Result returned at the public, agent-visible tool boundary."""

    tool_name: ToolName
