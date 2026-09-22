"""Tests for Lakehouse Deterministic Join Validation (C2)."""

from __future__ import annotations

import unittest
from pathlib import Path

from peanottsmor.lakehouse import (
    AlignmentPolicy,
    JoinCandidate,
    build_schema_snapshot,
    validate_join,
)

ROOT = Path(__file__).resolve().parents[2]


class JoinValidatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bddk_monthly = build_schema_snapshot(ROOT, "full_v1.bddk_monthly")
        self.evds_monthly = build_schema_snapshot(ROOT, "full_v1.evds_monthly")
        self.bddk_weekly = build_schema_snapshot(ROOT, "full_v1.bddk_weekly")

    def test_mixed_grain_join_rejected(self) -> None:
        candidate = JoinCandidate(
            left_series_id="bddk.housing_loans.month_end",
            right_series_id="bddk.consumer_loans_and_cards.total_weekly",
            left_snapshot=self.bddk_monthly,
            right_snapshot=self.bddk_weekly,
            alignment_policy=AlignmentPolicy.INTERSECTION,
        )
        res = validate_join(candidate, ROOT)
        self.assertFalse(res.passed)
        self.assertEqual(res.refusal_code, "mixed_grain_unsupported")
        self.assertIsNone(res.capability_ref)

    def test_missing_keys_in_schema_rejected(self) -> None:
        candidate = JoinCandidate(
            left_series_id="bddk.housing_loans.month_end",
            right_series_id="evds.commercial_loan_rate",
            left_snapshot=self.bddk_monthly,
            right_snapshot=self.evds_monthly,
            time_keys=("non_existent_key",),
            alignment_policy=AlignmentPolicy.INTERSECTION,
        )
        res = validate_join(candidate, ROOT)
        self.assertFalse(res.passed)
        self.assertEqual(res.refusal_code, "join_key_missing")
        self.assertIsNone(res.capability_ref)

    def test_series_binding_mismatch_rejected(self) -> None:
        candidate = JoinCandidate(
            left_series_id="bddk.housing_loans.month_end",
            right_series_id="unbound.series.id",
            left_snapshot=self.bddk_monthly,
            right_snapshot=self.evds_monthly,
            alignment_policy=AlignmentPolicy.INTERSECTION,
        )
        res = validate_join(candidate, ROOT)
        self.assertFalse(res.passed)
        self.assertEqual(res.refusal_code, "series_binding_mismatch")
        self.assertIsNone(res.capability_ref)

    def test_intersection_join_computes_overlap_and_dropped_periods(self) -> None:
        candidate = JoinCandidate(
            left_series_id="bddk.housing_loans.month_end",
            right_series_id="evds.commercial_loan_rate",
            left_snapshot=self.bddk_monthly,
            right_snapshot=self.evds_monthly,
            alignment_policy=AlignmentPolicy.INTERSECTION,
        )
        res = validate_join(candidate, ROOT)
        self.assertTrue(res.passed)
        self.assertIsNotNone(res.capability_ref)
        self.assertGreater(res.resulting_row_count, 0)
        self.assertEqual(len(res.aligned_periods), res.resulting_row_count)
        self.assertIsInstance(res.dropped_periods, tuple)

        cap = res.capability_ref
        self.assertEqual(cap.alignment_policy, AlignmentPolicy.INTERSECTION)
        self.assertEqual(len(cap.capability_token), 64)
        self.assertEqual(cap.left_snapshot_id, self.bddk_monthly.snapshot_id)
        self.assertEqual(cap.right_snapshot_id, self.evds_monthly.snapshot_id)

    def test_execute_validated_join_success(self) -> None:
        from peanottsmor.lakehouse import (
            execute_validated_join,
            issue_schema_capability,
            verify_join_capability,
        )
        left_cap = issue_schema_capability(self.bddk_monthly)
        right_cap = issue_schema_capability(self.evds_monthly)

        candidate = JoinCandidate(
            left_series_id="bddk.housing_loans.month_end",
            right_series_id="evds.commercial_loan_rate",
            left_snapshot=self.bddk_monthly,
            right_snapshot=self.evds_monthly,
            alignment_policy=AlignmentPolicy.INTERSECTION,
        )
        validation = validate_join(candidate, ROOT)
        self.assertTrue(validation.passed)
        self.assertIsNotNone(validation.capability_ref)
        self.assertTrue(verify_join_capability(validation.capability_ref))

        joined = execute_validated_join(
            ROOT,
            validation.capability_ref,
            self.bddk_monthly,
            self.evds_monthly,
            left_cap,
            right_cap,
        )
        self.assertEqual(joined["row_count"], validation.resulting_row_count)
        self.assertIn("month_start", joined["columns"])
        self.assertIn("housing_loans_try_million", joined["columns"])
        self.assertIn("commercial_loan_rate_percent", joined["columns"])

    def test_execute_validated_join_tampered_token_fails_closed(self) -> None:
        from peanottsmor.lakehouse import (
            LakehouseError,
            execute_validated_join,
            issue_schema_capability,
        )
        left_cap = issue_schema_capability(self.bddk_monthly)
        right_cap = issue_schema_capability(self.evds_monthly)

        candidate = JoinCandidate(
            left_series_id="bddk.housing_loans.month_end",
            right_series_id="evds.commercial_loan_rate",
            left_snapshot=self.bddk_monthly,
            right_snapshot=self.evds_monthly,
            alignment_policy=AlignmentPolicy.INTERSECTION,
        )
        validation = validate_join(candidate, ROOT)
        tampered_join_cap = validation.capability_ref.model_copy(
            update={"capability_token": "0" * 64}
        )

        with self.assertRaises(LakehouseError) as ctx:
            execute_validated_join(
                ROOT,
                tampered_join_cap,
                self.bddk_monthly,
                self.evds_monthly,
                left_cap,
                right_cap,
            )
        self.assertEqual(ctx.exception.error_code, "schema_tampered_or_drifted")

    def test_execute_validated_join_tampered_authority_fields_fail_closed(self) -> None:
        from peanottsmor.lakehouse import (
            LakehouseError,
            execute_validated_join,
            issue_schema_capability,
            verify_join_capability,
        )

        left_cap = issue_schema_capability(self.bddk_monthly)
        right_cap = issue_schema_capability(self.evds_monthly)
        validation = validate_join(
            JoinCandidate(
                left_series_id="bddk.housing_loans.month_end",
                right_series_id="evds.commercial_loan_rate",
                left_snapshot=self.bddk_monthly,
                right_snapshot=self.evds_monthly,
                alignment_policy=AlignmentPolicy.INTERSECTION,
            ),
            ROOT,
        )
        tampered = validation.capability_ref.model_copy(
            update={"aligned_periods": ("1900-01",)}
        )
        self.assertFalse(verify_join_capability(tampered))
        with self.assertRaises(LakehouseError) as ctx:
            execute_validated_join(
                ROOT,
                tampered,
                self.bddk_monthly,
                self.evds_monthly,
                left_cap,
                right_cap,
            )
        self.assertEqual(ctx.exception.error_code, "schema_tampered_or_drifted")

    def test_require_full_coverage_enforcement(self) -> None:
        # If periods differ between the two datasets, full coverage must fail closed
        candidate = JoinCandidate(
            left_series_id="bddk.housing_loans.month_end",
            right_series_id="evds.commercial_loan_rate",
            left_snapshot=self.bddk_monthly,
            right_snapshot=self.evds_monthly,
            alignment_policy=AlignmentPolicy.REQUIRE_FULL_COVERAGE,
        )
        res = validate_join(candidate, ROOT)
        # If the datasets have exactly the same months, it passes; if not, it fails with coverage_incomplete
        if res.passed:
            self.assertEqual(len(res.dropped_periods), 0)
            self.assertIsNotNone(res.capability_ref)
        else:
            self.assertEqual(res.refusal_code, "coverage_incomplete")
            self.assertGreater(len(res.dropped_periods), 0)
            self.assertIsNone(res.capability_ref)


if __name__ == "__main__":
    unittest.main()
