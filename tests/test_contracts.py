"""The contracts and the phase guard must hold before any tool is written.

These tests encode the architectural rules, not implementation details: the
model cannot mint identifiers, a tool cannot run outside its phase, and a run
cannot be reported as completed while an invariant is broken.
"""

from __future__ import annotations

import unittest

import pydantic

from peanottsmor.contracts import (
    AnalysisAssertion,
    AnalysisPlan,
    AnalysisRunState,
    AssertionStatus,
    EvidenceBinding,
    EvidenceGrade,
    ExecutionStatus,
    Finding,
    TERMINAL_PHASES,
    Phase,
    PlanStep,
    ReportedClaim,
    ScriptRef,
    ScriptResult,
    ToolRequest,
    ToolResult,
    VerifiedValue,
)
from peanottsmor.orchestration.phases import (
    PhaseViolation,
    completion_blockers,
    require_action_allowed,
    ALLOWED_ACTIONS,
    ALLOWED_TRANSITIONS,
    require_valid_transition,
)


def _plan(**overrides) -> AnalysisPlan:
    base = dict(
        intent="Konut kredisi bakiyesi ve faizi",
        analysis_family="compare_series",
        series_ids=["bddk_housing_credit_stock", "evds_tp_ktf12"],
    )
    return AnalysisPlan(**{**base, **overrides})


def _finding(**overrides) -> Finding:
    value = VerifiedValue(
        value_id="v1",
        name="selected_lag",
        value=2,
        artifact_ref="art-1",
        computed_by="lagged_association_v1",
    )
    claim = ReportedClaim(
        claim_id="c1",
        requirement_id="R1",
        text_tr="İki gecikmede öngörü bilgisi var.",
        grade=EvidenceGrade.WEAK_ASSOCIATION,
        verified_value_ids=["v1"],
        evidence_id="e1",
    )
    base = dict(
        finding_id="f1",
        run_id="run-1",
        grade=EvidenceGrade.WEAK_ASSOCIATION,
        claims=[claim],
        verified_values=[value],
        evidence=EvidenceBinding(evidence_id="e1", series_ids=["evds_tp_ktf12"]),
    )
    return Finding(**{**base, **overrides})


def _ready_state(**overrides) -> AnalysisRunState:
    base = dict(
        run_id="run-1",
        session_id="s-1",
        question_tr="Faiz artarken kredi bakiyesi nasıl değişti?",
        plan=_plan(),
        catalog_revision="cat-2026-09-13",
        snapshot_ids=["snap-1"],
        requirement_ids=["R1"],
    )
    return AnalysisRunState(**{**base, **overrides})


class PlanContractTests(unittest.TestCase):
    def test_plan_rejects_unknown_fields(self) -> None:
        """A model that invents a field like raw SQL must fail validation."""
        with self.assertRaises(pydantic.ValidationError):
            _plan(sql="SELECT * FROM housing")

    def test_clarification_is_carried_not_guessed(self) -> None:
        plan = _plan(clarification_needed="'İlişki' korelasyon mu, nedensellik mi?")
        self.assertEqual(plan.requested_output, ["table"])
        self.assertIsNotNone(plan.clarification_needed)

    def test_plan_step_requires_exact_script_version(self) -> None:
        with self.assertRaises(pydantic.ValidationError):
            PlanStep(step_id="s1", script_ref={"script_id": "resample"})


