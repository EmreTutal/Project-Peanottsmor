"""`anomaly`: the public tool name for `anomaly@1.0.0`.

Mirrors `tools/lakehouse.py`: a typed entry point, the boundary from
`tools/boundary.py`, and a call record the orchestrator can continue from. The
method, its parameters and the verifiers are the recipe's; this file only
gives it the name the brief uses.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from ..analytics.recipes.anomaly import SCRIPT_REF, AnomalyParams
from ..evidence import ArtifactStore, LoadedArtifact
from ..scripts.registry import ScriptRegistry
from ._analytics import AnalyticsCall, run_analytics_script

TOOL_NAME = "anomaly"
#: The recipe's params model; `run_anomaly` validates arguments with it.
RequestParams = AnomalyParams


def run_anomaly(
    arguments: Mapping[str, object],
    *,
    registry: ScriptRegistry,
    repo_root: Path,
    active: LoadedArtifact,
    run_id: str = "run_anomaly",
    store: ArtifactStore | None = None,
) -> AnalyticsCall:
    """Flag the months that do not fit one column's own pattern, or refuse inside the envelope."""

    return run_analytics_script(
        TOOL_NAME,
        SCRIPT_REF,
        arguments,
        registry=registry,
        repo_root=repo_root,
        active=active,
        run_id=run_id,
        store=store,
    )
