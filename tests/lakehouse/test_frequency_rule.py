"""The registry says `last_observation`. Did `last_observation` actually run?

These tests run against the repository's own files rather than a fixture,
because the property being checked is a property of those files: day1's monthly
`housing_loans_total_try_million` is the last weekly observation inside each
month, in all 66 of them, and it is the *average* of that month's weeks in none
of them. That gap is what gives the verifier teeth, so it is measured here
instead of assumed -- a check that would pass under either rule would be
decoration.

The NOT_TESTABLE cases carry as much weight as the passing one.
`evds.housing_loan_rate` is a `mean` of weekly rates whose weekly source was
never packaged; the verifier says so and blocks, rather than reporting a rule it
cannot see applied.
"""

from __future__ import annotations

import csv
import unittest
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from peanottsmor.catalog import load_catalog
from peanottsmor.contracts import AssertionStatus, ScriptRef
from peanottsmor.lakehouse import load_bindings
from peanottsmor.verification import VERIFIERS
from peanottsmor.verification.base import VerificationInput
from peanottsmor.verification.frequency import (
    FAILURE_CODE,
    NOT_TESTABLE_CODE,
    VERIFIER_ID,
    build_frequency_rule_applied,
)

ROOT = Path(__file__).resolve().parents[2]
MONTHLY = ROOT / "data" / "handoff" / "day1" / "p0_monthly_dataset.csv"
WEEKLY = ROOT / "data" / "handoff" / "day1" / "bddk_credit_stocks_weekly.csv"

HOUSING = "bddk.housing_loans.total"
HOUSING_COLUMN = "housing_loans_total_try_million"
RATE = "evds.housing_loan_rate"


def monthly_rows() -> tuple[dict[str, object], ...]:
    with MONTHLY.open("r", encoding="utf-8-sig", newline="") as handle:
        return tuple(dict(row) for row in csv.DictReader(handle))


def weekly_by_month() -> dict[str, list[Decimal]]:
    by_month: dict[str, list[Decimal]] = defaultdict(list)
    with WEEKLY.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in sorted(csv.DictReader(handle), key=lambda r: r["observation_date"]):
            by_month[row["observation_date"][:7]].append(Decimal(row[HOUSING_COLUMN]))
    return dict(by_month)


def verification_input(
    rows: tuple[dict[str, object], ...], series_ids: tuple[str, ...]
) -> VerificationInput:
    return VerificationInput(
        run_id="run_frequency",
        script_ref=ScriptRef(script_id="analyze_housing_credit_rate", version="1.0.0"),
        table_rows=rows,
        evidence={"evidence_id": "ev_1", "series_ids": list(series_ids)},
    )


def verifier():
    return build_frequency_rule_applied(load_catalog(ROOT), load_bindings(ROOT))


class TheRuleIsDiscriminatingTests(unittest.TestCase):
    def test_the_published_month_is_the_last_week_and_never_the_mean(self) -> None:
        """Without this gap the verifier could not tell the two rules apart."""

        weekly = weekly_by_month()
        matches_last = 0
        matches_mean = 0
        for row in monthly_rows():
            month = str(row["month_start"])[:7]
            values = weekly.get(month)
            if not values:
                continue
            published = Decimal(str(row[HOUSING_COLUMN]))
            matches_last += published == values[-1]
            matches_mean += published == sum(values, Decimal(0)) / Decimal(len(values))
        self.assertEqual(matches_last, 66)
        self.assertEqual(matches_mean, 0)


