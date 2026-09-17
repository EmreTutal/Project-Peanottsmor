"""The L3 invariants that must hold before any engine code exists.

These tests are deliberately about refusal: what the runtime will not let a
model or a caller assert.
"""

from __future__ import annotations

import unittest

import pydantic

from peanottsmor.contracts import (
    BudgetExceeded,
    ClarificationAnswer,
    ClarificationChoice,
    ClarificationRequest,
    RunBudget,
    ScriptRef,
    SessionState,
    VerificationReport,
    execution_fingerprint,
)
from peanottsmor.contracts.common import AssertionStatus


TOKEN_HASH = "a" * 64


def _check(**overrides: object) -> dict[str, object]:
    check: dict[str, object] = {
        "check_id": "row_count",
        "verifier_id": "housing.row_count",
        "status": AssertionStatus.PASSED,
        "severity": "blocking",
        "expected_rule": "Tablo 60 satır taşımalı",
    }
    check.update(overrides)
    return check


def _report(*checks: dict[str, object]) -> VerificationReport:
    return VerificationReport(
        report_id="vr_1",
        run_id="run_1",
        attempt_id="att_1",
        checks=checks or (_check(),),
    )


class VerdictIsComputedTests(unittest.TestCase):
    def test_clean_report_is_safe_to_continue_and_synthesize(self) -> None:
        report = _report()
        self.assertTrue(report.safe_to_continue)
        self.assertTrue(report.safe_to_synthesize)
        self.assertEqual(report.blocking_failure_codes, ())

    def test_not_testable_never_counts_as_passed(self) -> None:
        report = _report(
            _check(
                status=AssertionStatus.NOT_TESTABLE,
                failure_code="level_analysis_requires_growth_transform",
            )
        )
        self.assertFalse(report.safe_to_synthesize)
        self.assertEqual(
            report.blocking_failure_codes,
            ("level_analysis_requires_growth_transform",),
        )

    def test_a_warning_does_not_block(self) -> None:
        report = _report(_check(status=AssertionStatus.WARNING, severity="warning"))
        self.assertTrue(report.safe_to_continue)

    def test_the_verdict_cannot_be_supplied(self) -> None:
        cases = {
            "safe_to_continue": True,
            "safe_to_synthesize": True,
            "blocking_failure_codes": (),
            "verified_limitation_code": "data_limitation_stock_flow",
        }
        for field, value in cases.items():
            with self.assertRaises(pydantic.ValidationError, msg=field):
                VerificationReport(
                    report_id="vr_2",
                    run_id="run_1",
                    attempt_id="att_2",
                    checks=(_check(),),
                    **{field: value},
                )

    def test_a_blocking_failure_must_name_its_code(self) -> None:
        with self.assertRaises(pydantic.ValidationError):
            _report(_check(status=AssertionStatus.FAILED))

    def test_a_passed_check_cannot_carry_a_failure_code(self) -> None:
        with self.assertRaises(pydantic.ValidationError):
            _report(_check(failure_code="something"))


class BudgetStopsLoopsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.script = ScriptRef(script_id="deflate_housing_credit", version="1.0.0")

    def test_argument_order_does_not_change_the_fingerprint(self) -> None:
        first = execution_fingerprint(self.script, {"base_month": "2024-06", "b": 1})
        second = execution_fingerprint(self.script, {"b": 1, "base_month": "2024-06"})
        self.assertEqual(first, second)

    def test_different_inputs_change_the_fingerprint(self) -> None:
        base = execution_fingerprint(self.script, {"base_month": "2024-06"})
        other_month = execution_fingerprint(self.script, {"base_month": "2025-12"})
        other_input = execution_fingerprint(
            self.script, {"base_month": "2024-06"}, ("hash_a",)
        )
        self.assertNotEqual(base, other_month)
        self.assertNotEqual(base, other_input)

    def test_the_same_work_cannot_run_twice_in_one_run(self) -> None:
        fingerprint = execution_fingerprint(self.script, {"base_month": "2024-06"})
        budget = RunBudget().spend_execution(fingerprint)
        with self.assertRaises(BudgetExceeded) as refused:
            budget.spend_execution(fingerprint)
        self.assertEqual(refused.exception.limit_name, "same_execution_fingerprint")

    def test_execution_budget_runs_out(self) -> None:
        budget = RunBudget(max_script_executions=2)
        for index in range(2):
            budget = budget.spend_execution(
                execution_fingerprint(self.script, {"n": index})
            )
        self.assertEqual(budget.remaining("script_executions"), 0)
        with self.assertRaises(BudgetExceeded):
            budget.spend_execution(execution_fingerprint(self.script, {"n": 99}))

    def test_one_replan_and_one_clarification_are_allowed_then_refused(self) -> None:
        budget = RunBudget().spend("plan_revisions").spend("clarification_rounds")
        with self.assertRaises(BudgetExceeded):
            budget.spend("plan_revisions")
        with self.assertRaises(BudgetExceeded):
            budget.spend("clarification_rounds")

    def test_spending_returns_a_new_budget(self) -> None:
        budget = RunBudget()
        advanced = budget.spend("selector_logical_calls")
        self.assertEqual(budget.selector_logical_calls, 0)
        self.assertEqual(advanced.selector_logical_calls, 1)

    def test_web_budget_counters_default_without_breaking_old_constructors(self) -> None:
        budget = RunBudget()
        self.assertEqual(budget.max_runtime_seconds, 45)
        self.assertEqual(budget.max_search_calls, 1)
        self.assertEqual(budget.max_search_candidates, 5)
        self.assertEqual(budget.max_document_fetches, 3)
        self.assertEqual(budget.max_link_hops_after_landing_page, 1)
        self.assertEqual(budget.max_ocr_pages, 5)
        self.assertEqual(budget.max_plan_steps, 8)
        self.assertEqual(budget.max_transport_retry_per_external_call, 1)


class ClarificationBindingTests(unittest.TestCase):
    def _request(self, **overrides: object) -> ClarificationRequest:
        payload: dict[str, object] = {
            "clarification_id": "clar_1",
            "run_id": "run_1",
            "question_tr": "BIST 100'ü mü, URL'deki XTUMY endeksini mi kullanalım?",
            "reason_code": "conflicting_entity",
            "resolves_fields": ("index_entity",),
            "choices": (
                ClarificationChoice(
                    choice_id="bist100",
                    label_tr="BIST 100",
                    binds_field="index_entity",
                    binds_value="bist100",
                ),
            ),
            "resume_token_sha256": TOKEN_HASH,
        }
        payload.update(overrides)
        return ClarificationRequest(**payload)

    def test_a_valid_request_is_accepted(self) -> None:
        self.assertEqual(self._request().reason_code, "conflicting_entity")

    def test_a_choice_must_bind_a_declared_field(self) -> None:
        with self.assertRaises(pydantic.ValidationError):
            self._request(
                choices=(
                    ClarificationChoice(
                        choice_id="rogue",
                        label_tr="Başka",
                        binds_field="undeclared_field",
                        binds_value="x",
                    ),
                )
            )

    def test_resume_token_is_stored_as_a_hash(self) -> None:
        with self.assertRaises(pydantic.ValidationError):
            self._request(resume_token_sha256="1")

    def test_an_answer_is_either_a_choice_or_free_text(self) -> None:
        ClarificationAnswer(
            clarification_id="clar_1",
            resume_token="tok",
            selected_choice_id="bist100",
        )
        with self.assertRaises(pydantic.ValidationError):
            ClarificationAnswer(clarification_id="clar_1", resume_token="tok")
        with self.assertRaises(pydantic.ValidationError):
            ClarificationAnswer(
                clarification_id="clar_1",
                resume_token="tok",
                selected_choice_id="bist100",
                free_text_tr="ikisi de",
            )


class SessionStateTests(unittest.TestCase):
    def test_session_state_is_a_pointer_not_a_store(self) -> None:
        state = SessionState(session_id="sess_1")
        self.assertIsNone(state.active_artifact)
        with self.assertRaises(pydantic.ValidationError):
            SessionState(session_id="sess_1", table_rows=[{"a": 1}])
