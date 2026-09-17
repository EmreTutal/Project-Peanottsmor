"""Plan compilation and the decision table, as plain functions.

Nothing here imports LangGraph, touches the filesystem or calls a model. The W2
adapter turns these decisions into graph edges; keeping them pure is what lets
every route be tested without a runtime.

Two boundaries matter:

* The model never writes a plan. It picks one registered recipe and its
  arguments; `compile_plan` expands that choice using a template stored in code,
  so a step can only exist if a developer declared it.
* The model never picks the recovery. `decide` reads the failure code from the
  verification report and looks up at most one registered remediation. A code
  with no entry ends the run rather than inviting a guess.
"""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import (
    AskClarification,
    ClarificationRequest,
    ExecutePlannedStep,
    FinishInconclusive,
    NextAction,
    RequestPlanRevision,
    RunBudget,
    ScriptRef,
    SynthesizeVerifiedClaims,
    VerificationReport,
)
from .refusal import explain_refusal


class PlanCompilationError(RuntimeError):
    """Raised when a selection cannot become a plan."""

    def __init__(self, reason_code: str, message: str) -> None:
        super().__init__(message)
        self.reason_code = reason_code


class CompiledStep(BaseModel):
    """One unit of work, already bound to the verifiers that will judge it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    step_id: str = Field(min_length=1)
    script_ref: ScriptRef
    arguments: dict[str, object] = Field(default_factory=dict)
    requires_active_artifact: bool = False
    satisfies_requirement_ids: tuple[str, ...] = Field(min_length=1)
    #: A step with no verifier could never be judged, so the type forbids one.
    verifier_ids: tuple[str, ...] = Field(min_length=1)


class CompiledPlan(BaseModel):
    """A plan revision. Revising never edits the previous one; it makes a new one."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str = Field(min_length=1)
    plan_version: int = Field(default=1, ge=1)
    parent_plan_version: int | None = None
    steps: tuple[CompiledStep, ...] = Field(min_length=1, max_length=4)
    requirement_ids: tuple[str, ...] = Field(min_length=1)

    def next_step(self, completed_step_ids: tuple[str, ...]) -> CompiledStep | None:
        """Return the first step that has not run yet."""
        for step in self.steps:
            if step.step_id not in completed_step_ids:
                return step
        return None