class TheVerifierTests(unittest.TestCase):
    def test_the_repository_data_passes(self) -> None:
        check = verifier()(verification_input(monthly_rows(), (HOUSING,)))
        self.assertEqual(check.status, AssertionStatus.PASSED)
        self.assertEqual(check.verifier_id, VERIFIER_ID)
        self.assertIn("last_observation", str(check.observed))

    def test_an_averaged_month_is_caught(self) -> None:
        weekly = weekly_by_month()
        rows = [dict(row) for row in monthly_rows()]
        month = str(rows[10]["month_start"])[:7]
        values = weekly[month]
        rows[10][HOUSING_COLUMN] = str(sum(values, Decimal(0)) / Decimal(len(values)))

        check = verifier()(verification_input(tuple(rows), (HOUSING,)))
        self.assertEqual(check.status, AssertionStatus.FAILED)
        self.assertEqual(check.failure_code, FAILURE_CODE)
        self.assertIn(month, str(check.observed))

    def test_a_single_wrong_month_among_66_is_still_caught(self) -> None:
        rows = [dict(row) for row in monthly_rows()]
        rows[3][HOUSING_COLUMN] = "999999"
        check = verifier()(verification_input(tuple(rows), (HOUSING,)))
        self.assertEqual(check.status, AssertionStatus.FAILED)
        self.assertEqual(check.failure_code, FAILURE_CODE)

    def test_a_rule_without_a_finer_source_is_not_testable(self) -> None:
        # `evds.housing_loan_rate` is a mean of weekly rates nobody packaged.
        check = verifier()(verification_input(monthly_rows(), (RATE,)))
        self.assertEqual(check.status, AssertionStatus.NOT_TESTABLE)
        self.assertEqual(check.failure_code, NOT_TESTABLE_CODE)
        self.assertIn(RATE, str(check.observed))

    def test_one_unprovable_series_blocks_even_beside_a_provable_one(self) -> None:
        """A partial answer here would be the assumption the file exists to stop."""

        check = verifier()(verification_input(monthly_rows(), (HOUSING, RATE)))
        self.assertEqual(check.status, AssertionStatus.NOT_TESTABLE)
        self.assertIn(RATE, str(check.observed))

    def test_an_as_is_only_table_has_no_rule_to_check(self) -> None:
        check = verifier()(verification_input(monthly_rows(), ("evds.cpi",)))
        self.assertEqual(check.status, AssertionStatus.NOT_APPLICABLE)

    def test_missing_series_ids_are_not_testable_rather_than_passed(self) -> None:
        data = VerificationInput(
            run_id="run_frequency",
            script_ref=ScriptRef(
                script_id="analyze_housing_credit_rate", version="1.0.0"
            ),
            table_rows=monthly_rows(),
            evidence={"evidence_id": "ev_1"},
        )
        check = verifier()(data)
        self.assertEqual(check.status, AssertionStatus.NOT_TESTABLE)
        self.assertEqual(check.failure_code, NOT_TESTABLE_CODE)

    def test_an_unregistered_series_is_left_to_the_series_binding_verifier(self) -> None:
        # Two checks failing under two codes for one cause would tell a reader
        # there are two problems.
        check = verifier()(verification_input(monthly_rows(), ("bddk.not_a_series",)))
        self.assertEqual(check.status, AssertionStatus.NOT_APPLICABLE)

    def test_the_verifier_is_registered_under_its_contract_id(self) -> None:
        self.assertEqual(VERIFIER_ID, "lakehouse.frequency_rule_applied")
        self.assertIn(VERIFIER_ID, VERIFIERS)


class TheCatalogCarriesTheSourceTests(unittest.TestCase):
    def test_only_the_two_bddk_series_declare_a_recompute_source(self) -> None:
        bindings = load_bindings(ROOT)
        recomputable = sorted(
            series_id for series_id, binding in bindings.items() if binding.recomputable
        )
        self.assertEqual(
            recomputable, ["bddk.consumer_loans.total", "bddk.housing_loans.total"]
        )

    def test_the_declared_source_is_a_registered_dataset(self) -> None:
        from peanottsmor.lakehouse import load_datasets

        datasets = load_datasets(ROOT)
        for binding in load_bindings(ROOT).values():
            if binding.recomputable:
                self.assertIn(binding.recompute_dataset_id, datasets)


if __name__ == "__main__":
    unittest.main()
