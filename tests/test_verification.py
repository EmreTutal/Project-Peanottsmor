"""Each verifier is shown a table that is wrong on purpose.

A verifier that only ever sees correct input proves nothing: it would pass just
as happily if its body were `return passed(...)`. So every test here corrupts
exactly one property of a known-good table and asserts both that the check
fails and which failure code it names — the code is what the engine routes on.

The tables are written out here rather than produced by the recipes. That keeps
the expected counters hand-computable, and it keeps the verifiers away from the
code they are supposed to be independent of.
"""

from __future__ import annotations

import unittest

from peanottsmor.contracts import (
    ExecutionStatus,
    RecipePayload,
    ScriptRef,
    ScriptResult,
)
from peanottsmor.contracts.common import AssertionStatus
from peanottsmor.verification import (
    VERIFIERS,
    VerifierRegistryError,
    require_registered_verifiers,
    verify_recipe_payload,
)
from peanottsmor.verification import common, deflate, housing
from peanottsmor.verification.base import VerificationInput


Q01_REF = ScriptRef(script_id="analyze_housing_credit_rate", version="1.0.0")
Q02_REF = ScriptRef(script_id="deflate_housing_credit", version="1.0.0")

NOMINAL_WARNING = (
    "Konut kredisi değerleri nominal TL'dir; enflasyondan arındırılmamıştır."
)
DATASET_HASH = "a" * 64
REAL_COLUMN = "housing_loans_real_2021_02_try_million"

# Four months, hand-built so the two claimed counters can be read off by eye:
# the rate falls in February and March, and only in March does credit fail to
# rise. Everything downstream is checked against those two facts.
Q01_ROWS: tuple[dict[str, object], ...] = (
    {
        "month_start": "2021-01-01",
        "housing_loans_total_try_million": 100.0,
        "housing_loan_rate_percent": 20.0,
    },
    {
        "month_start": "2021-02-01",
        "housing_loans_total_try_million": 110.0,
        "housing_loan_rate_percent": 19.0,
    },
    {
        "month_start": "2021-03-01",
        "housing_loans_total_try_million": 105.0,
        "housing_loan_rate_percent": 18.0,
    },
    {
        "month_start": "2021-04-01",
        "housing_loans_total_try_million": 120.0,
        "housing_loan_rate_percent": 19.0,
    },
)

Q01_SUMMARY: dict[str, object] = {
    "start_month": "2021-01",
    "end_month": "2021-04",
    "month_count": 4,
    "rate_decreased_month_count": 2,
    "rate_down_credit_not_increased_month_count": 1,
    "rate_down_credit_not_increased_months": ["2021-03"],
}

# Deflated to February prices with CPI 100, 110, 121, 133.1: real sits above
# nominal before the base month, equals it at the base month, and below it
# after — one crossing, which is what the metamorphic check allows.
Q02_ROWS: tuple[dict[str, object], ...] = (
    {**Q01_ROWS[0], REAL_COLUMN: 110.0},
    {**Q01_ROWS[1], REAL_COLUMN: 110.0},
    {**Q01_ROWS[2], REAL_COLUMN: 95.45},
    {**Q01_ROWS[3], REAL_COLUMN: 99.17},
)

Q02_SUMMARY: dict[str, object] = {
    "month_count": 4,
    "base_month": "2021-02",
    "cpi_index_base": "2025=100",
    "real_column": REAL_COLUMN,
    "base_month_defaulted": False,
}


def _q01(**overrides: object) -> VerificationInput:
    payload: dict[str, object] = {
        "run_id": "run_1",
        "script_ref": Q01_REF,
        "arguments": {"start_month": "2021-01", "end_month": "2021-04"},
        "table_rows": Q01_ROWS,
        "summary": dict(Q01_SUMMARY),
        "evidence": {
            "evidence_id": "q01-housing-credit-rate-v1",
            "dataset_sha256": DATASET_HASH,
            "series_ids": ["bddk.housing_loans.total", "evds.housing_loan_rate"],
        },
        "warnings_tr": (NOMINAL_WARNING,),
        "sources": ("https://www.bddk.gov.tr/BultenHaftalik/tr/Gelismis",),
    }
    payload.update(overrides)
    return VerificationInput(**payload)  # type: ignore[arg-type]


