"""The action catalogue: what one compiled plan step is allowed to be.

Today a plan step can only be a registered recipe or one of seven public tool
names, and everything else a step needs to be safe -- which artifact type it
consumes, which it produces, what it may cost, whether it needs the user, what
must hold after it ran, and what happens when it fails -- is spread across
`orchestration/phases.py`, `orchestration/engine.py`, the approval policy and
the recipe definitions. Six tables that have to agree, and nothing that makes
them.

`ActionSpec` is that one table. It executes nothing: it declares the contract a
step must satisfy, so the plan compiler can refuse a step before a runtime
discovers the problem. The registry itself, and the checks that bind these
declarations back to the phase guard, the script registry and the verifier
registry, live in `orchestration/actions.py`.

Two field groups deserve their names:

* `inputs` and `output` are typed with `ArtifactKind`, not with argument names.
  An action says *what kind of thing* it takes, so binding one step to another
  is a type check rather than a string match. `BindingSourceKey` in `plan.py`
  is the older, narrower spelling of the same idea; the four names it already
  uses are kept identical here so folding the two together is a rename and not
  a remap.
* `recoveries` is a closed, per-failure-code table. A model never picks a
  recovery; it reads one off here or the run stops. An action with no entry for
  a failure code has no recovery, and that is the honest default.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .approval import DecisionKind
from .run import Phase
from .script import ScriptRef
from .tool import InternalActionName, ToolName

#: Every kind of thing a step may hand to another step. The first four
#: spellings are `plan.BindingSourceKey` verbatim; the rest are the types the
#: acquisition and analysis chain needs and today has nowhere to declare.
ArtifactKind = Literal[
    "candidate_id",
    "document_artifact_ref",
    #: Legacy spelling, kept so existing plans and tests still name their type.
    #: New actions produce `verified_dataset_ref` instead.
    "extraction_artifact_ref",
    "table_artifact_ref",
    "series_ref_list",
    "verified_dataset_ref",
    "analysis_artifact_ref",
    "verified_fact_bundle",
    "published_answer",
]

#: Artifact kinds nothing consumes, because the run ends holding them.
TERMINAL_ARTIFACT_KINDS: frozenset[str] = frozenset({"published_answer"})

#: The nine actions a compiled plan may be built from.
PlanActionName = Literal[
    "acquire_from_adapter",
    "fetch_url",
    "extract_dataset",
    "resolve_catalog",
    "build_table",
    "append_series",
    "apply_analysis",
    "verify_result",
    "render_answer",
]

#: What a step spends. `external_*` is the only class allowed to leave the
#: machine, which is what makes the approval and retry rules checkable.
CostClass = Literal["free", "local_compute", "external_call", "external_heavy"]

#: Named postconditions an action promises. Closed rather than free text, so a
#: later step can bind each one to an actual check instead of reading prose.
PostconditionId = Literal[
    "output_pointer_present",
    "row_limit_respected",
    "source_policy_allowed",
    "quality_status_pass",
    "catalog_status_ready",
    "grain_matches_target",
    "parent_columns_preserved",
    "verification_report_clean",
    "claims_bound_to_verified_values",
]


class ToolBackend(BaseModel):
    """The action runs as one public tool at the agent-visible boundary."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["tool"] = "tool"
    tool_name: ToolName


class InternalBackend(BaseModel):
    """The action runs as one internal orchestrator action, never as a tool."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["internal"] = "internal"
    action_name: InternalActionName


class RecipeBackend(BaseModel):
    """The action runs as one registered recipe, dispatched via `run_recipe`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["recipe"] = "recipe"
    script_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")


class RuntimeBackend(BaseModel):
    """The action is the runtime's own work: no tool, no recipe, no model.

    Verification and answer publication are decided by code that already runs
    between steps. They are listed as actions anyway, because a plan that could
    not name them would have no way to say a step must be verified before the
    next one reads it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["runtime"] = "runtime"
    stage: Literal["verification", "synthesis"]


ActionBackend = Annotated[
    ToolBackend | InternalBackend | RecipeBackend | RuntimeBackend,
    Field(discriminator="kind"),
]


class ActionInput(BaseModel):
    """One argument an action accepts, and the artifact kind it must carry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    argument: str = Field(min_length=1, pattern=r"^[a-z][a-z0-9_]*$")
    kind: ArtifactKind
    required: bool = True


#: What the runtime does with one named failure of one action. `stop` and
#: `ask_user` carry no candidate by design: neither hands the choice back to a
#: model, and a candidate on them would be an invitation to.
RecoveryStrategy = Literal[
    "stop",
    "ask_user",
    "insert_action",
    "single_remediation",
]


