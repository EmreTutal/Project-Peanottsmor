"""Every route through the decision table, without a graph or a model.

The point of these tests is that the engine is boring and total: for any
verification report and budget there is exactly one next action, and none of
them is "ask the model what to do".
"""

from __future__ import annotations

import unittest

from peanottsmor.contracts import (
    ClarificationChoice,
    ClarificationRequest,
    InputBinding,
    RecipePlanStep,
    RunBudget,
    ScriptRef,
    ToolPlanStep,
    VerificationReport,
)
from peanottsmor.contracts.common import AssertionStatus
from peanottsmor.orchestration.engine import (
    CLARIFIABLE_FAILURE_CODES,
    FAILURE_REMEDIATIONS,
    PLAN_TEMPLATES,
    PlanCompilationError,
    compile_plan,
    compile_typed_plan,
    completion_outcome,
    decide,
    dispatch_recorded_tool_step,
    next_graph_node_after_step,
    validate_remediations,
)
from peanottsmor.scripts.registry import build_registry


Q01 = ScriptRef(script_id="analyze_housing_credit_rate", version="1.0.0")
Q02 = ScriptRef(script_id="deflate_housing_credit", version="1.0.0")
GROWTH_TRANSFORM = ScriptRef(script_id="transform_real_credit_hpi", version="1.0.0")
LEVEL_FAILURE = "level_analysis_requires_growth_transform"


def _report(*, failure_code: str | None = None) -> VerificationReport:
    check: dict[str, object] = {
        "check_id": "c1",
        "verifier_id": "v1",
        "expected_rule": "Tablo 60 satır taşımalı",
        "severity": "blocking",
        "status": AssertionStatus.PASSED,
    }
    if failure_code is not None:
        check |= {"status": AssertionStatus.FAILED, "failure_code": failure_code}
    return VerificationReport(
        report_id="vr_1", run_id="run_1", attempt_id="att_1", checks=(check,)
    )


def _clarification() -> ClarificationRequest:
    return ClarificationRequest(
        clarification_id="clar_1",
        run_id="run_1",
        question_tr="Hangi ayın fiyatlarıyla hesaplayalım?",
        reason_code="ambiguous_reference_month",
        resolves_fields=("base_month",),
        choices=(
            ClarificationChoice(
                choice_id="m_2024_06",
                label_tr="2024 Haziran",
                binds_field="base_month",
                binds_value="2024-06",
            ),
        ),
        resume_token_sha256="b" * 64,
    )


def _q01_plan():
    return compile_plan(
        run_id="run_1",
        script_ref=Q01,
        arguments={"start_month": "2021-01", "end_month": "2025-12"},
        has_active_artifact=False,
    )


class PlanCompilationTests(unittest.TestCase):
    def test_templates_and_registry_never_drift(self) -> None:
        registered = {
            (spec.script_ref.script_id, spec.script_ref.version)
            for spec in build_registry().descriptors()
        }
        templated = {
            (template.script_ref.script_id, template.script_ref.version)
            for template in PLAN_TEMPLATES.values()
        }
        self.assertEqual(registered, templated)

    def test_every_step_is_bound_to_at_least_one_verifier(self) -> None:
        for template in PLAN_TEMPLATES.values():
            self.assertTrue(template.verifier_ids, template.script_ref.script_id)

    def test_a_selection_becomes_a_single_step_plan(self) -> None:
        plan = _q01_plan()
        self.assertEqual(len(plan.steps), 1)
        self.assertEqual(plan.plan_version, 1)
        self.assertEqual(plan.steps[0].script_ref, Q01)
        self.assertEqual(plan.steps[0].arguments["end_month"], "2025-12")
        self.assertEqual(plan.steps[0].step_kind, "recipe")
        self.assertIsInstance(plan.steps[0], RecipePlanStep)
        self.assertEqual(plan.steps[0].step_id, "step_1_analyze_housing_credit_rate")

    def test_a_continuation_recipe_needs_the_active_table(self) -> None:
        with self.assertRaises(PlanCompilationError) as refused:
            compile_plan(
                run_id="run_1",
                script_ref=Q02,
                arguments={"base_month": "2024-06"},
                has_active_artifact=False,
            )
        self.assertEqual(refused.exception.reason_code, "missing_active_artifact")
        compile_plan(
            run_id="run_1",
            script_ref=Q02,
            arguments={"base_month": "2024-06"},
            has_active_artifact=True,
        )

    def test_an_unregistered_script_or_version_cannot_become_a_plan(self) -> None:
        with self.assertRaises(PlanCompilationError) as unknown:
            compile_plan(
                run_id="run_1",
                script_ref=ScriptRef(script_id="make_it_up", version="1.0.0"),
                arguments={},
                has_active_artifact=False,
            )
        self.assertEqual(unknown.exception.reason_code, "unsupported_question")

        with self.assertRaises(PlanCompilationError) as wrong_version:
            compile_plan(
                run_id="run_1",
                script_ref=ScriptRef(script_id=Q01.script_id, version="9.9.9"),
                arguments={},
                has_active_artifact=False,
            )
        self.assertEqual(wrong_version.exception.reason_code, "script_not_registered")

    def test_a_revision_records_its_parent(self) -> None:
        plan = compile_plan(
            run_id="run_1",
            script_ref=Q01,
            arguments={},
            has_active_artifact=False,
            plan_version=2,
            parent_plan_version=1,
        )
        self.assertEqual((plan.plan_version, plan.parent_plan_version), (2, 1))


