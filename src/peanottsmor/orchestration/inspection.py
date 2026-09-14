"""`inspect_artifact`: the phase-guarded entry to a table's shape.

The projection itself lives in `evidence/projection.py`; what this module adds
is the rule about *when* it may be read. `inspect_artifact` is absent from
`RECIPE_EXECUTION` on purpose: a recipe that looks at the produced table while
computing can adapt its own answer to its own output, and there is then nothing
independent left for a verifier to recompute against.

The guard is here rather than at the call sites so there is one place to read
the rule from, and one place a test can attack.
"""

from __future__ import annotations

from ..contracts import ActiveArtifactRef, Phase
from ..evidence import ArtifactStore
from ..evidence.projection import ArtifactProjection, project_artifact
from .phases import require_action_allowed


def inspect_artifact(
    *, artifact_store: ArtifactStore, artifact: ActiveArtifactRef, phase: Phase
) -> ArtifactProjection:
    """Return the projection of `artifact`, if `phase` permits the read."""

    require_action_allowed(phase, "inspect_artifact")
    return project_artifact(artifact_store, artifact)