class ActionRecovery(BaseModel):
    """At most one bounded move per failure code. No code, no recovery."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    failure_code: str = Field(min_length=1, pattern=r"^[a-z][a-z0-9_.]*$")
    strategy: RecoveryStrategy
    #: Only for `insert_action`: the action to plan before retrying this one.
    insert_action: PlanActionName | None = None
    #: Only for `single_remediation`: the exact registered script to run.
    remediation: ScriptRef | None = None

    @model_validator(mode="after")
    def _candidate_matches_strategy(self) -> "ActionRecovery":
        if self.strategy == "insert_action":
            if self.insert_action is None:
                raise ValueError(
                    f"{self.failure_code!r}: insert_action stratejisi bir aksiyon adı gerektirir"
                )
            if self.remediation is not None:
                raise ValueError(
                    f"{self.failure_code!r}: insert_action stratejisi remediation taşıyamaz"
                )
            return self
        if self.strategy == "single_remediation":
            if self.remediation is None:
                raise ValueError(
                    f"{self.failure_code!r}: single_remediation stratejisi bir ScriptRef gerektirir"
                )
            if self.insert_action is not None:
                raise ValueError(
                    f"{self.failure_code!r}: single_remediation stratejisi insert_action taşıyamaz"
                )
            return self
        if self.insert_action is not None or self.remediation is not None:
            raise ValueError(
                f"{self.failure_code!r}: {self.strategy!r} stratejisi aday taşıyamaz"
            )
        return self


class ActionSpec(BaseModel):
    """One action's full contract: types, cost, approval, postconditions, recovery."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    action_name: PlanActionName
    description_tr: str = Field(min_length=20)
    #: Every concrete thing this action may run as. More than one entry means
    #: the action is a family; the compiler picks the backend, never the model.
    backends: tuple[ActionBackend, ...] = Field(min_length=1)

    inputs: tuple[ActionInput, ...] = ()
    output: ArtifactKind

    allowed_phases: tuple[Phase, ...] = Field(min_length=1)

    cost_class: CostClass
    #: Rows this action may produce. `None` means the action produces no table.
    max_rows: int | None = Field(default=None, ge=1)
    #: Calls that leave the machine. Must be zero unless the cost class says
    #: otherwise, so a "free" action cannot quietly grow a network dependency.
    max_external_calls: int = Field(default=0, ge=0)

    #: The approval this action needs before it runs. `None` means none.
    approval: DecisionKind | None = None

    #: Registered verifiers this action must pass. Recipe families declare
    #: theirs per recipe, so this stays empty for them.
    verifier_ids: tuple[str, ...] = ()
    postconditions: tuple[PostconditionId, ...] = Field(min_length=1)

    recoveries: tuple[ActionRecovery, ...] = ()

    @model_validator(mode="after")
    def _internally_consistent(self) -> "ActionSpec":
        arguments = [item.argument for item in self.inputs]
        if len(arguments) != len(set(arguments)):
            raise ValueError(f"{self.action_name!r} yinelenen girdi argümanı taşıyor")

        external = self.cost_class in ("external_call", "external_heavy")
        if external and self.max_external_calls < 1:
            raise ValueError(
                f"{self.action_name!r} dış çağrı sınıfında ama max_external_calls sıfır"
            )
        if not external and self.max_external_calls:
            raise ValueError(
                f"{self.action_name!r} dış çağrı sınıfında değil ama dış çağrı bütçesi istiyor"
            )
        if external and self.approval is None:
            raise ValueError(
                f"{self.action_name!r} dışarıya çıkıyor ama hiçbir onay türü bildirmiyor"
            )

        if len(set(self.allowed_phases)) != len(self.allowed_phases):
            raise ValueError(f"{self.action_name!r} yinelenen faz bildiriyor")
        if len(set(self.verifier_ids)) != len(self.verifier_ids):
            raise ValueError(f"{self.action_name!r} yinelenen verifier bildiriyor")
        if len(set(self.postconditions)) != len(self.postconditions):
            raise ValueError(f"{self.action_name!r} yinelenen postcondition bildiriyor")

        codes = [item.failure_code for item in self.recoveries]
        if len(codes) != len(set(codes)):
            raise ValueError(
                f"{self.action_name!r} aynı hata kodu için birden fazla kurtarma taşıyor"
            )
        for recovery in self.recoveries:
            if recovery.insert_action == self.action_name:
                raise ValueError(
                    f"{self.action_name!r} kurtarma olarak kendisini planlıyor"
                )
        return self

    def input_kind(self, argument: str) -> ArtifactKind | None:
        """The artifact kind `argument` accepts, or None if it accepts none."""
        for item in self.inputs:
            if item.argument == argument:
                return item.kind
        return None

    def recovery_for(self, failure_code: str) -> ActionRecovery | None:
        """The one registered recovery for `failure_code`, or None."""
        for recovery in self.recoveries:
            if recovery.failure_code == failure_code:
                return recovery
        return None
