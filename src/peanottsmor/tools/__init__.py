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
from .catalog import TOOL_NAME as CATALOG_TOOL_NAME, CatalogCall, CatalogToolRequest, run_catalog
from .causality import TOOL_NAME as CAUSALITY_TOOL_NAME, run_causality
from .change_detection import TOOL_NAME as CHANGE_DETECTION_TOOL_NAME, run_change_detection
from .compute import (
    MAX_BATCH_OPERATIONS,
    TOOL_NAME as COMPUTE_TOOL_NAME,
    ComputeToolParams,
    run_compute,
    split_compute_operations,
)
from .ingest_series import (
    TOOL_NAME as INGEST_SERIES_TOOL_NAME,
    IngestSeriesCall,
    IngestSeriesRequest,
    run_ingest_series,
)
from .lakehouse import (
    TOOL_NAME as LAKEHOUSE_TOOL_NAME,
    LakehouseCall,
    LakehouseToolRequest,
    run_lakehouse,
)
from .sql import TOOL_NAME as SQL_TOOL_NAME, SqlCall, SqlToolRequest, run_sql
from .web_search import WebSearchCall, run_web_search
from .web_url import WebUrlCall, run_web_url
from .document import DocumentCall, run_document
from .correlation import CorrelationCall, CorrelationToolRequest, run_correlation
from .visualize import VisualizeCall, VisualizeToolRequest, run_visualize
from .describe import DescribeCall, DescribeToolRequest, run_describe

__all__ = [
    "ANOMALY_TOOL_NAME",
    "AnalyticsCall",
    "CATALOG_TOOL_NAME",
    "CAUSALITY_TOOL_NAME",
    "CHANGE_DETECTION_TOOL_NAME",
    "COMPUTE_TOOL_NAME",
    "CRASH_ERROR_CODE",
    "CatalogCall",
    "CatalogToolRequest",
    "LAKEHOUSE_TOOL_NAME",
    "INGEST_SERIES_TOOL_NAME",
    "IngestSeriesCall",
    "IngestSeriesRequest",
    "LakehouseCall",
    "LakehouseToolRequest",
    "SQL_TOOL_NAME",
    "SUMMARY_BYTE_LIMIT",
    "SUMMARY_NOT_SERIALISABLE_ERROR_CODE",
    "SUMMARY_TOO_LARGE_ERROR_CODE",
    "SqlCall",
    "SqlToolRequest",
    "ToolOutcome",
    "call_tool",
    "combine_script_results",
    "declared_error_code",
    "refusal_result",
    "run_anomaly",
    "run_catalog",
    "run_causality",
    "run_change_detection",
    "run_compute",
    "MAX_BATCH_OPERATIONS",
    "ComputeToolParams",
    "split_compute_operations",
    "run_lakehouse",
    "run_sql",
    "run_ingest_series",
    "status_for_error_code",
    "tool_result",
    "WebSearchCall",
    "WebUrlCall",
    "DocumentCall",
    "CorrelationCall",
    "CorrelationToolRequest",
    "VisualizeCall",
    "VisualizeToolRequest",
    "run_web_search",
    "run_web_url",
    "run_document",
    "run_correlation",
    "run_visualize",
    "DescribeCall",
    "DescribeToolRequest",
    "run_describe",
]
