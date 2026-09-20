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
from ._analytics import AnalyticsCall
from .anomaly import TOOL_NAME as ANOMALY_TOOL_NAME, run_anomaly
from .causality import TOOL_NAME as CAUSALITY_TOOL_NAME, run_causality
from .change_detection import TOOL_NAME as CHANGE_DETECTION_TOOL_NAME, run_change_detection
from .acquire import (
    TOOL_NAME as ACQUIRE_SOURCE_SERIES_TOOL_NAME,
    AcquireCall,
    AcquireToolRequest,
    run_acquire_source_series,
)
from .promote import (
    TOOL_NAME as PROMOTE_EXTERNAL_SERIES_TOOL_NAME,
    PromoteCall,
    PromoteToolRequest,
    run_promote_external_series,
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
    "ACQUIRE_SOURCE_SERIES_TOOL_NAME",
    "ANOMALY_TOOL_NAME",
    "AcquireCall",
    "AcquireToolRequest",
    "AnalyticsCall",
    "CAUSALITY_TOOL_NAME",
    "CHANGE_DETECTION_TOOL_NAME",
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
    "PROMOTE_EXTERNAL_SERIES_TOOL_NAME",
    "PromoteCall",
    "PromoteToolRequest",
    "refusal_result",
    "run_acquire_source_series",
    "run_promote_external_series",
    "run_anomaly",
    "run_causality",
    "run_change_detection",
    "run_lakehouse",
    "status_for_error_code",
    "tool_result",
    "WebSearchCall",
    "WebUrlCall",
    "run_web_search",
    "run_web_url",
]
