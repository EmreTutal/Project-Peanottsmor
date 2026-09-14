"""The reference-month extractor, driven by its own fixture.

The fixture is the specification: twenty-three Turkish ways of naming — or
failing to name — the month a table should be deflated to. It was written
before the extractor and fixes the support boundary, so the extractor is judged
against it rather than against itself.

The second half of this file is the decision table. Extracting a month is only
useful if the runtime does something different for each outcome, and the thing
it must never do is run with a month the user did not ask for.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import pydantic

from peanottsmor.orchestration.constraints import (
    ReferenceMonthExtraction,
    extract_reference_month,
    reference_month_error_code,
)


FIXTURE = Path(__file__).parent / "fixtures" / "reference_month_expressions_v1.json"


def _suite() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _extract(case: dict) -> ReferenceMonthExtraction:
    context = case.get("context") or {}
    return extract_reference_month(
        case["input_tr"],
        active_artifact_end_month=context.get("active_artifact_end_month"),
    )


class FixtureIsTheSpecificationTests(unittest.TestCase):
    def test_every_expression_is_classified_as_the_fixture_says(self) -> None:
        for case in _suite()["cases"]:
            with self.subTest(case=case["id"]):
                extraction = _extract(case)
                self.assertEqual(extraction.status, case["expected_status"])
                self.assertEqual(extraction.month, case["expected_month"])

    def test_every_decision_names_the_rule_that_made_it(self) -> None:
        # The rule id is what makes a wrong classification debuggable: it says
        # which pattern fired, not merely that something did.
        for case in _suite()["cases"]:
            with self.subTest(case=case["id"]):
                self.assertEqual(_extract(case).rule_id, case["rule_id"])

    def test_the_fixture_still_covers_all_four_states(self) -> None:
        states = {case["expected_status"] for case in _suite()["cases"]}
        self.assertEqual(states, {"absent", "exact", "unresolved", "multiple"})

    def test_only_an_exact_reading_carries_a_month(self) -> None:
        for case in _suite()["cases"]:
            with self.subTest(case=case["id"]):
                extraction = _extract(case)
                self.assertEqual(
                    extraction.month is not None, extraction.status == "exact"
                )


class TurkishSpellingTests(unittest.TestCase):
    """The cases that exist because Turkish casing is not ASCII casing."""

    def test_dotted_and_dotless_capitals_both_resolve(self) -> None:
        for text in (
            "HAZİRAN 2024 baz ayı ile hesapla.",
            "HAZIRAN 2024 baz ayı ile hesapla.",
        ):
            with self.subTest(text=text):
                self.assertEqual(extract_reference_month(text).month, "2024-06")

    def test_a_month_without_a_year_is_not_guessed(self) -> None:
        # "Haziran fiyatlarıyla" names a month but not which June.
        extraction = extract_reference_month("Haziran fiyatlarıyla reel hale getir.")
        self.assertEqual(extraction.status, "unresolved")
        self.assertIsNone(extraction.month)

    def test_numeric_separators_are_all_accepted(self) -> None:
        for text in (
            "2024-06 fiyatlarıyla reel hale getir.",
            "2024/06 bazlı reel kredi sütunu oluştur.",
            "2024.06 referans ayıyla deflate et.",
        ):
            with self.subTest(text=text):
                self.assertEqual(extract_reference_month(text).month, "2024-06")


class NotEveryYearIsAReferenceMonthTests(unittest.TestCase):
    """Numbers that look like a month request but are not one."""

    def test_an_index_base_is_not_a_reference_month(self) -> None:
        # "TÜFE 2025=100" describes the index, not the prices to convert to.
        extraction = extract_reference_month(
            "TÜFE 2025=100 endeksiyle reel hale getir."
        )
        self.assertEqual(extraction.status, "absent")

    def test_a_row_period_is_not_a_reference_month(self) -> None:
        extraction = extract_reference_month(
            "Haziran ayındaki satırı koru; tabloyu reel hale getir."
        )
        self.assertEqual(extraction.status, "absent")

    def test_a_bare_continuation_names_nothing(self) -> None:
        self.assertEqual(
            extract_reference_month("Bu tabloyu reel hale getir.").status, "absent"
        )


class DecisionTableTests(unittest.TestCase):
    """What the runtime is allowed to do with each of the four states."""

    def _extraction(self, status: str, **overrides: object) -> ReferenceMonthExtraction:
        payload: dict[str, object] = {"status": status, "rule_id": "test"}
        if status == "exact":
            payload["month"] = "2024-06"
        if status == "multiple":
            payload["candidates"] = ("2024-06", "2024-07")
        payload.update(overrides)
        return ReferenceMonthExtraction(**payload)  # type: ignore[arg-type]

    def test_an_exact_month_the_model_matched_may_run(self) -> None:
        self.assertIsNone(
            reference_month_error_code(self._extraction("exact"), "2024-06")
        )

    def test_an_exact_month_the_model_ignored_is_blocked(self) -> None:
        # The single most dangerous case: the user named June, the model chose
        # something else, and without this the answer would silently be about
        # the wrong month.
        self.assertEqual(
            reference_month_error_code(self._extraction("exact"), "2025-12"),
            "explicit_constraint_unbound",
        )

    def test_an_exact_month_the_model_dropped_is_blocked(self) -> None:
        self.assertEqual(
            reference_month_error_code(self._extraction("exact"), None),
            "explicit_constraint_unbound",
        )

    def test_an_absent_month_may_fall_back_to_the_default(self) -> None:
        self.assertIsNone(reference_month_error_code(self._extraction("absent"), None))

    def test_an_absent_month_the_model_invented_is_blocked(self) -> None:
        # Nothing in the question named a month, so a bound month came from the
        # model rather than from the user.
        self.assertEqual(
            reference_month_error_code(self._extraction("absent"), "2024-06"),
            "unexpected_constraint",
        )

    def test_an_unresolved_month_always_asks(self) -> None:
        for supplied in (None, "2024-06", "2019-01"):
            with self.subTest(supplied=supplied):
                self.assertEqual(
                    reference_month_error_code(self._extraction("unresolved"), supplied),
                    "unresolved_reference_month",
                )

    def test_two_candidate_months_always_ask(self) -> None:
        # Picking one of two stated months is a choice only the user can make,
        # even when the model picked one of them.
        for supplied in (None, "2024-06", "2024-07"):
            with self.subTest(supplied=supplied):
                self.assertEqual(
                    reference_month_error_code(self._extraction("multiple"), supplied),
                    "ambiguous_reference_month",
                )


class ExtractionShapeTests(unittest.TestCase):
    def test_a_month_without_an_exact_status_is_refused(self) -> None:
        with self.assertRaises(pydantic.ValidationError):
            ReferenceMonthExtraction(
                status="unresolved", month="2024-06", rule_id="test"
            )

    def test_an_exact_status_without_a_month_is_refused(self) -> None:
        with self.assertRaises(pydantic.ValidationError):
            ReferenceMonthExtraction(status="exact", rule_id="test")

    def test_an_ambiguous_reading_needs_at_least_two_candidates(self) -> None:
        with self.assertRaises(pydantic.ValidationError):
            ReferenceMonthExtraction(
                status="multiple", candidates=("2024-06",), rule_id="test"
            )