def _q02(**overrides: object) -> VerificationInput:
    payload: dict[str, object] = {
        "run_id": "run_2",
        "script_ref": Q02_REF,
        "arguments": {"base_month": "2021-02"},
        "table_rows": Q02_ROWS,
        "summary": dict(Q02_SUMMARY),
        "evidence": {
            "evidence_id": "q02-deflated-housing-credit-v1",
            "dataset_sha256": DATASET_HASH,
            "series_ids": ["evds.cpi"],
        },
        "warnings_tr": (),
        "sources": ("https://evds3.tcmb.gov.tr/tumSeriler/2005/bie_tukfiy2025",),
        "parent_rows": Q01_ROWS,
        "requested_reference_month": "2021-02",
    }
    payload.update(overrides)
    return VerificationInput(**payload)  # type: ignore[arg-type]


class VerifierTestCase(unittest.TestCase):
    def assertPassed(self, check) -> None:
        self.assertEqual(check.status, AssertionStatus.PASSED, check.observed)
        self.assertIsNone(check.failure_code)

    def assertFailedWith(self, check, failure_code: str) -> None:
        self.assertEqual(check.status, AssertionStatus.FAILED, check.observed)
        self.assertEqual(check.failure_code, failure_code, check.observed)


class HousingRowCountTests(VerifierTestCase):
    def test_a_complete_period_passes(self) -> None:
        self.assertPassed(housing.verify_row_count(_q01()))

    def test_a_missing_month_is_caught(self) -> None:
        self.assertFailedWith(
            housing.verify_row_count(_q01(table_rows=Q01_ROWS[:3])),
            "row_count_mismatch",
        )

    def test_an_extra_month_is_caught(self) -> None:
        extra = (*Q01_ROWS, {**Q01_ROWS[-1], "month_start": "2021-05-01"})
        self.assertFailedWith(
            housing.verify_row_count(_q01(table_rows=extra)), "row_count_mismatch"
        )

    def test_a_request_without_a_period_cannot_be_checked(self) -> None:
        self.assertFailedWith(
            housing.verify_row_count(_q01(arguments={})), "requested_period_missing"
        )


class HousingMonthKeysTests(VerifierTestCase):
    def test_consecutive_ascending_months_pass(self) -> None:
        self.assertPassed(housing.verify_month_keys(_q01()))

    def test_a_reordered_table_is_caught(self) -> None:
        shuffled = (Q01_ROWS[1], Q01_ROWS[0], Q01_ROWS[2], Q01_ROWS[3])
        self.assertFailedWith(
            housing.verify_month_keys(_q01(table_rows=shuffled)),
            "month_keys_mismatch",
        )

    def test_a_repeated_month_is_caught(self) -> None:
        repeated = (Q01_ROWS[0], Q01_ROWS[0], Q01_ROWS[1], Q01_ROWS[2])
        self.assertFailedWith(
            housing.verify_month_keys(_q01(table_rows=repeated)),
            "month_keys_mismatch",
        )

    def test_a_mid_month_date_is_caught(self) -> None:
        # The month key would still read 2021-03, so only the day reveals it.
        mid_month = (
            *Q01_ROWS[:2],
            {**Q01_ROWS[2], "month_start": "2021-03-15"},
            Q01_ROWS[3],
        )
        self.assertFailedWith(
            housing.verify_month_keys(_q01(table_rows=mid_month)),
            "month_keys_not_first_of_month",
        )


class HousingRateCountersTests(VerifierTestCase):
    def test_the_hand_computed_counters_agree(self) -> None:
        check = housing.verify_rate_counters(_q01())
        self.assertPassed(check)
        self.assertIn("2", str(check.observed))

    def test_an_inflated_claim_is_caught(self) -> None:
        summary = {**Q01_SUMMARY, "rate_decreased_month_count": 3}
        self.assertFailedWith(
            housing.verify_rate_counters(_q01(summary=summary)),
            "counter_disagreement",
        )

    def test_a_wrong_exception_month_is_caught(self) -> None:
        # The count is right but the month named is not, which a counter-only
        # comparison would miss.
        summary = {
            **Q01_SUMMARY,
            "rate_down_credit_not_increased_months": ["2021-02"],
        }
        self.assertFailedWith(
            housing.verify_rate_counters(_q01(summary=summary)),
            "counter_disagreement",
        )

    def test_a_table_that_contradicts_its_own_counters_is_caught(self) -> None:
        # Credit rises in March, so the exception the summary claims no longer
        # exists in the data.
        fixed = (
            *Q01_ROWS[:2],
            {**Q01_ROWS[2], "housing_loans_total_try_million": 130.0},
            Q01_ROWS[3],
        )
        self.assertFailedWith(
            housing.verify_rate_counters(_q01(table_rows=fixed)),
            "counter_disagreement",
        )

    def test_a_missing_rate_column_is_not_passed_silently(self) -> None:
        stripped = tuple(
            {k: v for k, v in row.items() if k != "housing_loan_rate_percent"}
            for row in Q01_ROWS
        )
        self.assertFailedWith(
            housing.verify_rate_counters(_q01(table_rows=stripped)),
            "counter_columns_unreadable",
        )


