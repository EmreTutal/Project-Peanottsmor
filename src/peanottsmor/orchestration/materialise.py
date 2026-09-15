"""`lakehouse`: the phase-guarded entry to a materialised table.

The tool itself lives in `tools/lakehouse.py`; what this module adds is the rule
about *when* it may run and, separately, when it may **write**. `inspection.py`
is the model: the guard sits in one place so there is one rule to read and one
place a test can attack.

`ALLOWED_ACTIONS` already permits `lakehouse` in two phases, and they want
different things from it:

* `SERIES_GROUNDING` is exploration. The question there is whether a series
  exists, is usable and covers the months asked for -- and the honest answer to
  many of those is a refusal. A grounding call that published would leave a
  version directory behind for every rejected idea, and worse, an artifact id a
  later step could cite as though it were planned output.
* `RECIPE_EXECUTION` is where a table is produced in order to be used, so that
  is the only phase allowed to publish.

The split is enforced here rather than trusted to callers, because the failure
it prevents is invisible: a run that published during grounding would look
perfectly normal until someone asked which step produced `v0001`.
"""

from __future__ import annotations

from pathlib import Path

from ..contracts import ActiveArtifactRef, Phase, SeriesMeta
from ..evidence import ArtifactStore
from ..tools import LakehouseCall, LakehouseToolRequest, run_lakehouse
from .phases import PhaseViolation, require_action_allowed

#: The only phase that may write a table version.
PUBLISHING_PHASE = Phase.RECIPE_EXECUTION


def materialise_series(
    *,
    request: LakehouseToolRequest,
    catalog: tuple[SeriesMeta, ...],
    repo_root: Path,
    phase: Phase,
    run_id: str,
    artifact_store: ArtifactStore | None = None,
    parent: ActiveArtifactRef | None = None,
) -> LakehouseCall:
    """Run the Lakehouse tool under this phase's rules.

    Refusals from the catalog come back inside the `ToolResult`, as they do from
    the tool. A phase violation does not: asking for a write in the wrong phase
    is our own protocol error, not something the planner can repair, and the
    envelope is not the place to make it look routine.
    """

    require_action_allowed(phase, "lakehouse")
    if artifact_store is not None and phase is not PUBLISHING_PHASE:
        raise PhaseViolation(
            f"lakehouse yalnızca {PUBLISHING_PHASE.value!r} fazında tablo "
            f"yayımlayabilir; {phase.value!r} fazında yayım istendi"
        )
    return run_lakehouse(
        request,
        catalog=catalog,
        repo_root=repo_root,
        store=artifact_store,
        run_id=run_id,
        parent=parent,
    )
