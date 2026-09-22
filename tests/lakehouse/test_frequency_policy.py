"""The frequency-conversion policy: `config/policy/frequency.v1.json`.

`FrequencyPolicy.resolve` never picks a method itself. It only checks that a
series' own reviewed `aggregation_rule` is a legal declaration for its
measure_type/cumulation, and that the native-to-target transition exists at
all. These tests cover: the real policy loads and matches the real registry,
every refusal path, and that the loader itself rejects a malformed policy
file (an upsampling transition, a duplicate rule) rather than silently
accepting it.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from peanottsmor.catalog import load_catalog
from peanottsmor.contracts.common import CumulationType, Frequency, MeasureType
from peanottsmor.policy.frequency import (
    DEFAULT_POLICY_RELATIVE,
    FrequencyMethod,
    FrequencyPolicyError,
    load_frequency_policy,
)

ROOT = Path(__file__).resolve().parents[2]


class TheRealPolicyLoadsAndMatchesTheRegistryTests(unittest.TestCase):
    def test_the_shipped_policy_file_loads(self) -> None:
        policy = load_frequency_policy(ROOT)
        self.assertIn(
            FrequencyMethod.CALENDAR_PERIOD_MEAN, policy.document.methods
        )

    def test_seasonal_period_is_monthly_twelve_quarterly_four_else_none(self) -> None:
        policy = load_frequency_policy(ROOT)
        self.assertEqual(policy.seasonal_period(Frequency.MONTHLY), 12)
        self.assertEqual(policy.seasonal_period(Frequency.QUARTERLY), 4)
        self.assertIsNone(policy.seasonal_period(Frequency.WEEKLY))
        self.assertIsNone(policy.seasonal_period(Frequency.DAILY))
        self.assertIsNone(policy.seasonal_period(Frequency.YEARLY))

    def test_evds_housing_loan_rate_resolves_via_its_declared_mean_rule(self) -> None:
        policy = load_frequency_policy(ROOT)
        catalog = load_catalog(ROOT)
        series = next(s for s in catalog if s.series_id == "evds.housing_loan_rate")
        self.assertEqual(series.native_frequency, Frequency.WEEKLY)
        self.assertEqual(series.frequency, Frequency.MONTHLY)
        self.assertEqual(series.aggregation_rule, "mean")
        method = policy.resolve(
            measure_type=series.measure_type,
            cumulation=series.cumulation,
            native=series.native_frequency,
            target=series.frequency,
            declared_rule=series.aggregation_rule,
        )
        self.assertEqual(method, FrequencyMethod.CALENDAR_PERIOD_MEAN)

    def test_bddk_housing_loans_stock_resolves_via_last_observation(self) -> None:
        policy = load_frequency_policy(ROOT)
        catalog = load_catalog(ROOT)
        series = next(s for s in catalog if s.series_id == "bddk.housing_loans.total")
        self.assertEqual(series.native_frequency, Frequency.WEEKLY)
        method = policy.resolve(
            measure_type=series.measure_type,
            cumulation=series.cumulation,
            native=series.native_frequency,
            target=series.frequency,
            declared_rule=series.aggregation_rule,
        )
        self.assertEqual(method, FrequencyMethod.CALENDAR_PERIOD_END)

    def test_undetermined_native_frequency_becomes_none_not_a_load_failure(self) -> None:
        catalog = load_catalog(ROOT)
        series = next(s for s in catalog if s.series_id == "evds.policy_rate.reference")
        self.assertIsNone(series.native_frequency)

    def test_a_monthly_native_series_carries_no_cumulation_by_default(self) -> None:
        catalog = load_catalog(ROOT)
        series = next(s for s in catalog if s.series_id == "evds.cpi")
        self.assertEqual(series.cumulation, CumulationType.NONE)


class ResolveRefusalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = load_frequency_policy(ROOT)

    def test_unknown_native_frequency_is_refused(self) -> None:
        with self.assertRaises(FrequencyPolicyError) as ctx:
            self.policy.resolve(
                measure_type=MeasureType.STOCK,
                cumulation=CumulationType.NONE,
                native=None,
                target=Frequency.MONTHLY,
                declared_rule="last_observation",
            )
        self.assertEqual(ctx.exception.error_code, "native_frequency_unknown")

    def test_identical_native_and_target_is_refused_as_no_conversion_needed(self) -> None:
        with self.assertRaises(FrequencyPolicyError) as ctx:
            self.policy.resolve(
                measure_type=MeasureType.STOCK,
                cumulation=CumulationType.NONE,
                native=Frequency.MONTHLY,
                target=Frequency.MONTHLY,
                declared_rule="last_observation",
            )
        self.assertEqual(ctx.exception.error_code, "no_conversion_needed")

    def test_upsampling_monthly_to_weekly_is_refused(self) -> None:
        with self.assertRaises(FrequencyPolicyError) as ctx:
            self.policy.resolve(
                measure_type=MeasureType.STOCK,
                cumulation=CumulationType.NONE,
                native=Frequency.MONTHLY,
                target=Frequency.WEEKLY,
                declared_rule="last_observation",
            )
        self.assertEqual(ctx.exception.error_code, "frequency_conversion_refused")

    def test_flag_measure_type_has_no_conversion_method(self) -> None:
        with self.assertRaises(FrequencyPolicyError) as ctx:
            self.policy.resolve(
                measure_type=MeasureType.FLAG,
                cumulation=CumulationType.NONE,
                native=Frequency.WEEKLY,
                target=Frequency.MONTHLY,
                declared_rule="mean",
            )
        self.assertEqual(ctx.exception.error_code, "frequency_conversion_refused")

    def test_as_is_declaration_refuses_conversion(self) -> None:
        with self.assertRaises(FrequencyPolicyError) as ctx:
            self.policy.resolve(
                measure_type=MeasureType.FLOW,
                cumulation=CumulationType.NONE,
                native=Frequency.WEEKLY,
                target=Frequency.MONTHLY,
                declared_rule="as_is",
            )
        self.assertEqual(ctx.exception.error_code, "frequency_conversion_refused")

    def test_unrecognized_declared_rule_is_refused(self) -> None:
        with self.assertRaises(FrequencyPolicyError) as ctx:
            self.policy.resolve(
                measure_type=MeasureType.STOCK,
                cumulation=CumulationType.NONE,
                native=Frequency.WEEKLY,
                target=Frequency.MONTHLY,
                declared_rule="whatever_the_model_wants",
            )
        self.assertEqual(
            ctx.exception.error_code, "frequency_policy_declared_rule_unrecognized"
        )

    def test_declared_rule_conflicting_with_measure_type_is_refused(self) -> None:
        # A stock declaring "mean" (only legal for rate/index/ratio) conflicts
        # with the policy's allowed methods for stock/none.
        with self.assertRaises(FrequencyPolicyError) as ctx:
            self.policy.resolve(
                measure_type=MeasureType.STOCK,
                cumulation=CumulationType.NONE,
                native=Frequency.WEEKLY,
                target=Frequency.MONTHLY,
                declared_rule="mean",
            )
        self.assertEqual(ctx.exception.error_code, "frequency_policy_conflict")

    def test_ytd_flow_resolves_via_its_own_method(self) -> None:
        method = self.policy.resolve(
            measure_type=MeasureType.FLOW,
            cumulation=CumulationType.YEAR_TO_DATE,
            native=Frequency.MONTHLY,
            target=Frequency.QUARTERLY,
            declared_rule="ytd_difference",
        )
        self.assertEqual(method, FrequencyMethod.YTD_SUCCESSIVE_DIFFERENCE)


class MalformedPolicyFileIsRejectedAtLoadTests(unittest.TestCase):
    """The loader itself refuses a bad policy file rather than trusting it at use time."""

    def _write_and_load(self, payload: dict) -> None:
        from peanottsmor.policy import frequency as frequency_module

        frequency_module._load_cached.cache_clear()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            policy_dir = root / DEFAULT_POLICY_RELATIVE.parent
            policy_dir.mkdir(parents=True)
            (policy_dir / DEFAULT_POLICY_RELATIVE.name).write_text(
                json.dumps(payload), encoding="utf-8"
            )
            try:
                load_frequency_policy(root)
            finally:
                frequency_module._load_cached.cache_clear()

    def _base_payload(self) -> dict:
        real = json.loads(
            (ROOT / DEFAULT_POLICY_RELATIVE).read_text(encoding="utf-8")
        )
        return json.loads(json.dumps(real))  # deep copy

    def test_an_upsampling_transition_is_rejected(self) -> None:
        payload = self._base_payload()
        payload["allowed_transitions"].append(
            {"native": "monthly", "target": "weekly"}
        )
        with self.assertRaises(FrequencyPolicyError) as ctx:
            self._write_and_load(payload)
        self.assertEqual(ctx.exception.error_code, "frequency_policy_invalid")

    def test_a_duplicate_transition_is_rejected(self) -> None:
        payload = self._base_payload()
        payload["allowed_transitions"].append(dict(payload["allowed_transitions"][0]))
        with self.assertRaises(FrequencyPolicyError):
            self._write_and_load(payload)

    def test_a_duplicate_allowed_methods_rule_is_rejected(self) -> None:
        payload = self._base_payload()
        payload["allowed_methods"].append(dict(payload["allowed_methods"][0]))
        with self.assertRaises(FrequencyPolicyError):
            self._write_and_load(payload)

    def test_wrong_schema_version_is_rejected(self) -> None:
        payload = self._base_payload()
        payload["schema_version"] = "2.0"
        with self.assertRaises(FrequencyPolicyError):
            self._write_and_load(payload)

    def test_a_missing_policy_file_is_rejected(self) -> None:
        from peanottsmor.policy import frequency as frequency_module

        frequency_module._load_cached.cache_clear()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                with self.assertRaises(FrequencyPolicyError):
                    load_frequency_policy(Path(tmp))
            finally:
                frequency_module._load_cached.cache_clear()


if __name__ == "__main__":
    unittest.main()