class CleanPathTests(unittest.TestCase):
    def test_a_pending_step_is_executed(self) -> None:
        action = decide(report=_report(), plan=_q01_plan(), budget=RunBudget())
        self.assertEqual(action.action, "execute_planned_step")
        self.assertEqual(action.step_id, "step_1_analyze_housing_credit_rate")

    def test_a_finished_plan_goes_to_synthesis_with_every_report(self) -> None:
        plan = _q01_plan()
        action = decide(
            report=_report(),
            plan=plan,
            budget=RunBudget(),
            completed_step_ids=(plan.steps[0].step_id,),
            report_ids=("vr_0",),
        )
        self.assertEqual(action.action, "synthesize_verified_claims")
        self.assertEqual(action.report_ids, ("vr_0", "vr_1"))

    def test_an_uncovered_requirement_blocks_synthesis(self) -> None:
        plan = _q01_plan()
        action = decide(
            report=_report(),
            plan=plan,
            budget=RunBudget(),
            completed_step_ids=(plan.steps[0].step_id,),
            uncovered_requirement_ids=("R_housing_credit_rate_table",),
        )
        self.assertEqual(action.action, "finish_inconclusive")
        self.assertEqual(action.reason_code, "data_limitation")

    def test_an_exhausted_execution_budget_stops_instead_of_running(self) -> None:
        action = decide(
            report=_report(),
            plan=_q01_plan(),
            budget=RunBudget(max_script_executions=1, script_executions=1),
        )
        self.assertEqual(action.action, "finish_inconclusive")
        self.assertEqual(action.reason_code, "budget_exhausted")


class FailurePathTests(unittest.TestCase):
    def test_a_blocking_failure_is_handled_before_any_progress(self) -> None:
        action = decide(
            report=_report(failure_code=LEVEL_FAILURE),
            plan=_q01_plan(),
            budget=RunBudget(),
        )
        self.assertNotEqual(action.action, "execute_planned_step")

    def test_an_unregistered_failure_code_stops_the_run(self) -> None:
        action = decide(
            report=_report(failure_code=LEVEL_FAILURE),
            plan=_q01_plan(),
            budget=RunBudget(),
        )
        self.assertEqual(action.action, "finish_inconclusive")
        self.assertEqual(action.reason_code, "no_registered_remediation")

    def test_a_registered_failure_code_applies_its_one_candidate(self) -> None:
        action = decide(
            report=_report(failure_code=LEVEL_FAILURE),
            plan=_q01_plan(),
            budget=RunBudget(),
            remediations={LEVEL_FAILURE: GROWTH_TRANSFORM},
        )
        self.assertEqual(action.action, "request_plan_revision")
        self.assertEqual(action.candidate, GROWTH_TRANSFORM)
        self.assertEqual(action.failure_code, LEVEL_FAILURE)

    def test_a_second_revision_is_refused(self) -> None:
        action = decide(
            report=_report(failure_code=LEVEL_FAILURE),
            plan=_q01_plan(),
            budget=RunBudget(max_plan_revisions=2, plan_revisions=2),
            remediations={LEVEL_FAILURE: GROWTH_TRANSFORM},
        )
        self.assertEqual(action.action, "finish_inconclusive")
        self.assertEqual(action.reason_code, "budget_exhausted")

    def test_a_user_decision_is_never_auto_remediated(self) -> None:
        action = decide(
            report=_report(failure_code="explicit_constraint_unbound"),
            plan=_q01_plan(),
            budget=RunBudget(),
            pending_clarification=_clarification(),
            remediations={"explicit_constraint_unbound": GROWTH_TRANSFORM},
        )
        self.assertEqual(action.action, "ask_clarification")
        self.assertEqual(action.request.clarification_id, "clar_1")

    def test_a_user_decision_without_a_prepared_question_stops(self) -> None:
        action = decide(
            report=_report(failure_code="conflicting_entity"),
            plan=_q01_plan(),
            budget=RunBudget(),
        )
        self.assertEqual(action.action, "finish_inconclusive")
        self.assertEqual(action.reason_code, "no_registered_remediation")

    def test_the_same_question_is_not_asked_twice(self) -> None:
        action = decide(
            report=_report(failure_code="ambiguous_reference_month"),
            plan=_q01_plan(),
            budget=RunBudget(max_clarification_rounds=1, clarification_rounds=1),
            pending_clarification=_clarification(),
        )
        self.assertEqual(action.action, "finish_inconclusive")
        self.assertEqual(action.reason_code, "budget_exhausted")