class PhaseGuardTests(unittest.TestCase):
    def test_recipe_cannot_run_during_grounding(self) -> None:
        with self.assertRaises(PhaseViolation):
            require_action_allowed(Phase.SERIES_GROUNDING, "run_recipe")

    def test_resolver_is_allowed_during_grounding(self) -> None:
        require_action_allowed(Phase.SERIES_GROUNDING, "resolve_series")

    def test_phases_cannot_be_skipped(self) -> None:
        with self.assertRaises(PhaseViolation):
            require_valid_transition(Phase.CLASSIFY, Phase.SYNTHESIS)

    def test_phases_cannot_run_backwards(self) -> None:
        with self.assertRaises(PhaseViolation):
            require_valid_transition(Phase.SYNTHESIS, Phase.CLASSIFY)

    def test_clarification_pauses_and_resumes_in_the_phase_that_asked(self) -> None:
        require_valid_transition(Phase.PLAN_VALIDATION, Phase.WAITING_FOR_USER)
        require_valid_transition(Phase.WAITING_FOR_USER, Phase.PLAN_VALIDATION)

    def test_verification_may_route_to_one_registered_remediation(self) -> None:
        require_valid_transition(Phase.RESULT_VERIFICATION, Phase.APPLY_REMEDIATION)
        require_valid_transition(Phase.APPLY_REMEDIATION, Phase.PLAN_VALIDATION)

    def test_execution_cannot_be_reached_without_verification(self) -> None:
        with self.assertRaises(PhaseViolation):
            require_valid_transition(Phase.RECIPE_EXECUTION, Phase.EVIDENCE_BINDING)

    def test_remediation_cannot_skip_plan_validation(self) -> None:
        with self.assertRaises(PhaseViolation):
            require_valid_transition(Phase.APPLY_REMEDIATION, Phase.RECIPE_EXECUTION)

    def test_waiting_for_user_allows_no_action(self) -> None:
        for action in ("run_recipe", "resolve_series", "inspect_artifact"):
            with self.assertRaises(PhaseViolation):
                require_action_allowed(Phase.WAITING_FOR_USER, action)

    def test_a_finished_run_makes_no_further_move(self) -> None:
        for terminal in (Phase.COMPLETED, Phase.INCONCLUSIVE):
            with self.assertRaises(PhaseViolation):
                require_valid_transition(terminal, Phase.CLASSIFY)

    def test_every_phase_declares_its_allowed_moves_and_actions(self) -> None:
        for phase in Phase:
            self.assertIn(phase, ALLOWED_TRANSITIONS, phase.value)
            self.assertIn(phase, ALLOWED_ACTIONS, phase.value)

    def test_any_phase_may_stop_without_a_claim(self) -> None:
        for phase in Phase:
            if phase in TERMINAL_PHASES:
                continue
            self.assertIn(Phase.INCONCLUSIVE, ALLOWED_TRANSITIONS[phase], phase.value)


class ToolAndScriptNamespaceTests(unittest.TestCase):
    def test_internal_script_name_cannot_enter_public_tool_request(self) -> None:
        with self.assertRaises(pydantic.ValidationError):
            ToolRequest(
                tool_name="deflate",
                plan_step_id="s1",
                run_id="run-1",
            )

    def test_internal_script_name_cannot_enter_public_tool_result(self) -> None:
        with self.assertRaises(pydantic.ValidationError):
            ToolResult(status=ExecutionStatus.OK, tool_name="deflate")

    def test_internal_script_result_uses_exact_versioned_reference(self) -> None:
        result = ScriptResult(
            status=ExecutionStatus.OK,
            script_ref=ScriptRef(script_id="deflate", version="1.0.0"),
        )
        self.assertEqual(result.script_ref.script_id, "deflate")

    def test_script_reference_requires_semantic_version(self) -> None:
        with self.assertRaises(pydantic.ValidationError):
            ScriptRef(script_id="deflate", version="latest")


class CompletionPolicyTests(unittest.TestCase):
    def test_clean_run_has_no_blockers(self) -> None:
        self.assertEqual(completion_blockers(_ready_state(), [_finding()], []), [])

    def test_run_without_findings_is_blocked(self) -> None:
        self.assertIn("Hiçbir bulgu üretilmedi", completion_blockers(_ready_state(), [], []))

    def test_pending_clarification_blocks_completion(self) -> None:
        state = _ready_state(plan=_plan(clarification_needed="Hangi dönem?"))
        self.assertTrue(completion_blockers(state, [_finding()], []))

    def test_failed_assertion_blocks_completion(self) -> None:
        failed = AnalysisAssertion(
            assertion_id="a1",
            requirement_id="R1",
            check_name="unit_compatible",
            status=AssertionStatus.FAILED,
        )
        blockers = completion_blockers(_ready_state(), [_finding()], [failed])
        self.assertIn("unit_compatible kontrolü başarısız", blockers)

    def test_uncovered_requirement_blocks_completion(self) -> None:
        state = _ready_state(requirement_ids=["R1", "R2"])
        blockers = completion_blockers(state, [_finding()], [])
        self.assertIn("R2 gereksinimi için bağlanmış iddia yok", blockers)

    def test_claim_citing_unknown_value_blocks_completion(self) -> None:
        """The narrator may not state a number that no verified value backs."""
        ghost = ReportedClaim(
            claim_id="c2",
            requirement_id="R1",
            text_tr="p=0.01",
            grade=EvidenceGrade.WEAK_ASSOCIATION,
            verified_value_ids=["does-not-exist"],
            evidence_id="e1",
        )
        finding = _finding(claims=[ghost])
        blockers = completion_blockers(_ready_state(), [finding], [])
        self.assertTrue(any("doğrulanmamış değere atıf" in b for b in blockers))

    def test_unsourced_finding_blocks_completion(self) -> None:
        finding = _finding(evidence=EvidenceBinding(evidence_id="e1"))
        blockers = completion_blockers(_ready_state(), [finding], [])
        self.assertTrue(any("hiçbir kaynağa bağlı değil" in b for b in blockers))


if __name__ == "__main__":
    unittest.main()
