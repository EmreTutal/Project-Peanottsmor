"""Session, budget, verification and next-action contracts for the L3 engine.

Three rules are expressed as types here rather than as prose:

1. A run cannot loop. `RunBudget` counts every scarce move and refuses the one
   that would exceed it, so a stuck run ends as `inconclusive` instead of
   spending the API quota.
2. The model does not decide whether a step succeeded. `VerificationReport`
   computes `safe_to_continue` and `safe_to_synthesize` from its own checks;
   both fields are derived, never supplied.
3. The model does not choose freely what happens next. `NextAction` is a closed
   union, and the only variant that names a script carries a candidate the
   runtime produced.
"""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .common import AssertionStatus
from .evidence import VerifiedValue
from .mvp import ActiveArtifactRef, RecipePayload
from .script import ScriptRef


JsonScalar = str | int | float | bool | None


def verification_subject_sha256(payload: RecipePayload) -> str:
    """Bind verification to the material result, excluding renderer-owned prose.

    Recipe answer text and warnings are not evidence for a claim. The renderer
    replaces that text and supplies mandatory caveats. Its attached metadata is
    excluded so rendering the same verified payload twice remains idempotent.
    """

    renderer_fields = {"verification", "claims", "verified_values", "renderer_version", "grade"}
    material = {
        "script_ref": payload.result.script_ref.model_dump(mode="json"),
        "status": payload.result.status.value,
        "summary": payload.result.summary,
        "table_rows": payload.table_rows,
        "evidence": {
            key: value for key, value in payload.evidence.items()
            if key not in renderer_fields
        },
        "evidence_ids": payload.result.evidence_ids,
        "sources": payload.result.sources,
    }
    encoded = json.dumps(
        material, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()

#: Verdict fields the runtime computes; supplying one is refused.
_DERIVED_VERDICT_FIELDS = (
    "blocking_failure_codes",
    "safe_to_continue",
    "safe_to_synthesize",
)


def execution_fingerprint(
    script_ref: ScriptRef,
    arguments: dict[str, object],
    input_artifact_hashes: tuple[str, ...] = (),
) -> str:
    """Identify one exact unit of work: same script, arguments and inputs.

    A run refuses to execute the same fingerprint twice. That is what stops a
    model from proposing the same call again after it failed and quietly
    building an invisible loop. Arguments are serialised canonically so key
    order never produces two fingerprints for one call.
    """

    payload = json.dumps(
        {
            "script_id": script_ref.script_id,
            "version": script_ref.version,
            "arguments": arguments,
            "input_artifact_hashes": sorted(input_artifact_hashes),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class BudgetExceeded(RuntimeError):
    """Raised when a move would pass a declared limit."""

    def __init__(self, limit_name: str, limit: int) -> None:
        super().__init__(f"{limit_name} bütçesi aşıldı (sınır: {limit})")
        self.limit_name = limit_name
        self.limit = limit


class RunBudget(BaseModel):
    """Hard limits for one run, with the spend recorded alongside them.

    Defaults are the first-slice numbers from the L3 plan. `spend` raises rather
    than clamping: a caller that would exceed a limit has to decide what to do,
    and the only supported answer in this slice is to stop.
    """

    model_config = ConfigDict(extra="forbid")

    max_script_executions: int = Field(default=4, ge=1)
    max_plan_revisions: int = Field(default=2, ge=1)
    max_selector_logical_calls: int = Field(default=1, ge=1)
    max_clarification_rounds: int = Field(default=1, ge=0)
    max_runtime_seconds: int = Field(default=45, ge=1)

    script_executions: int = Field(default=0, ge=0)
    #: The first plan is revision one, so a run starts having spent one.
    plan_revisions: int = Field(default=1, ge=0)
    selector_logical_calls: int = Field(default=0, ge=0)
    clarification_rounds: int = Field(default=0, ge=0)

    #: Fingerprints already executed in this run; each may appear once.
    spent_fingerprints: tuple[str, ...] = ()

    def remaining(self, limit_name: str) -> int:
        """Return how many more times `limit_name` may be spent."""
        return getattr(self, f"max_{limit_name}") - getattr(self, limit_name)

    def spend(self, limit_name: str, amount: int = 1) -> "RunBudget":
        """Return a new budget with `limit_name` advanced, or raise."""
        limit = getattr(self, f"max_{limit_name}")
        used = getattr(self, limit_name) + amount
        if used > limit:
            raise BudgetExceeded(limit_name, limit)
        return self.model_copy(update={limit_name: used})

    def spend_execution(self, fingerprint: str) -> "RunBudget":
        """Charge one script execution, refusing a repeat of the same work."""
        if fingerprint in self.spent_fingerprints:
            raise BudgetExceeded("same_execution_fingerprint", 1)
        advanced = self.spend("script_executions")
        return advanced.model_copy(
            update={"spent_fingerprints": (*self.spent_fingerprints, fingerprint)}
        )


class ConfirmedFact(BaseModel):
    """Something the user stated or chose. A model guess never becomes one."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    field_name: str = Field(min_length=1)
    value: JsonScalar
    source_clarification_id: str | None = None


class SessionState(BaseModel):
    """What survives between turns: the active table and any pending question.

    Large results are not here. The active artifact is a pointer, and it only
    moves forward when a run completes safely, so an inconclusive run cannot
    destroy the last good table.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    session_id: str = Field(min_length=1)
    revision: int = Field(default=0, ge=0)
    active_artifact: ActiveArtifactRef | None = None
    pending_run_id: str | None = None
    last_completed_run_id: str | None = None
    confirmed_facts: tuple[ConfirmedFact, ...] = ()
    updated_at_utc: str | None = None


class ClarificationChoice(BaseModel):
    """One typed option. The first slice never re-reads free text with the LLM."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    choice_id: str = Field(min_length=1)
    label_tr: str = Field(min_length=1)
    binds_field: str = Field(min_length=1)
    binds_value: JsonScalar


class ClarificationRequest(BaseModel):
    """One concrete question, bound to the fields its answer resolves."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    clarification_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    question_tr: str = Field(min_length=1)
    reason_code: Literal[
        "missing_period",
        "conflicting_entity",
        "unclear_measure",
        "missing_reference_month",
        "ambiguous_reference_month",
        "missing_active_artifact",
    ]
    resolves_fields: tuple[str, ...] = Field(min_length=1)
    choices: tuple[ClarificationChoice, ...] = ()
    #: Stored as a hash and usable once; never a guessable sequence number.
    resume_token_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def _choices_must_bind_declared_fields(self) -> "ClarificationRequest":
        for choice in self.choices:
            if choice.binds_field not in self.resolves_fields:
                raise ValueError(
                    f"{choice.choice_id!r} seçeneği bildirilmemiş alana bağlanıyor: "
                    f"{choice.binds_field!r}"
                )
        return self


class ClarificationAnswer(BaseModel):
    """The user's reply, joined back to the same run."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    clarification_id: str = Field(min_length=1)
    resume_token: str = Field(min_length=1)
    selected_choice_id: str | None = None
    free_text_tr: str | None = None

    @model_validator(mode="after")
    def _exactly_one_answer_form(self) -> "ClarificationAnswer":
        if bool(self.selected_choice_id) == bool(self.free_text_tr):
            raise ValueError("Tam olarak bir seçim veya bir serbest metin gerekir")
        return self


class VerificationCheck(BaseModel):
    """One check. `expected_rule` says what was required, in words."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    check_id: str = Field(min_length=1)
    verifier_id: str = Field(min_length=1)
    requirement_id: str | None = None
    status: AssertionStatus
    severity: Literal["blocking", "warning"]
    failure_code: str | None = None
    observed: JsonScalar = None
    expected_rule: str = Field(min_length=1)
    evidence_refs: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _failure_code_accompanies_a_failure(self) -> "VerificationCheck":
        unmet = self.status in (AssertionStatus.FAILED, AssertionStatus.NOT_TESTABLE)
        if unmet and self.severity == "blocking" and not self.failure_code:
            raise ValueError(
                f"{self.check_id!r} bloke ediyor ama failure_code taşımıyor"
            )
        if self.status is AssertionStatus.PASSED and self.failure_code:
            raise ValueError(f"{self.check_id!r} geçti ama failure_code taşıyor")
        return self


class VerificationReport(BaseModel):
    """The verdict on one attempt, derived from its own checks.

    `safe_to_continue` and `safe_to_synthesize` are computed here. A model may
    describe a report; it may not assert that one passed, so these fields reject
    any supplied value. NOT_TESTABLE counts as blocking: a check that could not
    run is never treated as a check that passed.
    """

    model_config = ConfigDict(extra="forbid")

    report_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    attempt_id: str = Field(min_length=1)
    checks: tuple[VerificationCheck, ...] = Field(min_length=1)
    covered_requirement_ids: tuple[str, ...] = ()
    eligible_remediations: tuple[ScriptRef, ...] = ()
    script_ref: ScriptRef | None = None
    subject_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    verified_values: tuple[VerifiedValue, ...] = ()
    blocking_failure_codes: tuple[str, ...] = ()
    safe_to_continue: bool = False
    safe_to_synthesize: bool = False

    @model_validator(mode="before")
    @classmethod
    def _derive_verdict(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        supplied = sorted(name for name in _DERIVED_VERDICT_FIELDS if name in data)
        if supplied:
            raise ValueError(
                "Doğrulama hükmü hesaplanır, verilmez: " + ", ".join(supplied)
            )
        parsed = [
            item if isinstance(item, VerificationCheck) else VerificationCheck(**item)
            for item in data.get("checks") or ()
        ]
        blocking = tuple(
            check.failure_code
            for check in parsed
            if check.severity == "blocking"
            and check.status in (AssertionStatus.FAILED, AssertionStatus.NOT_TESTABLE)
            and check.failure_code
        )
        clean = not blocking
        return {
            **data,
            "blocking_failure_codes": blocking,
            "safe_to_continue": clean,
            "safe_to_synthesize": clean,
        }


class ExecutePlannedStep(BaseModel):
    """Run the next step of the plan the validator already accepted."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    action: Literal["execute_planned_step"] = "execute_planned_step"
    step_id: str = Field(min_length=1)


class RequestPlanRevision(BaseModel):
    """Apply the one registered remediation for a blocking failure.

    The candidate comes from the registry, not from the model, so this action
    cannot introduce a script the runtime did not offer.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    action: Literal["request_plan_revision"] = "request_plan_revision"
    report_id: str = Field(min_length=1)
    failure_code: str = Field(min_length=1)
    candidate: ScriptRef
    remaining_requirement_ids: tuple[str, ...] = ()


class AskClarification(BaseModel):
    """Stop and ask the user exactly one question."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    action: Literal["ask_clarification"] = "ask_clarification"
    request: ClarificationRequest


class SynthesizeVerifiedClaims(BaseModel):
    """Render the answer from values that already passed verification."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    action: Literal["synthesize_verified_claims"] = "synthesize_verified_claims"
    report_ids: tuple[str, ...] = Field(min_length=1)


class FinishInconclusive(BaseModel):
    """Stop without a claim, naming the gate that stayed shut."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    action: Literal["finish_inconclusive"] = "finish_inconclusive"
    reason_code: Literal[
        "budget_exhausted",
        "no_registered_remediation",
        "data_limitation",
        "plan_cannot_be_validated",
        "unsupported_question",
    ]
    detail_tr: str = Field(min_length=1)


NextAction = Annotated[
    ExecutePlannedStep
    | RequestPlanRevision
    | AskClarification
    | SynthesizeVerifiedClaims
    | FinishInconclusive,
    Field(discriminator="action"),
]