class RemediationTableTests(unittest.TestCase):
    def test_the_first_slice_registers_no_automatic_recovery(self) -> None:
        self.assertEqual(dict(FAILURE_REMEDIATIONS), {})

    def test_a_candidate_outside_the_registry_is_a_boot_failure(self) -> None:
        with self.assertRaises(PlanCompilationError) as refused:
            validate_remediations(
                {LEVEL_FAILURE: GROWTH_TRANSFORM},
                frozenset({(Q01.script_id, Q01.version)}),
            )
        self.assertEqual(refused.exception.reason_code, "unknown_remediation")

    def test_a_registered_candidate_passes_validation(self) -> None:
        validate_remediations(
            {LEVEL_FAILURE: GROWTH_TRANSFORM},
            frozenset({(GROWTH_TRANSFORM.script_id, GROWTH_TRANSFORM.version)}),
        )

    def test_clarifiable_codes_are_disjoint_from_the_remediation_table(self) -> None:
        self.assertFalse(CLARIFIABLE_FAILURE_CODES & set(FAILURE_REMEDIATIONS))


def _q01_recipe_step(**overrides: object) -> RecipePlanStep:
    template = PLAN_TEMPLATES[Q01.script_id]
    payload: dict[str, object] = {
        "step_kind": "recipe",
        "step_id": "step_recipe",
        "script_ref": Q01,
        "output_key": "table_artifact_ref",
        "satisfies_requirement_ids": template.satisfies_requirement_ids,
        "verifier_ids": template.verifier_ids,
    }
    payload.update(overrides)
    return RecipePlanStep(**payload)  # type: ignore[arg-type]


