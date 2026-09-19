"""The agentic loop: the model chooses its own path through the public tools,
rather than picking one item off a fixed recipe menu.

This package is additive. `orchestration/` and the recipe-selector bar it
serves are untouched; `answer_question` still exists and still works exactly
as before. `run_agent` is a second, independent entry point the UI's second
bar calls.
"""

from __future__ import annotations

from .contracts import (
    AgentAction,
    AgentActionError,
    AgentActionName,
    AgentBudget,
    AgentObservation,
    AgentProgressEvent,
    AgentTranscript,
    AnswerAgentAction,
    StopAgentAction,
    ToolAgentAction,
    parse_agent_action,
)
from .loop import AgentRunResult, run_agent
from .planner import AgentPlanner, MiaAgentPlanner, PlannerUnavailableError
from .runtime import ToolRuntime, build_tool_runtime

__all__ = [
    "AgentAction",
    "AgentActionError",
    "AgentActionName",
    "AgentBudget",
    "AgentObservation",
    "AgentPlanner",
    "AgentProgressEvent",
    "AgentRunResult",
    "AgentTranscript",
    "AnswerAgentAction",
    "MiaAgentPlanner",
    "PlannerUnavailableError",
    "StopAgentAction",
    "ToolAgentAction",
    "ToolRuntime",
    "build_tool_runtime",
    "parse_agent_action",
    "run_agent",
]
