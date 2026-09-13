"""Identity and result envelope for versioned internal scripts."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .execution import ExecutionResult


SCRIPT_ID_PATTERN = r"^[a-z][a-z0-9_]*$"
SEMVER_PATTERN = r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$"


class ScriptRef(BaseModel):
    """Exact internal script identity used by plans and replay."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    script_id: str = Field(
        pattern=SCRIPT_ID_PATTERN,
        description="Stable internal script id, for example 'resample'.",
    )
    version: str = Field(
        pattern=SEMVER_PATTERN,
        description="Exact semantic version, for example '1.0.0'.",
    )


class ScriptResult(ExecutionResult):
    """Result of one primitive, recipe or operator-command execution."""

    script_ref: ScriptRef