class TypedPlanValidationTests(unittest.TestCase):
    def test_unknown_step_kind_is_refused(self) -> None:
        with self.assertRaises(PlanCompilationError) as refused:
            compile_typed_plan(
                run_id="run_1",
                requirement_ids=("R_housing_credit_rate_table",),
                steps=[{"step_kind": "agent_chain", "step_id": "s1"}],
            )
        self.assertEqual(refused.exception.reason_code, "unknown_step_kind")

    def test_unregistered_tool_is_refused(self) -> None:
        with self.assertRaises(PlanCompilationError) as refused:
            compile_typed_plan(
                run_id="run_1",
                requirement_ids=("R_housing_credit_rate_table",),
                steps=[
                    {
                        "step_kind": "tool",
                        "step_id": "s1",
                        "tool_name": "invented_tool",
                        "output_key": "candidate_id",
                    }
                ],
            )
        self.assertEqual(refused.exception.reason_code, "unregistered_tool")

    def test_unregistered_script_is_refused(self) -> None:
        with self.assertRaises(PlanCompilationError) as refused:
            compile_typed_plan(
                run_id="run_1",
                requirement_ids=("R_x",),
                steps=[
                    RecipePlanStep(
                        step_id="s1",
                        script_ref=ScriptRef(script_id="make_it_up", version="1.0.0"),
                        satisfies_requirement_ids=("R_x",),
                        verifier_ids=("housing.row_count",),
                    )
                ],
            )
        self.assertEqual(refused.exception.reason_code, "unregistered_script")

    def test_a_forward_binding_is_refused(self) -> None:
        with self.assertRaises(PlanCompilationError) as refused:
            compile_typed_plan(
                run_id="run_1",
                requirement_ids=("R_housing_credit_rate_table",),
                steps=[
                    _q01_recipe_step(
                        step_id="s1",
                        input_bindings=(
                            InputBinding(
                                source_step_id="s2",
                                source_key="document_artifact_ref",
                                target_argument="document",
                            ),
                        ),
                    ),
                    ToolPlanStep(
                        step_id="s2",
                        tool_name="web_url",
                        output_key="document_artifact_ref",
                    ),
                ],
            )
        self.assertEqual(refused.exception.reason_code, "forward_reference")

    def test_a_self_binding_is_a_cycle(self) -> None:
        with self.assertRaises(PlanCompilationError) as refused:
            compile_typed_plan(
                run_id="run_1",
                requirement_ids=("R_housing_credit_rate_table",),
                steps=[
                    ToolPlanStep(
                        step_id="s1",
                        tool_name="web_search",
                        output_key="candidate_id",
                        input_bindings=(
                            InputBinding(
                                source_step_id="s1",
                                source_key="candidate_id",
                                target_argument="query",
                            ),
                        ),
                    )
                ],
            )
        self.assertEqual(refused.exception.reason_code, "plan_cycle")

    def test_a_typed_tool_then_recipe_plan_compiles(self) -> None:
        plan = compile_typed_plan(
            run_id="run_1",
            requirement_ids=("R_housing_credit_rate_table",),
            steps=[
                ToolPlanStep(
                    step_id="s_fetch",
                    tool_name="web_url",
                    output_key="document_artifact_ref",
                ),
                _q01_recipe_step(
                    step_id="s_recipe",
                    input_bindings=(
                        InputBinding(
                            source_step_id="s_fetch",
                            source_key="document_artifact_ref",
                            target_argument="document",
                        ),
                    ),
                ),
            ],
        )
        self.assertEqual(plan.next_step(()).step_id, "s_fetch")
        self.assertEqual(
            next_graph_node_after_step(plan, (), still_running=True),
            "execute_step",
        )
        self.assertEqual(
            next_graph_node_after_step(plan, ("s_fetch",), still_running=True),
            "execute_step",
        )
        self.assertEqual(
            next_graph_node_after_step(
                plan, ("s_fetch", "s_recipe"), still_running=True
            ),
            "finish",
        )

    def test_dispatch_recorded_tool_step_is_recorder_only(self) -> None:
        import inspect

        source = inspect.getsource(dispatch_recorded_tool_step)
        self.assertNotIn("SafeFetcher", source)
        self.assertNotIn("run_web_url", source)
        self.assertNotIn("run_web_search", source)
        recorded = dispatch_recorded_tool_step(
            ToolPlanStep(
                step_id="s_fetch",
                tool_name="web_url",
                output_key="document_artifact_ref",
            ),
            prior_outputs={},
        )
        self.assertEqual(recorded["tool_name"], "web_url")
        self.assertEqual(recorded["output_pointer"], "s_fetch:document_artifact_ref")
        self.assertNotIn("document_artifact", recorded)
        self.assertNotIn("artifact_id", recorded)


