"""The envelope every tool shares.

Tools return structured results, never prose blobs. Large tables stay on disk;
the model sees a schema, a short summary and an opaque artifact id.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .execution import ExecutionResult

ToolName = Literal[
    # Public, agent-visible presentation-layer tools named by the brief.
    "lakehouse",
    "web_search",
    "web_url",
    "ingest_series",
    "anomaly",
    "causality",
    "change_detection",
    # Agentic-loop addition (not in the original brief's six): applies one
    # registered operator (ratio/pct_change/delta/rebase_index/deflate) to the
    # active table. Without this the loop can fetch data but never derive the
    # column most questions ask about, so it is a seventh public tool name
    # rather than a script id the model would otherwise have no way to reach.
    "compute",
    # P02 additions (Goal_Uygulama_Plani.md): bounded catalog discovery and a
    # policy-checked, DuckDB-executed SQL query over tables the agent already holds.
    "catalog",
    "sql",
    "document",
    "correlation",
    "visualize",
    # Read-only one-column summary (min/max with periods, mean, change).
    "describe",
]

class ToolRequest(BaseModel):
    """What the agent sends a tool. Arguments are validated per tool."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tool_name: ToolName
    arguments: dict[str, object] = Field(default_factory=dict)
    plan_step_id: str
    run_id: str


class ToolResult(ExecutionResult):
    """Result returned at the public, agent-visible tool boundary."""

    tool_name: ToolName
