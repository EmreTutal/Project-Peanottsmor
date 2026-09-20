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
from .acquire import AcquireCall, AcquireToolRequest, run_acquire_source_series
from .anomaly import TOOL_NAME as ANOMALY_TOOL_NAME, run_anomaly
from .causality import TOOL_NAME as CAUSALITY_TOOL_NAME, run_causality
from .change_detection import TOOL_NAME as CHANGE_DETECTION_TOOL_NAME, run_change_detection
from .compute import TOOL_NAME as COMPUTE_TOOL_NAME, run_compute
from .lakehouse import (
    TOOL_NAME as LAKEHOUSE_TOOL_NAME,
    LakehouseCall,
    LakehouseToolRequest,
    run_lakehouse,
)
from .promote import PromoteCall, PromoteToolRequest, run_promote_external_series
from .web_search import WebSearchCall, run_web_search
from .web_url import WebUrlCall, run_web_url

__all__ = [
    "ANOMALY_TOOL_NAME",
    "AcquireCall",
    "AcquireToolRequest",
    "AnalyticsCall",
    "CAUSALITY_TOOL_NAME",
    "CHANGE_DETECTION_TOOL_NAME",
    "COMPUTE_TOOL_NAME",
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
    "run_anomaly",
    "run_acquire_source_series",
    "run_causality",
    "run_change_detection",
    "run_compute",
    "run_lakehouse",
    "PromoteCall",
    "PromoteToolRequest",
    "run_promote_external_series",
    "status_for_error_code",
    "tool_result",
    "WebSearchCall",
    "WebUrlCall",
    "run_web_search",
    "run_web_url",
]
