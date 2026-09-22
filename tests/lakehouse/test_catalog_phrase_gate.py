"""T04.0 offline gate: the resolver on the reviewed phrase set, over a pinned slice.

This is a regression gate, not the measurement. Top-k is not asserted here --
the slice truncates rankings by construction; top-k is a full-catalog metric.
The slice is regenerated with `scripts/build_catalog_phrase_slice.py`, which
refuses to write one that changes any verdict. What the gate holds fixed is the set of phrases
that bind to a wrong series and the set that find nothing. A change may shrink
either set (and must then remove the fixed ids from the fixture, so the fix
cannot quietly regress); it may not add to them.
"""

from __future__ import annotations

import re

import pytest

from peanottsmor.catalog.bank_groups import BankGroupVocabulary, load_bank_groups
from peanottsmor.catalog.evaluation import PhraseOutcome, PhraseSuite, evaluate_suite
from tests.support.catalog import ROOT, PhraseSlice, load_phrase_slice, load_phrase_suite


@pytest.fixture(scope="module")
def suite() -> PhraseSuite:
    return load_phrase_suite()


@pytest.fixture(scope="module")
def phrase_slice() -> PhraseSlice:
    return load_phrase_slice()


@pytest.fixture(scope="module")
def outcomes(
    suite: PhraseSuite, phrase_slice: PhraseSlice
) -> dict[str, PhraseOutcome]:
    vocab: BankGroupVocabulary | None = load_bank_groups(ROOT)
    results, _ = evaluate_suite(
        suite,
        catalog=phrase_slice.catalog,
        bank_groups=vocab,
        executable=phrase_slice.executable,
        structure=phrase_slice.structure,
    )
    return {outcome.case_id: outcome for outcome in results}


def test_suite_is_reviewed_and_slice_is_pinned_to_a_bundle(
    suite: PhraseSuite, phrase_slice: PhraseSlice
) -> None:
    assert suite.review_status == "reviewed"
    assert re.fullmatch(r"[0-9a-f]{64}", phrase_slice.bundle_revision)


def test_every_labelled_target_is_in_the_slice(
    suite: PhraseSuite, phrase_slice: PhraseSlice
) -> None:
    present = {series.series_id for series in phrase_slice.catalog}
    missing = {
        case.id: sorted(set(case.targets) - present)
        for case in suite.cases
        if set(case.targets) - present
    }
    assert missing == {}


def test_false_exact_set_matches_the_known_list(
    suite: PhraseSuite, outcomes: dict[str, PhraseOutcome]
) -> None:
    actual = sorted(case_id for case_id, o in outcomes.items() if o.false_exact)
    new = sorted(set(actual) - set(suite.known_false_exact))
    fixed = sorted(set(suite.known_false_exact) - set(actual))
    assert not new, f"Yeni yanlis exact: {[(i, outcomes[i].exact_series_id) for i in new]}"
    assert not fixed, f"Duzelen yanlis exact; known_false_exact listesinden cikarin: {fixed}"


def test_unexpected_none_set_matches_the_known_list(
    suite: PhraseSuite, outcomes: dict[str, PhraseOutcome]
) -> None:
    actual = sorted(case_id for case_id, o in outcomes.items() if o.unexpected_none)
    new = sorted(set(actual) - set(suite.known_unexpected_none))
    fixed = sorted(set(suite.known_unexpected_none) - set(actual))
    assert not new, f"Yeni beklenmeyen none: {new}"
    assert not fixed, f"Duzelen none; known_unexpected_none listesinden cikarin: {fixed}"


def test_phrases_the_catalog_cannot_answer_stay_none(
    suite: PhraseSuite, outcomes: dict[str, PhraseOutcome]
) -> None:
    wrong = {
        case.id: outcomes[case.id].verdict
        for case in suite.cases
        if case.category == "none" and outcomes[case.id].verdict != "none"
    }
    assert wrong == {}


def test_every_correct_exact_is_executable(outcomes: dict[str, PhraseOutcome]) -> None:
    assert [i for i, o in outcomes.items() if o.exact_not_executable] == []
