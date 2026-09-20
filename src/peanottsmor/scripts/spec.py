"""Typed registry entries and execution context for internal scripts.

`docs/SCRIPT_REGISTRY_PLANI.md` declares `script_id` a single namespace for
primitives, recipes **and operators**, so operators register here rather than in
a second book. What separates them is `kind`, and what `kind` really decides is
the handler's shape: a recipe reads the world through an `ExecutionContext` and
returns a payload with an answer in it; an operator reads nothing, takes the
table it was handed and returns the table plus one column.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import (
    ActiveArtifactRef,
    DerivedTable,
    EvidenceGrade,
    ExecutionStatus,
    RecipePayload,
    ScriptRef,
    ToolName,
    VerifiedValue,
)


DomainId = Literal["core", "finance"]
InputKind = Literal[
    "catalog",
    "active_artifact",
    "external_source",
    "active_external_source",
    "web_document",
    "step_table",
]


def canonical_json(payload: object) -> str:
    """Stable human-readable JSON shared without importing the script registry."""

    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        indent=2,
        allow_nan=False,
        separators=(",", ": "),
    ) + "\n"


class ScriptSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["recipe", "operator", "workflow"] = "recipe"
    script_ref: ScriptRef
    name_tr: str = Field(min_length=3)
    description_tr: str = Field(min_length=20)
    lifecycle: Literal["stable"] = "stable"
    audience: Literal["planner"] = "planner"
    result_contract: Literal["ScriptResult"] = "ScriptResult"
    allowed_phases: tuple[Literal["recipe_execution"], ...] = Field(min_length=1)
    parameters_schema: dict[str, object]
    public_tool: ToolName | None
    domain: DomainId
    input_kind: InputKind
    capability_categories: tuple[str, ...]
    requires_active_artifact: bool = False


@dataclass(frozen=True)
class ExecutionContext:
    repo_root: Path
    active_artifact: ActiveArtifactRef | None = None
    active_rows: tuple[dict[str, str], ...] | None = None
    active_producer: ScriptRef | None = None
    active_evidence: dict[str, object] | None = None


ScriptHandler = Callable[[BaseModel, ExecutionContext], RecipePayload]
VerifiedValueExtractor = Callable[
    [object, frozenset[str]],
    tuple[dict[str, int | float | str | bool], dict[str, str]],
]


@dataclass(frozen=True)
class ClaimMaterial:
    """A recipe-owned answer before the shared publication checks run."""

    answer_tr: str
    used_value_names: tuple[str, ...]
    caveats_tr: tuple[str, ...]
    grade: EvidenceGrade = EvidenceGrade.DESCRIPTIVE


ClaimRenderer = Callable[[dict[str, VerifiedValue], RecipePayload], ClaimMaterial]
ClaimVerifierSelector = Callable[[RecipePayload], frozenset[str]]
CaveatProvider = Callable[[RecipePayload], tuple[str, ...]]

#: An operator's handler. The return is `OperatorOutcome`
#: (`analytics/operators/base.py`) and is spelled `object` here because naming
#: it would make this module import the package that imports it.
OperatorHandler = Callable[[BaseModel, DerivedTable], object]


@dataclass(frozen=True)
class RegisteredScript:
    spec: ScriptSpec
    params_model: type[BaseModel]
    handler: ScriptHandler


@dataclass(frozen=True)
class RecipeDefinition(RegisteredScript):
    """One recipe's registration and plan contract, declared beside its code.

    Faz 4.2 moves the runtime away from three independent script-id switches.
    The definition is the single source for execution, planning, verification
    value extraction and answer rendering.  A recipe cannot register with a
    placeholder or a missing publication contract.
    """

    requirement_ids: tuple[str, ...]
    verifier_ids: tuple[str, ...]
    verified_value_extractor: VerifiedValueExtractor
    claim_renderer: ClaimRenderer
    caveat_provider: CaveatProvider
    capability_categories: tuple[str, ...]
    claimable_statuses: frozenset[ExecutionStatus] = frozenset({ExecutionStatus.OK})
    claim_verifier_selector: ClaimVerifierSelector | None = None

    def __post_init__(self) -> None:
        if self.spec.kind != "recipe":
            raise ValueError("RecipeDefinition requires a recipe ScriptSpec")
        if not self.requirement_ids or len(set(self.requirement_ids)) != len(
            self.requirement_ids
        ):
            raise ValueError("RecipeDefinition requires unique requirement ids")
        if not self.verifier_ids or len(set(self.verifier_ids)) != len(self.verifier_ids):
            raise ValueError("RecipeDefinition requires unique verifier ids")
        expected_schema = self.params_model.model_json_schema(mode="validation")
        if self.spec.parameters_schema != expected_schema:
            raise ValueError("RecipeDefinition parameter schema does not match params_model")
        if not callable(self.handler):
            raise ValueError("RecipeDefinition handler must be callable")
        if not callable(self.verified_value_extractor):
            raise ValueError("RecipeDefinition verified-value extractor must be callable")
        if not callable(self.claim_renderer):
            raise ValueError("RecipeDefinition claim renderer must be callable")
        if not callable(self.caveat_provider):
            raise ValueError("RecipeDefinition caveat provider must be callable")
        if not self.capability_categories or any(
            not item.strip() for item in self.capability_categories
        ):
            raise ValueError("RecipeDefinition capability categories must be non-empty")
        if self.spec.capability_categories != self.capability_categories:
            raise ValueError(
                "RecipeDefinition capability categories must match its selector spec"
            )
        if not self.claimable_statuses:
            raise ValueError("RecipeDefinition claimable statuses must be non-empty")
        if self.claim_verifier_selector is not None and not callable(
            self.claim_verifier_selector
        ):
            raise ValueError("RecipeDefinition claim verifier selector must be callable")

    def claim_verifier_ids(self, payload: RecipePayload) -> frozenset[str]:
        if self.claim_verifier_selector is not None:
            return self.claim_verifier_selector(payload)
        return frozenset(self.verifier_ids)


def recipe_definition(
    *,
    script_ref: ScriptRef,
    name_tr: str,
    description_tr: str,
    params_model: type[BaseModel],
    handler: ScriptHandler,
    requirement_ids: tuple[str, ...],
    verifier_ids: tuple[str, ...],
    verified_value_extractor: VerifiedValueExtractor,
    claim_renderer: ClaimRenderer,
    caveat_provider: CaveatProvider,
    capability_categories: tuple[str, ...],
    public_tool: ToolName,
    domain: DomainId,
    input_kind: InputKind,
    claimable_statuses: frozenset[ExecutionStatus] = frozenset({ExecutionStatus.OK}),
    claim_verifier_selector: ClaimVerifierSelector | None = None,
    requires_active_artifact: bool = False,
) -> RecipeDefinition:
    """Build a strict colocated definition without repeating the JSON schema."""

    return RecipeDefinition(
        spec=ScriptSpec(
            script_ref=script_ref,
            name_tr=name_tr,
            description_tr=description_tr,
            allowed_phases=("recipe_execution",),
            parameters_schema=params_model.model_json_schema(mode="validation"),
            public_tool=public_tool,
            domain=domain,
            input_kind=input_kind,
            capability_categories=capability_categories,
            requires_active_artifact=requires_active_artifact,
        ),
        params_model=params_model,
        handler=handler,
        requirement_ids=requirement_ids,
        verifier_ids=verifier_ids,
        verified_value_extractor=verified_value_extractor,
        claim_renderer=claim_renderer,
        caveat_provider=caveat_provider,
        capability_categories=capability_categories,
        claimable_statuses=claimable_statuses,
        claim_verifier_selector=claim_verifier_selector,
    )


@dataclass(frozen=True)
class RegisteredOperator:
    """Same book, different handler shape.

    Kept as a separate dataclass rather than a union-typed `handler` field on
    `RegisteredScript`, so a caller that reaches for `.handler` on a recipe
    cannot be silently handed an operator's -- the two take different second
    arguments and the mistake would only surface at call time.
    """

    spec: ScriptSpec
    params_model: type[BaseModel]
    handler: OperatorHandler


@dataclass(frozen=True)
class RegisteredWorkflow:
    """A bounded multi-step workflow: selectable, but never executed as one handler.

    The model may pick it and fill its closed parameters (a window). What runs is
    decided here, in code: `build_steps` turns the validated parameters into
    registered recipe plan steps, each verified and published before the next
    one reads it. Hiding the steps inside one composite handler would be a fixed
    pipeline recipe, not orchestration; this keeps every step its own verified
    artifact version.

    `build_steps` returns `RecipePlanStep`s and is typed `object` here for the
    same reason `OperatorHandler` is: naming the type would make this module
    import the orchestration package that imports it.
    """

    spec: ScriptSpec
    params_model: type[BaseModel]
    build_steps: Callable[[BaseModel], tuple[object, ...]]
    requirement_ids: tuple[str, ...]


class ScriptExecutionError(RuntimeError):
    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
