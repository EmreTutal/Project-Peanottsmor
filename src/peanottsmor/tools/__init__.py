"""Typed tool registry. The only surface the model can invoke.

`boundary.py` is the envelope layer every public tool goes through: libraries
under `src/peanottsmor/` raise on refusal, the agent-visible boundary returns a
`ToolResult` instead, and that translation lives in one place rather than in
each adapter.
"""

from .boundary import (
    CRASH_ERROR_CODE,
    SUMMARY_BYTE_LIMIT,
    SUMMARY_NOT_SERIALISABLE_ERROR_CODE,
    SUMMARY_TOO_LARGE_ERROR_CODE,
    ToolOutcome,
    call_tool,
    combine_script_results,
    declared_error_code,
    refusal_result,
    status_for_error_code,
    tool_result,
)
from .lakehouse import (
    TOOL_NAME as LAKEHOUSE_TOOL_NAME,
    LakehouseCall,
    LakehouseToolRequest,
    run_lakehouse,
)
from .web_search import WebSearchCall, run_web_search
from .web_url import WebUrlCall, run_web_url

__all__ = [
    "CRASH_ERROR_CODE",
    "LAKEHOUSE_TOOL_NAME",
    "LakehouseCall",
    "LakehouseToolRequest",
    "SUMMARY_BYTE_LIMIT",
    "SUMMARY_NOT_SERIALISABLE_ERROR_CODE",
    "SUMMARY_TOO_LARGE_ERROR_CODE",
    "ToolOutcome",
    "call_tool",
    "combine_script_results",
    "declared_error_code",
    "refusal_result",
    "run_lakehouse",
    "status_for_error_code",
    "tool_result",
    "WebSearchCall",
    "WebUrlCall",
    "run_web_search",
    "run_web_url",
]
