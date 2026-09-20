"""Public ``causality`` tool for bounded lagged-association analysis."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from ..analytics.causality import SCRIPT_REF, LaggedAssociationParams, analyze_lagged_association
from ..contracts import ExecutionStatus
from ..evidence import ArtifactStore, LoadedArtifact
from ..evidence.tool_claims import causality_claim
from ..verification.values import lagged_association_values
from ._analytics import AnalyticsCall, run_analytics_tool

TOOL_NAME = "causality"
RequestParams = LaggedAssociationParams

VERIFIER_IDS = (
    "causality.recompute",
    "causality.table_unchanged",
    "causality.vocabulary",
    "common.evidence_binding",
    "common.series_binding",
)


def run_causality(
    arguments: Mapping[str, object],
    *,
    repo_root: Path,
    active: LoadedArtifact,
    run_id: str = "run_causality",
    store: ArtifactStore | None = None,
) -> AnalyticsCall:
    """Scan a lagged association between two columns and grade it, or refuse inside the envelope."""

    return run_analytics_tool(
        TOOL_NAME,
        arguments,
        params_model=LaggedAssociationParams,
        handler=analyze_lagged_association,
        method_ref=SCRIPT_REF,
        verifier_ids=VERIFIER_IDS,
        requirement_id="R_lagged_association",
        value_extractor=lagged_association_values,
        renderer=causality_claim,
        repo_root=repo_root,
        active=active,
        run_id=run_id,
        claimable_statuses=frozenset({ExecutionStatus.OK, ExecutionStatus.INCONCLUSIVE}),
        store=store,
    )
