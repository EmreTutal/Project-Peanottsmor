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

from collections.abc import Mapping, Sequence
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..contracts import (
    AskClarification,
    ClarificationRequest,
    ExecutePlannedStep,
    FinishInconclusive,
    FinishVerifiedLimitation,
    NextAction,
    RecipePlanStep,
    RequestPlanRevision,
    RunBudget,
    ScriptRef,
    SynthesizeVerifiedClaims,
    ToolName,
    ToolPlanStep,
    VerificationReport,
)
from ..contracts.plan import CompiledPlanStep
from .refusal import explain_refusal

MAX_PLAN_STEPS = 8

CompletionOutcome = Literal[
    "verified_answer",
    "verified_limitation",
    "unverified_failure",
]


class PlanCompilationError(RuntimeError):
    """Raised when a selection cannot become a plan."""

    def __init__(self, reason_code: str, message: str) -> None:
        super().__init__(message)
        self.reason_code = reason_code


class CompiledPlan(BaseModel):
    """A plan revision. Revising never edits the previous one; it makes a new one."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str = Field(min_length=1)
    plan_version: int = Field(default=1, ge=1)
    parent_plan_version: int | None = None
    steps: tuple[CompiledPlanStep, ...] = Field(
        min_length=1, max_length=MAX_PLAN_STEPS
    )
    requirement_ids: tuple[str, ...] = Field(min_length=1)

    def next_step(
        self, completed_step_ids: tuple[str, ...]
    ) -> RecipePlanStep | ToolPlanStep | None:
        """Return the first step that has not run yet."""
        for step in self.steps:
            if step.step_id not in completed_step_ids:
                return step
        return None


class PlanTemplate(BaseModel):
    """What a registered recipe contributes to a plan when the model picks it.

    Existing templates omit ``steps`` and compile to one ``RecipePlanStep``.
    An explicit ``steps`` tuple is for tests and later Q17–Q19 workflows.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    script_ref: ScriptRef
    requires_active_artifact: bool
    satisfies_requirement_ids: tuple[str, ...] = Field(min_length=1)
    verifier_ids: tuple[str, ...] = Field(min_length=1)
    steps: tuple[CompiledPlanStep, ...] | None = None