class HousingNominalWarningTests(VerifierTestCase):
    def test_the_nominal_caveat_is_present(self) -> None:
        self.assertPassed(housing.verify_nominal_warning(_q01()))

    def test_no_warning_at_all_is_caught(self) -> None:
        self.assertFailedWith(
            housing.verify_nominal_warning(_q01(warnings_tr=())),
            "nominal_warning_missing",
        )

    def test_an_unrelated_warning_does_not_count(self) -> None:
        self.assertFailedWith(
            housing.verify_nominal_warning(_q01(warnings_tr=("Tablo kısaltıldı.",))),
            "nominal_warning_missing",
        )


class EvidenceBindingTests(VerifierTestCase):
    def test_a_fully_bound_result_passes(self) -> None:
        self.assertPassed(common.verify_evidence_binding(_q01()))

    def test_a_truncated_dataset_hash_is_caught(self) -> None:
        evidence = {
            "evidence_id": "x",
            "dataset_sha256": DATASET_HASH[:32],
            "series_ids": ["s"],
        }
        self.assertFailedWith(
            common.verify_evidence_binding(_q01(evidence=evidence)),
            common.FAILURE_CODE,
        )

    def test_missing_series_ids_are_caught(self) -> None:
        evidence = {
            "evidence_id": "x",
            "dataset_sha256": DATASET_HASH,
            "series_ids": [],
        }
        self.assertFailedWith(
            common.verify_evidence_binding(_q01(evidence=evidence)),
            common.FAILURE_CODE,
        )

    def test_a_result_without_sources_is_caught(self) -> None:
        self.assertFailedWith(
            common.verify_evidence_binding(_q01(sources=())), common.FAILURE_CODE
        )

    def test_an_unpublished_source_is_caught(self) -> None:
        self.assertFailedWith(
            common.verify_evidence_binding(_q01(sources=("file:///tmp/notes.txt",))),
            common.FAILURE_CODE,
        )


class DeflateColumnsPreservedTests(VerifierTestCase):
    def test_one_added_real_column_passes(self) -> None:
        self.assertPassed(deflate.verify_columns_preserved(_q02()))

    def test_a_dropped_parent_column_is_caught(self) -> None:
        stripped = tuple(
            {k: v for k, v in row.items() if k != "housing_loan_rate_percent"}
            for row in Q02_ROWS
        )
        self.assertFailedWith(
            deflate.verify_columns_preserved(_q02(table_rows=stripped)),
            "parent_columns_dropped",
        )

    def test_a_second_new_column_is_caught(self) -> None:
        chatty = tuple({**row, "notes": "x"} for row in Q02_ROWS)
        self.assertFailedWith(
            deflate.verify_columns_preserved(_q02(table_rows=chatty)),
            "unexpected_columns_added",
        )

    def test_a_continuation_without_a_parent_is_caught(self) -> None:
        self.assertFailedWith(
            deflate.verify_columns_preserved(_q02(parent_rows=None)),
            "missing_active_artifact",
        )


class DeflateRowKeysTests(VerifierTestCase):
    def test_identical_month_keys_pass(self) -> None:
        self.assertPassed(deflate.verify_row_keys_preserved(_q02()))

    def test_a_dropped_row_is_caught(self) -> None:
        self.assertFailedWith(
            deflate.verify_row_keys_preserved(_q02(table_rows=Q02_ROWS[:3])),
            "row_keys_changed",
        )

    def test_a_reordered_row_is_caught(self) -> None:
        shuffled = (Q02_ROWS[1], Q02_ROWS[0], Q02_ROWS[2], Q02_ROWS[3])
        self.assertFailedWith(
            deflate.verify_row_keys_preserved(_q02(table_rows=shuffled)),
            "row_keys_changed",
        )


