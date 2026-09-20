"""`compute`: the public tool name for `apply_operator_to_active_table@1.0.0`.

Mirrors `tools/anomaly.py`, `tools/causality.py` and `tools/change_detection.py`:
a typed entry point, the boundary from `tools/boundary.py`, and a call record
the orchestrator can continue from. The method, its parameters and the
verifiers are the recipe's; this file only gives it the name the agentic loop
(`src/peanottsmor/agent/`) reaches for when a question needs a derived column
(ratio, percent change, delta, rebase, deflate) rather than a raw series.

Unlike the other three, `compute` is not one of the brief's original six tool
names -- it exists because without it the loop can fetch data but never derive
the column most questions actually ask about. See `contracts/tool.py`'s
`ToolName` for the same note.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from ..analytics.recipes.operator_continuation import SCRIPT_REF, ApplyOperatorParams
from ..evidence import ArtifactStore, LoadedArtifact
from ..scripts.registry import ScriptRegistry
from ._analytics import AnalyticsCall, run_analytics_script

TOOL_NAME = "compute"
#: The recipe's params model; `run_compute` validates arguments with it.
RequestParams = ApplyOperatorParams


def run_compute(
    arguments: Mapping[str, object],
    *,
    registry: ScriptRegistry,
    repo_root: Path,
    active: LoadedArtifact,
    run_id: str = "run_compute",
    store: ArtifactStore | None = None,
) -> AnalyticsCall:
    """Derive one new column on the active table, or refuse inside the envelope."""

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
