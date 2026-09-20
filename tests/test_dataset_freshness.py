"""Tests for Phase E2: Dataset Freshness Evaluation, Policy Matching, and Caveat Propagation.

Guarantees tested:
1. Declarative policies loaded from config/catalog/refresh_policy.v1.json.
2. Matching rule: exact dataset_id match > longest prefix match > default.
3. Deterministic as_of_date: no wall-clock defaults, full reproducibility.
4. Fail-closed: refuse action raises LakehouseError(dataset_stale_refused).
5. Binding-time integration: bind_series populates freshness when as_of_date is provided.
6. Caveat propagation: stale datasets generate structured Turkish caveats.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path

from peanottsmor.catalog.loader import (
    ALIASES_RELATIVE,
    FULL_V1_REGISTRY_RELATIVE,
    MANIFEST_RELATIVE,
    REGISTRY_RELATIVE,
    SOURCES_RELATIVE,
)
from peanottsmor.contracts import Frequency, SeriesMeta, TrustLevel
from peanottsmor.lakehouse import (
    DatasetRefreshPolicy,
    FreshnessAssessment,
    LakehouseError,
    REFRESH_POLICY_RELATIVE,
    assess_freshness,
    bind_series,
    load_bindings,
    load_datasets,
    load_refresh_policies,
    match_refresh_policy,
    table_freshness_caveats,
)
from peanottsmor.lakehouse.binding import BINDINGS_RELATIVE
from peanottsmor.lakehouse.datasets import DATASETS_RELATIVE
from peanottsmor.scripts.caveats import freshness_caveats_for_series

REAL_REPO_ROOT = Path(__file__).resolve().parents[1]


class DatasetFreshnessTests(unittest.TestCase):
    def setUp(self) -> None:
        load_datasets.cache_clear()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

        # Setup minimal catalog layout
        (self.root / "config" / "catalog").mkdir(parents=True)
        shutil.copy(REAL_REPO_ROOT / SOURCES_RELATIVE, self.root / SOURCES_RELATIVE)
        shutil.copy(
            REAL_REPO_ROOT / REFRESH_POLICY_RELATIVE,
            self.root / REFRESH_POLICY_RELATIVE,
        )

        (self.root / "data" / "catalog").mkdir(parents=True)
        shutil.copy(REAL_REPO_ROOT / MANIFEST_RELATIVE, self.root / MANIFEST_RELATIVE)
        shutil.copy(REAL_REPO_ROOT / FULL_V1_REGISTRY_RELATIVE, self.root / FULL_V1_REGISTRY_RELATIVE)
        shutil.copy(REAL_REPO_ROOT / ALIASES_RELATIVE, self.root / ALIASES_RELATIVE)

        (self.root / "data" / "handoff" / "day1").mkdir(parents=True)
        shutil.copy(REAL_REPO_ROOT / REGISTRY_RELATIVE, self.root / REGISTRY_RELATIVE)

        base_csv = self.root / "data" / "handoff" / "day1" / "base_monthly.csv"
        base_csv.write_text("period_end,dummy_val\n2024-01-31,100\n", encoding="utf-8")

        (self.root / DATASETS_RELATIVE).write_text(
            "dataset_id,relative_path,kind,period_encoding,period_columns,period_grain,entity_column,aggregate_entities\n"
            "evds_cpi,data/handoff/day1/base_monthly.csv,series,iso_date,period_end,monthly,,\n",
            encoding="utf-8",
        )
        (self.root / BINDINGS_RELATIVE).write_text(
            "series_id,dataset_id,column,recompute_dataset_id,recompute_column,notes\n"
            "evds.cpi,evds_cpi,dummy_val,,,Mock CPI binding\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        load_datasets.cache_clear()
        self.temp_dir.cleanup()

    def test_declarative_refresh_policy_loading(self) -> None:
        """Loads real refresh_policy.v1.json successfully and validates policies."""
        policies = load_refresh_policies(self.root)
        self.assertIn("default", policies)
        self.assertIn("evds", policies)
        self.assertIn("evds_cpi", policies)
        self.assertIn("bddk", policies)
        self.assertIn("web", policies)

        evds_cpi_pol = policies["evds_cpi"]
        self.assertEqual(evds_cpi_pol.max_staleness_days, 10)
        self.assertEqual(evds_cpi_pol.staleness_action, "warn")

    def test_missing_policy_file_raises_error(self) -> None:
        """Fail-closed on missing refresh policy file."""
        (self.root / REFRESH_POLICY_RELATIVE).unlink()
        with self.assertRaises(LakehouseError) as ctx:
            load_refresh_policies(self.root)
        self.assertEqual(ctx.exception.error_code, "source_config_missing")

    def test_matching_rule_exact_over_longest_prefix_over_default(self) -> None:
        """Item 2: exact match > longest prefix match > default."""
        policies = {
            "default": DatasetRefreshPolicy(
                expected_frequency=Frequency.MONTHLY,
                max_staleness_days=45,
                staleness_action="warn",
                caveat_template_tr="default: {dataset_id}",
            ),
            "evds": DatasetRefreshPolicy(
                expected_frequency=Frequency.MONTHLY,
                max_staleness_days=30,
                staleness_action="warn",
                caveat_template_tr="evds: {dataset_id}",
            ),
            "evds_cpi": DatasetRefreshPolicy(
                expected_frequency=Frequency.MONTHLY,
                max_staleness_days=10,
                staleness_action="warn",
                caveat_template_tr="evds_cpi: {dataset_id}",
            ),
        }

        # 1. Exact match
        pol_exact = match_refresh_policy(policies, "evds_cpi")
        self.assertEqual(pol_exact.max_staleness_days, 10)

        # 2. Longest prefix: "evds_cpi_acquired" prefix "evds_cpi" (len 8) > "evds" (len 4)
        pol_prefix = match_refresh_policy(policies, "evds_cpi_acquired")
        self.assertEqual(pol_prefix.max_staleness_days, 10)

        # 3. Short prefix: "evds_rates" matches "evds"
        pol_short = match_refresh_policy(policies, "evds_rates")
        self.assertEqual(pol_short.max_staleness_days, 30)

        # 4. Fallback to default
        pol_default = match_refresh_policy(policies, "bddk_unknown")
        self.assertEqual(pol_default.max_staleness_days, 45)

    def test_deterministic_freshness_assessment(self) -> None:
        """Deterministic staleness calculation without wall-clock dependency."""
        policies = {
            "test_ds": DatasetRefreshPolicy(
                expected_frequency=Frequency.MONTHLY,
                max_staleness_days=15,
                staleness_action="warn",
                caveat_template_tr="Kullanilan seri tanimli tazelik esiginin gerisinde.",
            ),
        }

        # Last period: 2024-01 (Jan 31, 2024)
        # Check as_of_date: Feb 10, 2024 (10 days lag <= 15 days threshold) -> Fresh
        fresh = assess_freshness(
            self.root,
            "test_ds",
            as_of_date=date(2024, 2, 10),
            last_period="2024-01",
            policies=policies,
        )
        self.assertFalse(fresh.is_stale)
        self.assertEqual(fresh.action, "ok")
        self.assertEqual(fresh.lag_days, 10)
        self.assertIsNone(fresh.caveat_tr)

        # Check as_of_date: Feb 20, 2024 (20 days lag > 15 days threshold) -> Stale
        stale = assess_freshness(
            self.root,
            "test_ds",
            as_of_date=date(2024, 2, 20),
            last_period="2024-01",
            policies=policies,
        )
        self.assertTrue(stale.is_stale)
        self.assertEqual(stale.action, "warn")
        self.assertEqual(stale.lag_days, 20)
        self.assertEqual(
            stale.caveat_tr, "Kullanilan seri tanimli tazelik esiginin gerisinde."
        )
        # The measurement is on the record even though the sentence omits it.
        self.assertEqual(stale.lag_days, 20)

    def test_refuse_action_fails_closed(self) -> None:
        """Policy with staleness_action='refuse' raises LakehouseError(dataset_stale_refused)."""
        policies = {
            "strict_ds": DatasetRefreshPolicy(
                expected_frequency=Frequency.MONTHLY,
                max_staleness_days=5,
                staleness_action="refuse",
                caveat_template_tr="Kati kural: {dataset_id} bayat.",
            ),
        }
        with self.assertRaises(LakehouseError) as ctx:
            assess_freshness(
                self.root,
                "strict_ds",
                as_of_date="2024-02-15",
                last_period="2024-01-31",
                policies=policies,
            )
        self.assertEqual(ctx.exception.error_code, "dataset_stale_refused")
        self.assertIn("Kati kural", str(ctx.exception))

    def test_bind_series_freshness_and_caveat_propagation(self) -> None:
        """bind_series populates freshness when as_of_date is provided and generates caveats."""
        from peanottsmor.catalog.loader import load_catalog

        catalog = tuple(load_catalog(self.root))

        # 1. Without as_of_date: freshness is None (no implicit date.today())
        bound_no_date = bind_series(
            ("evds.cpi",),
            catalog=catalog,
            repo_root=self.root,
        )
        self.assertEqual(len(bound_no_date), 1)
        self.assertIsNone(bound_no_date[0].freshness)

        # 2. With as_of_date within threshold: fresh
        # evds_cpi in refresh_policy has max_staleness_days = 10
        # evds.cpi has registered coverage_end = 2026-06-30.
        # As of 2026-07-05 (5 days lag <= 10 days) -> Fresh
        bound_fresh = bind_series(
            ("evds.cpi",),
            catalog=catalog,
            repo_root=self.root,
            as_of_date="2026-07-05",
        )
        self.assertIsNotNone(bound_fresh[0].freshness)
        self.assertFalse(bound_fresh[0].freshness.is_stale)
        self.assertEqual(table_freshness_caveats(bound_fresh), ())
        self.assertEqual(freshness_caveats_for_series(bound_fresh), ())

        # 3. With as_of_date exceeding threshold: stale and propagates caveat
        # As of 2026-07-25 (25 days lag > 10 days threshold) -> Stale
        bound_stale = bind_series(
            ("evds.cpi",),
            catalog=catalog,
            repo_root=self.root,
            as_of_date="2026-07-25",
        )
        self.assertIsNotNone(bound_stale[0].freshness)
        self.assertTrue(bound_stale[0].freshness.is_stale)

        caveats = table_freshness_caveats(bound_stale)
        self.assertEqual(len(caveats), 1)
        self.assertIn("TÜFE", caveats[0])
        self.assertIn("gerisinde", caveats[0])
        # No dataset id and no digits reach the reader.
        self.assertNotIn("evds", caveats[0].lower())
        self.assertFalse([c for c in caveats[0] if c.isdigit()], caveats[0])
        self.assertEqual(bound_stale[0].freshness.lag_days, 25)

        script_caveats = freshness_caveats_for_series(bound_stale)
        self.assertEqual(script_caveats, caveats)



class RefreshPolicyIsReadStrictlyTests(unittest.TestCase):
    """A policy that quietly disappears is a dataset that stops being checked."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        (self.root / REFRESH_POLICY_RELATIVE).parent.mkdir(parents=True)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _write(self, payload: object) -> None:
        (self.root / REFRESH_POLICY_RELATIVE).write_text(
            json.dumps(payload), encoding="utf-8"
        )

    def _assert_refuses(self, error_code: str) -> None:
        with self.assertRaises(LakehouseError) as ctx:
            load_refresh_policies(self.root)
        self.assertEqual(ctx.exception.error_code, error_code)

    def test_missing_file_refuses(self) -> None:
        self._assert_refuses("source_config_missing")

    def test_malformed_json_refuses(self) -> None:
        (self.root / REFRESH_POLICY_RELATIVE).write_text("{ not json", encoding="utf-8")
        self._assert_refuses("source_config_invalid")

    def test_entry_that_is_not_an_object_refuses(self) -> None:
        self._write({"policies": {"default": 42}})
        self._assert_refuses("source_config_invalid")

    def test_entry_without_a_caveat_refuses(self) -> None:
        self._write(
            {"policies": {"default": {"max_staleness_days": 45, "caveat_template_tr": ""}}}
        )
        self._assert_refuses("source_config_invalid")

    def test_unknown_field_refuses(self) -> None:
        self._write(
            {
                "policies": {
                    "default": {
                        "max_staleness_days": 45,
                        "caveat_template_tr": "bayat",
                        "max_stalenes_days": 45,
                    }
                }
            }
        )
        self._assert_refuses("source_config_invalid")

    def test_config_without_a_default_refuses(self) -> None:
        self._write(
            {"policies": {"evds": {"max_staleness_days": 45, "caveat_template_tr": "bayat"}}}
        )
        self._assert_refuses("source_config_invalid")