class DeflateBaseMonthIdentityTests(VerifierTestCase):
    def test_real_equals_nominal_at_the_base_month(self) -> None:
        self.assertPassed(deflate.verify_base_month_identity(_q02()))

    def test_a_deflator_that_is_not_one_at_the_base_month_is_caught(self) -> None:
        broken = (
            Q02_ROWS[0],
            {**Q02_ROWS[1], REAL_COLUMN: 118.0},
            *Q02_ROWS[2:],
        )
        self.assertFailedWith(
            deflate.verify_base_month_identity(_q02(table_rows=broken)),
            "base_month_identity_broken",
        )

    def test_a_base_month_outside_the_table_is_caught(self) -> None:
        summary = {**Q02_SUMMARY, "base_month": "2030-01"}
        self.assertFailedWith(
            deflate.verify_base_month_identity(_q02(summary=summary)),
            "base_month_not_in_table",
        )

    def test_an_unreported_base_month_is_caught(self) -> None:
        summary = {k: v for k, v in Q02_SUMMARY.items() if k != "base_month"}
        self.assertFailedWith(
            deflate.verify_base_month_identity(_q02(summary=summary)),
            "base_month_not_reported",
        )


class DeflateReferenceMonthTests(VerifierTestCase):
    def test_the_requested_month_is_the_month_used(self) -> None:
        self.assertPassed(deflate.verify_reference_month_matches_request(_q02()))

    def test_a_substituted_month_is_caught(self) -> None:
        # The user asked for March; the run used February and said so. This is
        # the failure the whole month extractor exists to surface.
        check = deflate.verify_reference_month_matches_request(
            _q02(requested_reference_month="2021-03")
        )
        self.assertFailedWith(check, "explicit_constraint_unbound")

    def test_a_default_is_reported_rather_than_passed(self) -> None:
        summary = {**Q02_SUMMARY, "base_month": "2021-04", "base_month_defaulted": True}
        check = deflate.verify_reference_month_matches_request(
            _q02(summary=summary, requested_reference_month=None)
        )
        self.assertEqual(check.status, AssertionStatus.NOT_APPLICABLE)
        self.assertEqual(check.severity, "warning")

    def test_a_default_that_is_not_the_last_active_month_is_refused(self) -> None:
        summary = {**Q02_SUMMARY, "base_month_defaulted": True}
        self.assertFailedWith(
            deflate.verify_reference_month_matches_request(
                _q02(summary=summary, requested_reference_month=None)
            ),
            "explicit_constraint_unbound",
        )
    def test_a_month_chosen_without_being_asked_for_is_caught(self) -> None:
        # Nothing in the question named a month, yet the run reports a bound
        # constraint: the answer would describe a requirement the user never set.
        check = deflate.verify_reference_month_matches_request(
            _q02(requested_reference_month=None)
        )
        self.assertFailedWith(check, "explicit_constraint_unbound")


class DeflateDirectionTests(VerifierTestCase):
    def test_a_single_crossing_passes(self) -> None:
        self.assertPassed(deflate.verify_real_vs_nominal_direction(_q02()))

    def test_an_oscillating_deflator_is_caught(self) -> None:
        # Real falls below nominal in March and climbs back above it in April.
        # A single reference month cannot produce that: the ratio would have to
        # move back across 1, which means the base was not held fixed.
        oscillating = (
            Q02_ROWS[0],
            Q02_ROWS[1],
            Q02_ROWS[2],
            {**Q02_ROWS[3], REAL_COLUMN: 130.0},
        )
        self.assertFailedWith(
            deflate.verify_real_vs_nominal_direction(_q02(table_rows=oscillating)),
            "deflator_direction_inconsistent",
        )

    def test_a_missing_real_column_is_caught(self) -> None:
        summary = {**Q02_SUMMARY, "real_column": "housing_loans_real_nonexistent"}
        self.assertFailedWith(
            deflate.verify_real_vs_nominal_direction(_q02(summary=summary)),
            "deflated_columns_unreadable",
        )


