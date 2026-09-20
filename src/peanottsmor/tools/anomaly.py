"""Public ``anomaly`` tool with an explicit implementation and verifier set."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from ..analytics.anomaly import SCRIPT_REF, AnomalyParams, detect_anomalies
from ..contracts import ExecutionStatus
from ..evidence import ArtifactStore, LoadedArtifact
from ..evidence.tool_claims import anomaly_claim
from ..verification.values import anomaly_values
from ._analytics import AnalyticsCall, run_analytics_tool

TOOL_NAME = "anomaly"
RequestParams = AnomalyParams

VERIFIER_IDS = (
    "anomaly.recompute",
    "anomaly.parent_columns_unchanged",
    "anomaly.flag_column_wellformed",
    "common.evidence_binding",
    "common.series_binding",
)


def run_anomaly(
    arguments: Mapping[str, object],
    *,
    repo_root: Path,
    active: LoadedArtifact,
    run_id: str = "run_anomaly",
    store: ArtifactStore | None = None,
) -> AnalyticsCall:
    """Flag the months that do not fit one column's own pattern, or refuse inside the envelope."""

    return run_analytics_tool(
        TOOL_NAME,
        arguments,
        params_model=AnomalyParams,
        handler=detect_anomalies,
        method_ref=SCRIPT_REF,
        verifier_ids=VERIFIER_IDS,
        requirement_id="R_anomalies",
        value_extractor=anomaly_values,
        renderer=anomaly_claim,
        repo_root=repo_root,
        active=active,
        run_id=run_id,
        claimable_statuses=frozenset({ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}),
        store=store,
    )