class PlanTemplate(BaseModel):
    """What a registered recipe contributes to a plan when the model picks it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    script_ref: ScriptRef
    requires_active_artifact: bool
    satisfies_requirement_ids: tuple[str, ...] = Field(min_length=1)
    verifier_ids: tuple[str, ...] = Field(min_length=1)


#: Plans the runtime knows how to build. The first slice has one step each; Q03
#: adds the only multi-step entry, and it arrives here rather than from a model.
PLAN_TEMPLATES: dict[str, PlanTemplate] = {
    "analyze_province_sector_concentration": PlanTemplate(
        script_ref=ScriptRef(
            script_id="analyze_province_sector_concentration", version="1.0.0"
        ),
        requires_active_artifact=False,
        satisfies_requirement_ids=("R_province_sector_concentration_table",),
        verifier_ids=(
            "province_sector_concentration.panel_shape",
            "province_sector_concentration.shares_hhi",
            "province_sector_concentration.change_contributions",
            "province_sector_concentration.ranking_ties",
            "province_sector_concentration.units_population_claims",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "analyze_province_real_per_capita_growth": PlanTemplate(
        script_ref=ScriptRef(
            script_id="analyze_province_real_per_capita_growth", version="1.0.0"
        ),
        requires_active_artifact=False,
        satisfies_requirement_ids=("R_province_real_per_capita_growth_ranking",),
        verifier_ids=(
            "province_real_growth.panel_endpoints",
            "province_real_growth.deflation_growth",
            "province_real_growth.ranking_ties",
            "province_real_growth.robustness_claims",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "analyze_province_credit_deposit": PlanTemplate(
        script_ref=ScriptRef(
            script_id="analyze_province_credit_deposit", version="1.0.0"
        ),
        requires_active_artifact=False,
        satisfies_requirement_ids=("R_province_credit_deposit_ranking",),
        verifier_ids=(
            "province_credit_deposit.panel_shape",
            "province_credit_deposit.arithmetic_units",
            "province_credit_deposit.ranking_ties",
            "province_credit_deposit.map_claim_semantics",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "analyze_consumer_loan_composition": PlanTemplate(
        script_ref=ScriptRef(
            script_id="analyze_consumer_loan_composition", version="1.0.0"
        ),
        requires_active_artifact=False,
        satisfies_requirement_ids=("R_consumer_loan_composition_table",),
        verifier_ids=(
            "consumer_loan.year_end_shape",
            "consumer_loan.denominator_reconciliation",
            "consumer_loan.arithmetic",
            "consumer_loan.ranking",
            "consumer_loan.semantics",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "analyze_housing_credit_rate": PlanTemplate(
        script_ref=ScriptRef(script_id="analyze_housing_credit_rate", version="1.0.0"),
        requires_active_artifact=False,
        satisfies_requirement_ids=("R_housing_credit_rate_table",),
        verifier_ids=(
            "housing.row_count",
            "housing.month_keys",
            "housing.rate_counters",
            "housing.nominal_warning",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "deflate_housing_credit": PlanTemplate(
        script_ref=ScriptRef(script_id="deflate_housing_credit", version="1.0.0"),
        requires_active_artifact=True,
        satisfies_requirement_ids=("R_real_housing_credit_column",),
        verifier_ids=(
            "deflate.columns_preserved",
            "deflate.row_keys_preserved",
            "deflate.base_month_identity",
            "deflate.reference_month_matches_request",
            "deflate.real_vs_nominal_direction",
            "deflate.index_base",
            # Q02 reaches its numbers through `deflate@1.0.0` now, so two more
            # checks became possible and both are bound: one redoes the
            # division from the operator's own record, the other proves the
            # column that was published is the one the operator produced.
            # Between them they close the seam the migration opened -- a
            # correctly computed column mapped onto the wrong rows would
            # otherwise pass every check above.
            "operator.deflate_recomputed",
            "deflate.matches_operator",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "append_mortgaged_sales_share": PlanTemplate(
        script_ref=ScriptRef(
            script_id="append_mortgaged_sales_share", version="1.0.0"
        ),
        requires_active_artifact=True,
        satisfies_requirement_ids=("R_mortgaged_sales_share_column",),
        verifier_ids=(
            "mortgage_share.columns_preserved",
            "mortgage_share.row_keys_preserved",
            "mortgage_share.arithmetic",
            "mortgage_share.rate_down_relation",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    # The two pipeline recipes. Their bodies are fixed operator compositions and
    # their published rows are the composed table's own, which is what lets the
    # `operator.*` checks see what was actually published. `lineage_intact` is
    # first in both lists on purpose: the value checks each assume the table
    # kept its source columns and recorded its steps, and it is what
    # establishes that.
    "housing_credit_share": PlanTemplate(
        script_ref=ScriptRef(script_id="housing_credit_share", version="1.0.0"),
        requires_active_artifact=False,
        satisfies_requirement_ids=("R_housing_credit_share_table",),
        verifier_ids=(
            "operator.lineage_intact",
            "operator.ratio_recomputed",
            "operator.delta_recomputed",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "append_housing_price_index": PlanTemplate(
        script_ref=ScriptRef(
            script_id="append_housing_price_index", version="1.0.0"
        ),
        requires_active_artifact=True,
        satisfies_requirement_ids=("R_housing_price_index_column",),
        verifier_ids=(
            "housing_price_index.columns_preserved",
            "housing_price_index.row_keys_preserved",
            "housing_price_index.source_values",
            "housing_price_index.summary",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "analyze_credit_deposit_ratio": PlanTemplate(
        script_ref=ScriptRef(
            script_id="analyze_credit_deposit_ratio", version="1.0.0"
        ),
        requires_active_artifact=False,
        satisfies_requirement_ids=("R_credit_deposit_ratio_table",),
        verifier_ids=(
            "operator.lineage_intact",
            "operator.ratio_recomputed",
            "operator.delta_recomputed",
            "banking_ratio.summary",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "analyze_nonperforming_loan_ratio": PlanTemplate(
        script_ref=ScriptRef(
            script_id="analyze_nonperforming_loan_ratio", version="1.0.0"
        ),
        requires_active_artifact=False,
        satisfies_requirement_ids=("R_nonperforming_loan_ratio_table",),
        verifier_ids=(
            "operator.lineage_intact",
            "operator.ratio_recomputed",
            "operator.delta_recomputed",
            "banking_ratio.summary",
            "banking_ratio.npl_decomposition",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "real_housing_credit_index": PlanTemplate(
        script_ref=ScriptRef(script_id="real_housing_credit_index", version="1.0.0"),
        requires_active_artifact=False,
        satisfies_requirement_ids=("R_real_housing_credit_index_table",),
        verifier_ids=(
            "operator.lineage_intact",
            "operator.deflate_recomputed",
            "operator.rebase_index_recomputed",
            "operator.pct_change_recomputed",            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "change_point": PlanTemplate(
        script_ref=ScriptRef(script_id="change_point", version="1.0.0"),
        requires_active_artifact=True,
        satisfies_requirement_ids=("R_change_points",),
        verifier_ids=(
            "change_point.recompute",
            "change_point.parent_columns_unchanged",
            "change_point.regime_column_wellformed",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "anomaly": PlanTemplate(
        script_ref=ScriptRef(script_id="anomaly", version="1.0.0"),
        requires_active_artifact=True,
        satisfies_requirement_ids=("R_anomalies",),
        verifier_ids=(
            "anomaly.recompute",
            "anomaly.parent_columns_unchanged",
            "anomaly.flag_column_wellformed",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "lagged_association": PlanTemplate(
        script_ref=ScriptRef(script_id="lagged_association", version="1.0.0"),
        requires_active_artifact=True,
        satisfies_requirement_ids=("R_lagged_association",),
        verifier_ids=(
            "causality.recompute",
            "causality.table_unchanged",
            "causality.vocabulary",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
}


#: At most one automatic recovery per failure code. An empty table is the honest
#: state of the first slice: `transform_real_credit_hpi` is registered only when
#: Q03 lands, and a code absent from here stops the run.
FAILURE_REMEDIATIONS: Mapping[str, ScriptRef] = {}


#: Failures only the user can settle. These never auto-remediate.
CLARIFIABLE_FAILURE_CODES: frozenset[str] = frozenset(
    {
        "explicit_constraint_unbound",
        "ambiguous_reference_month",
        "missing_active_artifact",
        "conflicting_entity",
    }
)


def validate_remediations(
    remediations: Mapping[str, ScriptRef],
    known_script_refs: frozenset[tuple[str, str]],
) -> None:
    """Reject a remediation table that points outside the registry or loops.

    Called at startup so a dangling or self-referential recovery is a boot
    failure rather than a surprise in the middle of a run.
    """

    for failure_code, candidate in remediations.items():
        if (candidate.script_id, candidate.version) not in known_script_refs:
            raise PlanCompilationError(
                "unknown_remediation",
                f"{failure_code!r} kaydı registry'de olmayan script'e işaret ediyor: "
                f"{candidate.script_id}@{candidate.version}",
            )
        if candidate.script_id in CLARIFIABLE_FAILURE_CODES:
            raise PlanCompilationError(
                "remediation_cycle",
                f"{failure_code!r} kullanıcı tercihine bağlı bir koda çözüm bağlıyor",
            )


def compile_plan(
    *,
    run_id: str,
    script_ref: ScriptRef,
    arguments: dict[str, object],
    has_active_artifact: bool,
    plan_version: int = 1,
    parent_plan_version: int | None = None,
) -> CompiledPlan:
    """Expand one registered selection into a plan the validator can accept."""

    template = PLAN_TEMPLATES.get(script_ref.script_id)
    if template is None:
        raise PlanCompilationError(
            "unsupported_question",
            f"{script_ref.script_id!r} için kayıtlı plan şablonu yok",
        )
    if template.script_ref != script_ref:
        raise PlanCompilationError(
            "script_not_registered",
            f"{script_ref.script_id}@{script_ref.version} kayıtlı sürüm değil "
            f"(beklenen {template.script_ref.version})",
        )
    if template.requires_active_artifact and not has_active_artifact:
        raise PlanCompilationError(
            "missing_active_artifact",
            f"{script_ref.script_id!r} aktif tablo gerektiriyor",
        )
    step = CompiledStep(
        step_id=f"step_1_{script_ref.script_id}",
        script_ref=template.script_ref,
        arguments=arguments,
        requires_active_artifact=template.requires_active_artifact,
        satisfies_requirement_ids=template.satisfies_requirement_ids,
        verifier_ids=template.verifier_ids,
    )
    return CompiledPlan(
        run_id=run_id,
        plan_version=plan_version,
        parent_plan_version=parent_plan_version,
        steps=(step,),
        requirement_ids=template.satisfies_requirement_ids,
    )


def _stop(reason_code: str, detail_tr: str) -> FinishInconclusive:
    return FinishInconclusive(reason_code=reason_code, detail_tr=detail_tr)


def decide(
    *,
    report: VerificationReport,
    plan: CompiledPlan,
    budget: RunBudget,
    completed_step_ids: tuple[str, ...] = (),
    report_ids: tuple[str, ...] = (),
    uncovered_requirement_ids: tuple[str, ...] = (),
    pending_clarification: ClarificationRequest | None = None,
    remediations: Mapping[str, ScriptRef] = FAILURE_REMEDIATIONS,
) -> NextAction:
    """Choose what happens after one verified attempt.

    The order is fixed and never consults a model. Blocking failures are handled
    before progress, so a run cannot walk past a failed check on its way to an
    answer.
    """

    if report.blocking_failure_codes:
        return _decide_after_failure(
            report=report,
            budget=budget,
            pending_clarification=pending_clarification,
            remediations=remediations,
            uncovered_requirement_ids=uncovered_requirement_ids,
        )

    pending_step = plan.next_step(completed_step_ids)
    if pending_step is not None:
        if budget.remaining("script_executions") <= 0:
            return _stop("budget_exhausted", explain_refusal("budget_exhausted"))
        return ExecutePlannedStep(step_id=pending_step.step_id)

    if uncovered_requirement_ids:
        # The uncovered requirement ids stay out of `detail_tr`: they name
        # internal gates, and the asker needs why-we-stopped, not which gate.
        return _stop("data_limitation", explain_refusal("data_limitation"))

    return SynthesizeVerifiedClaims(report_ids=(*report_ids, report.report_id))


def _decide_after_failure(
    *,
    report: VerificationReport,
    budget: RunBudget,
    pending_clarification: ClarificationRequest | None,
    remediations: Mapping[str, ScriptRef],
    uncovered_requirement_ids: tuple[str, ...],
) -> NextAction:
    failure_code = report.blocking_failure_codes[0]

    if failure_code in CLARIFIABLE_FAILURE_CODES:
        if pending_clarification is None:
            return _stop(
                "no_registered_remediation",
                explain_refusal("no_registered_remediation"),
            )
        if budget.remaining("clarification_rounds") <= 0:
            return _stop(
                "budget_exhausted",
                explain_refusal("clarification_budget_exhausted"),
            )
        return AskClarification(request=pending_clarification)

    candidate = remediations.get(failure_code)
    if candidate is None:
        # `failure_code` stays out of the text: it names a verifier rule, and
        # a rule id is not something the asker can act on.
        return _stop(
            "no_registered_remediation",
            explain_refusal("no_registered_remediation"),
        )
    if budget.remaining("plan_revisions") <= 0:
        return _stop(
            "budget_exhausted", explain_refusal("revision_budget_exhausted")
        )
    return RequestPlanRevision(
        report_id=report.report_id,
        failure_code=failure_code,
        candidate=candidate,
        remaining_requirement_ids=uncovered_requirement_ids,
    )
