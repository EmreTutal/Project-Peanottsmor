"""Public ``compute`` tool for typed operations on the active table."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from ..analytics.compute import (
    PLAN_VERIFIER_IDS,
    REQUIREMENT_ID,
    SCRIPT_REF,
    ApplyOperatorParams,
    apply_operator_to_active_table,
    claim_verifiers,
)
from ..contracts import ExecutionStatus
from ..evidence import ArtifactStore, LoadedArtifact
from ..evidence.tool_claims import operator_continuation_claim
from ..verification.values import operator_continuation_values
from ._analytics import AnalyticsCall, run_analytics_tool

TOOL_NAME = "compute"
RequestParams = ApplyOperatorParams


def run_compute(
    arguments: Mapping[str, object],
    *,
    repo_root: Path,
    active: LoadedArtifact,
    run_id: str = "run_compute",
    store: ArtifactStore | None = None,
) -> AnalyticsCall:
    """Derive one new column on the active table, or refuse inside the envelope."""

    return run_analytics_tool(
        TOOL_NAME,
        arguments,
        params_model=ApplyOperatorParams,
        handler=apply_operator_to_active_table,
        method_ref=SCRIPT_REF,
        verifier_ids=PLAN_VERIFIER_IDS,
        requirement_id=REQUIREMENT_ID,
        value_extractor=operator_continuation_values,
        renderer=operator_continuation_claim,
        repo_root=repo_root,
        active=active,
        run_id=run_id,
        claimable_statuses=frozenset({ExecutionStatus.OK}),
        claim_verifier_selector=claim_verifiers,
        store=store,
    )
