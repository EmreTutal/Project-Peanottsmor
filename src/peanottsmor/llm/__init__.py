from __future__ import annotations

"""LLM provider adapter and constrained selector."""

from openai import OpenAI

from .circuit_breaker import CircuitBreaker, CircuitOpenError
from .selector import (
    MiaSelector,
    Selector,
    SelectorError,
    SelectorOutcome,
    parse_selection,
    selection_output_schema,
)
from ..config import Settings
from .two_stage_selector import (
    ToolSelection,
    ToolSelectionDecision,
    ToolSelectionEnvelope,
    TwoStageSelector,
    UnsupportedToolSelection,
    parse_tool_selection,
    tool_selection_output_schema,
)


def build_default_selector(
    settings: Settings,
    *,
    client: OpenAI | None = None,
    circuit_breaker: CircuitBreaker | None = None,
) -> Selector:
    """Build the runtime selector per settings.selector_kind.

    Defaults to `single_stage` (full 24-candidate MiaSelector).
    Can be configured to `two_stage` via MIA_SELECTOR_KIND=two_stage.
    """
    if settings.selector_kind == "two_stage":
        return TwoStageSelector(
            settings, client=client, circuit_breaker=circuit_breaker
        )
    return MiaSelector(settings, client=client, circuit_breaker=circuit_breaker)


__all__ = [
    "CircuitBreaker",
    "CircuitOpenError",
    "MiaSelector",
    "Selector",
    "SelectorError",
    "SelectorOutcome",
    "ToolSelection",
    "ToolSelectionDecision",
    "ToolSelectionEnvelope",
    "TwoStageSelector",
    "UnsupportedToolSelection",
    "build_default_selector",
    "parse_selection",
    "parse_tool_selection",
    "selection_output_schema",
    "tool_selection_output_schema",
]