class RegistryTests(unittest.TestCase):
    def test_every_verifier_named_by_a_plan_template_exists(self) -> None:
        from peanottsmor.orchestration.engine import PLAN_TEMPLATES

        for template in PLAN_TEMPLATES.values():
            require_registered_verifiers(template.verifier_ids)

    def test_an_unknown_verifier_is_a_refusal_not_a_skip(self) -> None:
        with self.assertRaises(VerifierRegistryError):
            require_registered_verifiers(["housing.row_count", "made.up"])

    def test_the_registry_has_no_unreachable_entries(self) -> None:
        """Reachable from a plan, or listed as pending with a stated reason.

        A verifier nobody runs is worse than a missing one: the registry reads
        as coverage the plans do not have. `PENDING_VERIFIERS` is the only way
        to be in the registry without a template, and it costs a written reason.
        """

        from peanottsmor.orchestration.engine import PLAN_TEMPLATES
        from peanottsmor.verification.registry import PENDING_VERIFIERS

        declared = {
            verifier_id
            for template in PLAN_TEMPLATES.values()
            for verifier_id in template.verifier_ids
        }
        self.assertEqual(set(VERIFIERS), declared | set(PENDING_VERIFIERS))
        self.assertEqual(declared & set(PENDING_VERIFIERS), set())
        for verifier_id, reason in PENDING_VERIFIERS.items():
            self.assertIn(verifier_id, VERIFIERS)
            self.assertGreater(len(reason), 40, f"{verifier_id}: gerekce yazilmamis")


class VerifyRecipePayloadTests(unittest.TestCase):
    def _payload(self, *, rows=Q01_ROWS, summary=None) -> RecipePayload:
        return RecipePayload(
            result=ScriptResult(
                status=ExecutionStatus.OK,
                script_ref=Q01_REF,
                summary=dict(summary or Q01_SUMMARY),
                evidence_ids=["q01-housing-credit-rate-v1"],
                sources=["https://www.bddk.gov.tr/BultenHaftalik/tr/Gelismis"],
                warnings_tr=[NOMINAL_WARNING],
            ),
            answer_tr="dört ay incelendi",
            table_rows=[dict(row) for row in rows],
            evidence={
                "evidence_id": "q01-housing-credit-rate-v1",
                "dataset_sha256": DATASET_HASH,
                "series_ids": ["bddk.housing_loans.total"],
            },
        )

    def _report(self, **overrides):
        options: dict[str, object] = {
            "run_id": "run_1",
            "script_ref": Q01_REF,
            "arguments": {"start_month": "2021-01", "end_month": "2021-04"},
            "payload": self._payload(),
            "verifier_ids": (
                housing.ROW_COUNT_ID,
                housing.MONTH_KEYS_ID,
                housing.RATE_COUNTERS_ID,
                housing.NOMINAL_WARNING_ID,
                common.VERIFIER_ID,
            ),
            "requirement_ids": ("R_housing_credit_rate_table",),
        }
        options.update(overrides)
        return verify_recipe_payload(**options)  # type: ignore[arg-type]

    def test_a_clean_run_is_safe_to_synthesize_and_covers_its_requirement(self) -> None:
        report = self._report()
        self.assertTrue(report.safe_to_synthesize)
        self.assertEqual(report.blocking_failure_codes, ())
        self.assertEqual(
            report.covered_requirement_ids, ("R_housing_credit_rate_table",)
        )

    def test_a_failed_run_covers_nothing(self) -> None:
        # A requirement is only covered by a claim that passed; leaving it
        # marked covered would let synthesis proceed on a broken result.
        report = self._report(payload=self._payload(rows=Q01_ROWS[:3]))
        self.assertFalse(report.safe_to_synthesize)
        self.assertIn("row_count_mismatch", report.blocking_failure_codes)
        self.assertEqual(report.covered_requirement_ids, ())

    def test_the_same_result_is_verified_to_the_same_report_id(self) -> None:
        self.assertEqual(self._report().report_id, self._report().report_id)

    def test_a_different_result_gets_a_different_report_id(self) -> None:
        other = self._report(payload=self._payload(rows=Q01_ROWS[:3]))
        self.assertNotEqual(self._report().report_id, other.report_id)

    def test_only_the_verifiers_the_plan_bound_are_run(self) -> None:
        report = self._report(verifier_ids=(housing.ROW_COUNT_ID,))
        self.assertEqual(
            [check.verifier_id for check in report.checks], [housing.ROW_COUNT_ID]
        )
