"""Public ``compute`` tool for typed operations on the active table."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..analytics.compute import (
    PLAN_VERIFIER_IDS,
    REQUIREMENT_ID,
    SCRIPT_REF,
    ApplyOperatorParams,
    Operation,
    Predicate,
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

#: A model turn costs about ninety seconds and an operator a few milliseconds,
#: so a chain the model already knows (ratio, then its monthly change) should
#: cost one turn. Four keeps a single observation readable and bounds the work
#: one step can discard when a late operation is refused.
MAX_BATCH_OPERATIONS = 4
_FLAT_FIELDS = (
    "operation",
    "column",
    "other_column",
    "base_period",
    "output_column",
    "predicate",
    "null_policy",
)


class ComputeToolParams(BaseModel):
    """What the model may send to `compute`: one flat operation, exactly as
    before, or `operations`, an ordered list of those same flat objects.

    This is only the envelope. Every operation is still validated, executed,
    verified and published one at a time through `ApplyOperatorParams` and
    `run_compute`; the list adds no operator and no shortcut around a verifier.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation: Operation | None = None
    column: str | None = Field(default=None, min_length=1)
    other_column: str | None = Field(default=None, min_length=1)
    base_period: str | None = None
    output_column: str | None = Field(default=None, min_length=1)
    predicate: Predicate | None = None
    null_policy: Literal["propagate", "false", "true"] | None = None
    operations: tuple[ApplyOperatorParams, ...] | None = Field(
        default=None, min_length=1, max_length=MAX_BATCH_OPERATIONS
    )

    @model_validator(mode="after")
    def _one_form_only(self) -> "ComputeToolParams":
        flat = {name: getattr(self, name) for name in _FLAT_FIELDS if getattr(self, name) is not None}
        if self.operations is not None:
            if flat:
                raise ValueError(
                    "operations cannot be combined with " + ", ".join(sorted(flat))
                )
            return self
        if self.operation is None:
            raise ValueError("operation or operations is required")
        # The single form keeps the exact rules it always had.
        ApplyOperatorParams.model_validate(
            self.model_dump(mode="json", exclude_none=True, exclude={"operations"})
        )
        return self


def split_compute_operations(arguments: Mapping[str, object]) -> tuple[dict[str, object], ...]:
    """The flat argument object of each operation, in order.

    Raises `pydantic.ValidationError` when the envelope or any one operation is
    not valid, so a bad list is refused before the first operation runs.
    """

    params = ComputeToolParams.model_validate(dict(arguments))
    if params.operations is None:
        return (dict(arguments),)
    return tuple(item.model_dump(mode="json", exclude_none=True) for item in params.operations)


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
