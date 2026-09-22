"""Tests for Lakehouse Typed Approval Policy (C4)."""

from __future__ import annotations

import unittest

from peanottsmor.lakehouse import (
    ApprovalPolicy,
    DecisionKind,
    LakehouseError,
    UserDecision,
    evaluate_approval,
)


class ApprovalPolicyTests(unittest.TestCase):
    def test_auto_allow_returns_none(self) -> None:
        req = evaluate_approval(
            DecisionKind.FINAL_PUBLISH,
            policy=ApprovalPolicy.AUTO_ALLOW,
        )
        self.assertIsNone(req)

    def test_deny_policy_fails_closed(self) -> None:
        with self.assertRaises(LakehouseError) as ctx:
            evaluate_approval(
                DecisionKind.EXTERNAL_FETCH,
                policy=ApprovalPolicy.DENY,
            )
        self.assertEqual(ctx.exception.error_code, "policy_denied")

    def test_require_confirmation_builds_approval_request(self) -> None:
        req = evaluate_approval(
            DecisionKind.EXTERNAL_FETCH,
            policy=ApprovalPolicy.REQUIRE_CONFIRMATION,
            impact_details={"target_url": "https://example.com/data.csv"},
        )
        self.assertIsNotNone(req)
        self.assertEqual(req.decision_kind, DecisionKind.EXTERNAL_FETCH)
        self.assertEqual(req.policy, ApprovalPolicy.REQUIRE_CONFIRMATION)
        self.assertIn("https://example.com/data.csv", req.summary_tr)
        self.assertEqual(len(req.options), 4)
        choice_ids = [opt.choice_id for opt in req.options]
        self.assertIn(UserDecision.APPROVE.value, choice_ids)
        self.assertIn(UserDecision.REJECT.value, choice_ids)
        self.assertIn(UserDecision.EDIT.value, choice_ids)
        self.assertIn(UserDecision.RESPOND.value, choice_ids)

    def test_dropped_periods_approval_request(self) -> None:
        req = evaluate_approval(
            DecisionKind.DROPPED_PERIODS,
            impact_details={"dropped_periods": ["2021-01", "2021-02", "2021-03"]},
        )
        self.assertIsNotNone(req)
        self.assertIn("3 dönem tablodan düşecek", req.summary_tr)
        self.assertEqual(req.decision_kind, DecisionKind.DROPPED_PERIODS)


if __name__ == "__main__":
    unittest.main()