class PolicyMatchingTests(unittest.TestCase):
    def _policy(self, days: int) -> DatasetRefreshPolicy:
        return DatasetRefreshPolicy(
            max_staleness_days=days, caveat_template_tr="bayat {dataset_id}"
        )

    def test_prefix_matches_only_on_a_separator(self) -> None:
        policies = {"default": self._policy(45), "evds": self._policy(10)}

        self.assertEqual(
            match_refresh_policy(policies, "evds_monthly").max_staleness_days, 10
        )
        # Not a family member, just a name that starts with the same letters.
        self.assertEqual(
            match_refresh_policy(policies, "evdsomething").max_staleness_days, 45
        )

    def test_exact_id_beats_family_prefix(self) -> None:
        policies = {
            "default": self._policy(45),
            "evds": self._policy(30),
            "evds_cpi_monthly": self._policy(5),
        }

        self.assertEqual(
            match_refresh_policy(policies, "evds_cpi_monthly").max_staleness_days, 5
        )


class ShippedRefreshPolicyTests(unittest.TestCase):
    def test_committed_policy_file_is_usable(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]

        policies = load_refresh_policies(repo_root)

        self.assertIn("default", policies)
        for key, policy in policies.items():
            with self.subTest(policy=key):
                self.assertGreater(policy.max_staleness_days, 0)
                self.assertTrue(policy.caveat_template_tr.strip())


if __name__ == "__main__":
    unittest.main()
