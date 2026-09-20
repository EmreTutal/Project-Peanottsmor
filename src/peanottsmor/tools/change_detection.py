"""Public ``change_detection`` tool with explicit verification."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from ..analytics.change_detection import SCRIPT_REF, ChangePointParams, detect_change_points
from ..contracts import ExecutionStatus
from ..evidence import ArtifactStore, LoadedArtifact
from ..evidence.tool_claims import change_detection_claim
from ..verification.values import change_point_values
from ._analytics import AnalyticsCall, run_analytics_tool

TOOL_NAME = "change_detection"
RequestParams = ChangePointParams

VERIFIER_IDS = (
    "change_point.recompute",
    "change_point.parent_columns_unchanged",
    "change_point.regime_column_wellformed",
    "common.evidence_binding",
    "common.series_binding",
)


def run_change_detection(
    arguments: Mapping[str, object],
    *,
    repo_root: Path,
    active: LoadedArtifact,
    run_id: str = "run_change_detection",
    store: ArtifactStore | None = None,
) -> AnalyticsCall:
    """Find the months where one column's level or growth changed, or refuse inside the envelope."""

    return run_analytics_tool(
        TOOL_NAME,
        arguments,
        params_model=ChangePointParams,
        handler=detect_change_points,
        method_ref=SCRIPT_REF,
        verifier_ids=VERIFIER_IDS,
        requirement_id="R_change_points",
        value_extractor=change_point_values,
        renderer=change_detection_claim,
        repo_root=repo_root,
        active=active,
        run_id=run_id,
        claimable_statuses=frozenset({ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}),
        store=store,
    )
