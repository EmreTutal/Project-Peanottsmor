"""`causality`: the public tool name for `lagged_association@1.0.0`.

Mirrors `tools/lakehouse.py`: a typed entry point, the boundary from
`tools/boundary.py`, and a call record the orchestrator can continue from. The
method, its parameters and the verifiers are the recipe's; this file only
gives it the name the brief uses.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from ..analytics.recipes.lagged_association import SCRIPT_REF, LaggedAssociationParams
from ..evidence import ArtifactStore, LoadedArtifact
from ..scripts.registry import ScriptRegistry
from ._analytics import AnalyticsCall, run_analytics_script

TOOL_NAME = "causality"
#: The recipe's params model; `run_causality` validates arguments with it.
RequestParams = LaggedAssociationParams


def run_causality(
    arguments: Mapping[str, object],
    *,
    registry: ScriptRegistry,
    repo_root: Path,
    active: LoadedArtifact,
    run_id: str = "run_causality",
    store: ArtifactStore | None = None,
) -> AnalyticsCall:
    """Scan a lagged association between two columns and grade it, or refuse inside the envelope."""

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