#: Plans the runtime knows how to build. The first slice has one step each; Q03
#: adds the only multi-step entry, and it arrives here rather than from a model.
PLAN_TEMPLATES: dict[str, PlanTemplate] = {
    "build_registered_series_table": PlanTemplate(
        script_ref=ScriptRef(
            script_id="build_registered_series_table", version="1.0.0"
        ),
        requires_active_artifact=False,
        satisfies_requirement_ids=("R_registered_series_table",),
        verifier_ids=(
            "flexible_series.registered_table",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "onboard_external_monthly_series": PlanTemplate(
        script_ref=ScriptRef(
            script_id="onboard_external_monthly_series", version="1.0.0"
        ),
        requires_active_artifact=False,
        satisfies_requirement_ids=("R_external_monthly_series_table",),
        verifier_ids=(
            "flexible_series.external_table",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    # T02 (narrow): one operator on the active table. `operator.lineage_intact`
    # is not bound -- the published rows are the parent's plus one column, not
    # the operator table's -- and the three `continuation.*` checks carry its
    # guarantees (`verification/operator_continuation.py`). All five
    # recomputations are listed; the four the operation did not run report
    # NOT_APPLICABLE, and the claim renderer requires the one it did to PASS.
    "apply_operator_to_active_table": PlanTemplate(
        script_ref=ScriptRef(
            script_id="apply_operator_to_active_table", version="1.0.0"
        ),
        requires_active_artifact=True,
        satisfies_requirement_ids=("R_operator_continuation_column",),
        verifier_ids=(
            "continuation.parent_preserved",
            "continuation.inputs_match_parent",
            "operator.ratio_recomputed",
            "operator.pct_change_recomputed",
            "operator.delta_recomputed",
            "operator.rebase_index_recomputed",
            "operator.deflate_recomputed",
            "continuation.matches_operator",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    # Faz 2a: registered catalog series appended to the active table by month.
    # The parent is checked by the same preservation rule as an operator
    # continuation, reading the evidence's `added_columns`; the values by an
    # independent lakehouse re-read.
    "append_catalog_series_to_active_table": PlanTemplate(
        script_ref=ScriptRef(
            script_id="append_catalog_series_to_active_table", version="1.0.0"
        ),
        requires_active_artifact=True,
        satisfies_requirement_ids=("R_appended_catalog_series",),
        verifier_ids=(
            "continuation.parent_preserved",
            "append.catalog_values",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    # Faz 3: a confirmed external series joined to the active table under an
    # explicit alignment policy. The window check replaces plain parent
    # preservation because `intersection` legitimately drops parent rows.
    "append_external_series_to_active_table": PlanTemplate(
        script_ref=ScriptRef(
            script_id="append_external_series_to_active_table", version="1.0.0"
        ),
        requires_active_artifact=True,
        satisfies_requirement_ids=("R_appended_external_series",),
        verifier_ids=(
            "continuation.parent_window_preserved",
            "append.external_values",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "analyze_province_sector_concentration": PlanTemplate(
        script_ref=ScriptRef(
            script_id="analyze_province_sector_concentration", version="1.0.0"
        ),
        requires_active_artifact=False,
        satisfies_requirement_ids=("R_province_sector_concentration",),
        verifier_ids=(
            "province_sector_concentration.panel_coverage",
            "province_sector_concentration.share_concentration",
            "province_sector_concentration.endpoint_rankings",
            "province_sector_concentration.robustness_claims",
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
    "extract_bddk_monthly_web": PlanTemplate(
        script_ref=ScriptRef(script_id="extract_bddk_monthly_web", version="1.0.0"),
        requires_active_artifact=False,
        satisfies_requirement_ids=("R_web_bddk_stock_flow_limitation",),
        verifier_ids=(
            "web_bddk.document_integrity",
            "web_bddk.period_cells",
            "web_bddk.measure_semantics",
            "common.evidence_binding",
        ),
    ),
    "analyze_bist_gold_web": PlanTemplate(
        script_ref=ScriptRef(script_id="analyze_bist_gold_web", version="1.0.0"),
        requires_active_artifact=False,
        satisfies_requirement_ids=("R_web_bist_gold_table",),
        verifier_ids=(
            "web_bist.document_period",
            "web_bist.fields_and_units",
            "web_bist.evds_alignment",
            "web_bist.direction_recomputed",
            "web_bist.extraction_recomputed",
            "common.evidence_binding",
            "common.series_binding",
        ),
    ),
    "reconcile_ocr_credit_web": PlanTemplate(
        script_ref=ScriptRef(script_id="reconcile_ocr_credit_web", version="1.0.0"),
        requires_active_artifact=False,
        satisfies_requirement_ids=("R_web_ocr_credit_reconciliation",),
        verifier_ids=(
            "web_ocr.document_integrity",
            "web_ocr.labels_periods_units",
            "web_ocr.lakehouse_reconciliation",
            "web_ocr.percent_change_recomputed",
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


def _wrap_recipe_step(
    *,
    script_ref: ScriptRef,
    arguments: dict[str, object],
    template: PlanTemplate,
) -> RecipePlanStep:
    """Wrap one registered recipe as the compiled step existing tests read."""

    return RecipePlanStep(
        step_kind="recipe",
        step_id=f"step_1_{script_ref.script_id}",
        script_ref=template.script_ref,
        arguments=arguments,
        output_key="table_artifact_ref",
        requires_active_artifact=template.requires_active_artifact,
        satisfies_requirement_ids=template.satisfies_requirement_ids,
        verifier_ids=template.verifier_ids,
    )


def _parse_compiled_step(raw: object) -> RecipePlanStep | ToolPlanStep:
    if isinstance(raw, (RecipePlanStep, ToolPlanStep)):
        return raw
    if not isinstance(raw, Mapping):
        raise PlanCompilationError(
            "unknown_step_kind", "Plan adımı çözümlenemedi"
        )
    kind = raw.get("step_kind")
    if kind not in {"recipe", "tool"}:
        raise PlanCompilationError(
            "unknown_step_kind",
            f"Bilinmeyen adım türü: {kind!r}",
        )
    try:
        if kind == "recipe":
            return RecipePlanStep.model_validate(raw)
        return ToolPlanStep.model_validate(raw)
    except ValidationError as exc:
        if kind == "tool":
            raise PlanCompilationError(
                "unregistered_tool",
                "Kayıtlı olmayan araç adı plan adımında kullanılamaz",
            ) from exc
        raise PlanCompilationError(
            "unregistered_script",
            "Kayıtlı olmayan script plan adımında kullanılamaz",
        ) from exc


def _binding_graph_has_cycle(
    steps: Sequence[RecipePlanStep | ToolPlanStep],
) -> bool:
    edges = {
        step.step_id: tuple(binding.source_step_id for binding in step.input_bindings)
        for step in steps
    }
    white, gray, black = 0, 1, 2
    colour = {step.step_id: white for step in steps}

    def visit(node: str) -> bool:
        colour[node] = gray
        for nxt in edges.get(node, ()):
            if nxt not in colour:
                continue
            if colour[nxt] == gray:
                return True
            if colour[nxt] == white and visit(nxt):
                return True
        colour[node] = black
        return False

    return any(colour[node] == white and visit(node) for node in colour)


def validate_compiled_plan(plan: CompiledPlan) -> None:
    """Refuse an ill-formed compiled plan. Reason codes are stable."""

    steps = plan.steps
    if len(steps) > MAX_PLAN_STEPS:
        raise PlanCompilationError(
            "too_many_steps",
            f"Plan en fazla {MAX_PLAN_STEPS} adım taşıyabilir",
        )
    ids = [step.step_id for step in steps]
    if len(ids) != len(set(ids)):
        raise PlanCompilationError(
            "duplicate_step_id",
            "Plan yinelenen adım kimliği taşıyor",
        )
    index_by_id = {step.step_id: index for index, step in enumerate(steps)}
    known_tools = frozenset(get_args(ToolName))
    for index, step in enumerate(steps):
        kind = getattr(step, "step_kind", None)
        if kind not in {"recipe", "tool"}:
            raise PlanCompilationError(
                "unknown_step_kind",
                f"{step.step_id!r} bilinmeyen adım türü taşıyor",
            )
        if kind == "recipe":
            template = PLAN_TEMPLATES.get(step.script_ref.script_id)
            if template is None or template.script_ref != step.script_ref:
                raise PlanCompilationError(
                    "unregistered_script",
                    f"{step.script_ref.script_id}@{step.script_ref.version} "
                    "kayıtlı plan şablonu değil",
                )
        else:
            if step.tool_name not in known_tools:
                raise PlanCompilationError(
                    "unregistered_tool",
                    f"{step.tool_name!r} kayıtlı bir kamu aracı değil",
                )
        for binding in step.input_bindings:
            if binding.source_step_id not in index_by_id:
                raise PlanCompilationError(
                    "invalid_input_binding",
                    f"{step.step_id!r} var olmayan adıma bağlanıyor",
                )
            source_index = index_by_id[binding.source_step_id]
            if source_index == index:
                raise PlanCompilationError(
                    "plan_cycle",
                    f"{step.step_id!r} kendisine bağlanıyor",
                )
            if source_index > index:
                raise PlanCompilationError(
                    "forward_reference",
                    f"{step.step_id!r} sonraki bir adıma bağlanıyor",
                )
            source = steps[source_index]
            if binding.source_key != source.output_key:
                raise PlanCompilationError(
                    "invalid_input_binding",
                    f"{step.step_id!r} kaynağın bildirmediği çıktıya bağlanıyor",
                )
    if _binding_graph_has_cycle(steps):
        raise PlanCompilationError("plan_cycle", "Plan adımları döngü oluşturuyor")


def compile_typed_plan(
    *,
    run_id: str,
    steps: Sequence[object],
    requirement_ids: tuple[str, ...],
    plan_version: int = 1,
    parent_plan_version: int | None = None,
) -> CompiledPlan:
    """Validate an explicit typed-step plan. Used by tests and later workflows."""

    if len(steps) > MAX_PLAN_STEPS:
        raise PlanCompilationError(
            "too_many_steps",
            f"Plan en fazla {MAX_PLAN_STEPS} adım taşıyabilir",
        )
    parsed = tuple(_parse_compiled_step(step) for step in steps)
    try:
        plan = CompiledPlan(
            run_id=run_id,
            plan_version=plan_version,
            parent_plan_version=parent_plan_version,
            steps=parsed,
            requirement_ids=requirement_ids,
        )
    except ValidationError as exc:
        raise PlanCompilationError(
            "unknown_step_kind",
            "Plan adımları derlenemedi",
        ) from exc
    validate_compiled_plan(plan)
    return plan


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
    if template.steps is not None:
        bound: list[RecipePlanStep | ToolPlanStep] = []
        for step in template.steps:
            if (
                step.step_kind == "recipe"
                and step.script_ref == template.script_ref
            ):
                bound.append(step.model_copy(update={"arguments": dict(arguments)}))
            else:
                bound.append(step)
        return compile_typed_plan(
            run_id=run_id,
            steps=bound,
            requirement_ids=template.satisfies_requirement_ids,
            plan_version=plan_version,
            parent_plan_version=parent_plan_version,
        )
    step = _wrap_recipe_step(
        script_ref=script_ref, arguments=arguments, template=template
    )
    plan = CompiledPlan(
        run_id=run_id,
        plan_version=plan_version,
        parent_plan_version=parent_plan_version,
        steps=(step,),
        requirement_ids=template.satisfies_requirement_ids,
    )
    validate_compiled_plan(plan)
    return plan


def recipe_step_for_payload(plan: CompiledPlan) -> RecipePlanStep:
    """The recipe whose payload finish must verify. Tool steps are skipped."""

    recipes = [step for step in plan.steps if step.step_kind == "recipe"]
    if not recipes:
        raise PlanCompilationError(
            "unregistered_script",
            "Doğrulanacak kayıtlı tarif adımı yok",
        )
    return recipes[-1]


def completion_outcome(report: VerificationReport) -> CompletionOutcome:
    """Distinguish verified answers from verified limitations and unverified failures."""

    if report.verified_limitation_code:
        return "verified_limitation"
    if report.blocking_failure_codes or not report.safe_to_synthesize:
        return "unverified_failure"
    return "verified_answer"


def dispatch_recorded_tool_step(
    step: ToolPlanStep,
    *,
    prior_outputs: Mapping[str, Mapping[str, object]],
) -> dict[str, object]:
    """Record a tool step's bounded arguments and output pointer. No live I/O."""

    known_tools = frozenset(get_args(ToolName))
    if step.tool_name not in known_tools:
        raise PlanCompilationError(
            "unregistered_tool",
            f"{step.tool_name!r} kayıtlı bir kamu aracı değil",
        )
    bound_arguments = dict(step.arguments)
    input_pointer_hashes: list[str] = []
    for binding in step.input_bindings:
        source = prior_outputs.get(binding.source_step_id)
        if source is None or binding.source_key not in source:
            raise PlanCompilationError(
                "invalid_input_binding",
                f"{step.step_id!r} önceki adımın çıktısına bağlanamıyor",
            )
        pointer = source[binding.source_key]
        bound_arguments[binding.target_argument] = pointer
        input_pointer_hashes.append(f"{binding.source_step_id}:{pointer}")
    return {
        "tool_name": step.tool_name,
        "arguments": bound_arguments,
        "output_key": step.output_key,
        "output_pointer": f"{step.step_id}:{step.output_key}",
        "input_pointer_hashes": tuple(input_pointer_hashes),
    }


def next_graph_node_after_step(
    plan: CompiledPlan,
    completed_step_ids: tuple[str, ...],
    *,
    still_running: bool,
) -> Literal["execute_step", "finish", "end"]:
    """Route after a typed step without consulting a model."""

    if not still_running:
        return "end"
    if plan.next_step(completed_step_ids) is not None:
        return "execute_step"
    return "finish"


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
    answer. A verified limitation is not an unverified failure.
    """

    if report.verified_limitation_code:
        return FinishVerifiedLimitation(
            limitation_code=report.verified_limitation_code,
            detail_tr=explain_refusal(report.verified_limitation_code),
        )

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