class VerifiedLimitationTests(unittest.TestCase):
    def _limitation_report(self) -> VerificationReport:
        return VerificationReport(
            report_id="vr_lim",
            run_id="run_1",
            attempt_id="att_1",
            checks=(
                {
                    "check_id": "stock_flow",
                    "verifier_id": "web_bddk.measure_semantics",
                    "expected_rule": "Stok serisinden akım türetilmez",
                    "severity": "blocking",
                    "status": AssertionStatus.FAILED,
                    "failure_code": "data_limitation_stock_flow",
                },
            ),
        )

    def test_decide_returns_verified_limitation_not_unverified_failure(self) -> None:
        report = self._limitation_report()
        self.assertEqual(completion_outcome(report), "verified_limitation")
        self.assertEqual(report.verified_limitation_code, "data_limitation_stock_flow")
        action = decide(report=report, plan=_q01_plan(), budget=RunBudget())
        self.assertEqual(action.action, "finish_verified_limitation")
        self.assertEqual(action.limitation_code, "data_limitation_stock_flow")

    def test_a_generic_blocking_failure_is_not_a_verified_limitation(self) -> None:
        report = _report(failure_code=LEVEL_FAILURE)
        self.assertEqual(completion_outcome(report), "unverified_failure")
        self.assertIsNone(report.verified_limitation_code)
        action = decide(report=report, plan=_q01_plan(), budget=RunBudget())
        self.assertEqual(action.action, "finish_inconclusive")
        self.assertEqual(action.reason_code, "no_registered_remediation")

    def test_not_testable_limitation_code_is_unverified(self) -> None:
        report = VerificationReport(
            report_id="vr_nt",
            run_id="run_1",
            attempt_id="att_1",
            checks=(
                {
                    "check_id": "stock_flow",
                    "verifier_id": "web_bddk.measure_semantics",
                    "expected_rule": "Stok serisinden akım türetilmez",
                    "severity": "blocking",
                    "status": AssertionStatus.NOT_TESTABLE,
                    "failure_code": "data_limitation_stock_flow",
                },
            ),
        )
        self.assertIsNone(report.verified_limitation_code)
        self.assertEqual(completion_outcome(report), "unverified_failure")

    def test_not_testable_check_blocks_otherwise_verified_limitation(self) -> None:
        report = VerificationReport(
            report_id="vr_mixed",
            run_id="run_1",
            attempt_id="att_1",
            checks=(
                {
                    "check_id": "stock_flow",
                    "verifier_id": "web_bddk.measure_semantics",
                    "expected_rule": "Stok serisinden akım türetilmez",
                    "severity": "blocking",
                    "status": AssertionStatus.FAILED,
                    "failure_code": "data_limitation_stock_flow",
                },
                {
                    "check_id": "document",
                    "verifier_id": "web_bddk.document_integrity",
                    "expected_rule": "Belge doğrulanabilmeli",
                    "severity": "blocking",
                    "status": AssertionStatus.NOT_TESTABLE,
                    "failure_code": "data_limitation_stock_flow",
                },
            ),
        )
        self.assertIsNone(report.verified_limitation_code)
        self.assertEqual(completion_outcome(report), "unverified_failure")

    def test_two_different_limitation_codes_are_not_collapsed_to_one(self) -> None:
        report = VerificationReport(
            report_id="vr_ambiguous",
            run_id="run_1",
            attempt_id="att_1",
            checks=tuple(
                {
                    "check_id": code,
                    "verifier_id": f"web.{code}",
                    "expected_rule": "Tek bir doğrulanmış sınır gerekir",
                    "severity": "blocking",
                    "status": AssertionStatus.FAILED,
                    "failure_code": code,
                }
                for code in (
                    "data_limitation_stock_flow",
                    "source_reconciliation_failed",
                )
            ),
        )
        self.assertIsNone(report.verified_limitation_code)
        self.assertEqual(completion_outcome(report), "unverified_failure")

    def test_limitation_answer_keeps_artifacts(self) -> None:
        from peanottsmor.contracts import AnswerResponse, ArtifactRef, ExecutionStatus
        from peanottsmor.orchestration.refusal import explain_refusal

        document = ArtifactRef(
            artifact_id="doc_bddk",
            version=1,
            kind="document",
            relative_path="artifacts/doc_bddk/v0001/document.bin",
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            sha256="f" * 64,
        )
        answer = AnswerResponse(
            run_id="run_1",
            status=ExecutionStatus.INCONCLUSIVE,
            selected_script=Q01,
            answer_tr=explain_refusal("data_limitation_stock_flow"),
            artifacts=[document],
            sources=["https://www.bddk.org.tr/report.xlsx"],
            error_code="data_limitation_stock_flow",
        )
        self.assertEqual(answer.status, ExecutionStatus.INCONCLUSIVE)
        self.assertEqual(len(answer.artifacts), 1)
        self.assertEqual(answer.artifacts[0].kind, "document")
        self.assertNotIn("data_limitation_stock_flow", answer.answer_tr)
