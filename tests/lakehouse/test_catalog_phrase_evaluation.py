"""How a resolution is judged against its labels (T04.0).

The rules pinned here are the review decisions: an `exact` on a phrase no single
series answers is wrong; an `exact` on a labelled target counts only if the
series can actually be run; top-k is only defined for single-target phrases.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from peanottsmor.catalog.evaluation import (
    PhraseCase,
    PhraseSuite,
    evaluate_case,
    evaluate_suite,
)
from peanottsmor.contracts import CatalogStatus, SeriesMeta, TrustLevel
from peanottsmor.contracts.common import CumulationType, Frequency, MeasureType


def _meta(
    series_id: str,
    name: str,
    *,
    aliases: tuple[str, ...] = (),
    status: CatalogStatus = CatalogStatus.READY,
) -> SeriesMeta:
    return SeriesMeta(
        series_id=series_id,
        source="bddk",
        source_series_code="TEST",
        name_tr=name,
        aliases=list(aliases),
        frequency=Frequency.MONTHLY,
        measure_type=MeasureType.STOCK,
        cumulation=CumulationType.NONE,
        unit="million_try",
        coverage_start="2021-01",
        coverage_end="2026-06",
        status=status,
        aggregation_rule="last_observation",
        catalog_revision="test@1",
        trust=TrustLevel.AUTHORITATIVE,
    )


CATALOG = (
    _meta("curated.consumer", "Tuketici kredileri ay sonu", aliases=("ay sonu tuketici kredileri",)),
    _meta("raw.consumer", "Tuketici Kredileri - Sektor - Toplam"),
    _meta("curated.housing", "Konut kredileri", aliases=("konut kredisi",)),
    _meta("curated.cpi", "TUFE", aliases=("tufe",)),
    _meta("metadata_only.cards", "Kredi kartlari", aliases=("kredi karti",)),
)
BOUND = {"curated.consumer", "raw.consumer", "curated.housing", "curated.cpi"}


def _executable(series_id: str) -> bool:
    series = next(s for s in CATALOG if s.series_id == series_id)
    return series.status.usable and series_id in BOUND


def _case(**fields: object) -> PhraseCase:
    return PhraseCase.model_validate({"id": "T1", "group": "test", **fields})


def _evaluate(case: PhraseCase):
    return evaluate_case(case, catalog=CATALOG, bank_groups=None, executable=_executable)


def test_exact_on_an_acceptable_target_is_correct_whichever_one_it_is() -> None:
    outcome = _evaluate(
        _case(
            phrase="ay sonu tuketici kredileri",
            category="acceptable_series",
            expected=["raw.consumer", "curated.consumer"],
            canonical="curated.consumer",
        )
    )

    assert outcome.verdict == "exact"
    assert outcome.correct_exact and not outcome.false_exact
    assert outcome.target_rank == 1


def test_exact_on_a_target_without_data_is_not_a_correct_exact() -> None:
    outcome = _evaluate(
        _case(phrase="kredi karti", category="series", expected=["metadata_only.cards"])
    )

    assert outcome.verdict == "exact"
    assert outcome.exact_not_executable
    assert not outcome.correct_exact and not outcome.false_exact
    assert outcome.target_rank == 1, "it still names the right series, so top-k counts it"


def test_exact_on_the_wrong_series_is_a_false_exact() -> None:
    outcome = _evaluate(_case(phrase="konut kredisi", category="series", expected=["curated.cpi"]))

    assert outcome.false_exact and not outcome.correct_exact


@pytest.mark.parametrize(
    ("category", "labels"),
    [
        ("derived", {"components": ["curated.housing", "curated.cpi"]}),
        ("multi_series", {"expected": ["curated.housing", "curated.cpi"]}),
        ("none", {}),
    ],
)
def test_any_exact_on_a_phrase_no_single_series_answers_is_false(
    category: str, labels: dict[str, list[str]]
) -> None:
    outcome = _evaluate(_case(phrase="konut kredisi", category=category, **labels))

    assert outcome.verdict == "exact"
    assert outcome.false_exact
    assert outcome.target_rank is None, "top-k is only defined for single-target phrases"


def test_none_is_unexpected_only_where_a_target_exists() -> None:
    missing = _evaluate(_case(phrase="hayat pahalılığı", category="series", expected=["curated.cpi"]))
    derived = _evaluate(
        _case(phrase="hayat pahalılığı", category="derived", components=["curated.cpi", "curated.housing"])
    )
    absent = _evaluate(_case(phrase="hayat pahalılığı", category="none"))

    assert missing.verdict == derived.verdict == absent.verdict == "none"
    assert missing.unexpected_none
    assert not derived.unexpected_none
    assert not absent.unexpected_none


def test_evaluation_resolves_through_the_reviewed_synonyms() -> None:
    # T04.4: the gate sees what `catalog search` sees, so "enflasyon" reaches
    # TÜFE through the dictionary and its top-k counts the synonym's ranking.
    outcome = _evaluate(_case(phrase="enflasyon", category="series", expected=["curated.cpi"]))

    assert outcome.verdict == "exact"
    assert outcome.correct_exact
    assert outcome.target_rank == 1


def test_metrics_count_top_k_over_single_target_phrases_only() -> None:
    suite = PhraseSuite(
        schema_version="1.0",
        suite_id="test",
        review_status="reviewed",
        cases=(
            _case(id="A", phrase="konut kredisi", category="series", expected=["curated.housing"]),
            _case(id="B", phrase="hayat pahalılığı", category="series", expected=["curated.cpi"]),
            _case(id="C", phrase="konut kredisi", category="multi_series",
                  expected=["curated.housing", "curated.cpi"]),
            _case(id="D", phrase="asgari ucret", category="none"),
        ),
    )

    _, metrics = evaluate_suite(suite, catalog=CATALOG, bank_groups=None, executable=_executable)

    assert metrics.single_target_cases == 2
    assert metrics.top_k_hits == {"top_1": 1, "top_5": 1, "top_10": 1}
    assert (metrics.correct_exact, metrics.false_exact, metrics.unexpected_none) == (1, 1, 1)
    assert (metrics.none_cases, metrics.none_correct) == (1, 1)


@pytest.mark.parametrize(
    "fields",
    [
        {"phrase": "x", "category": "series", "expected": ["a", "b"]},
        {"phrase": "x", "category": "acceptable_series", "expected": ["a"]},
        {"phrase": "x", "category": "acceptable_series", "expected": ["a", "b"], "canonical": "c"},
        {"phrase": "x", "category": "derived", "expected": ["a"], "components": ["a", "b"]},
        {"phrase": "x", "category": "none", "expected": ["a"]},
        {"phrase": "x", "category": "series", "expected": ["a"], "components": ["b", "c"]},
    ],
)
def test_labels_inconsistent_with_their_category_are_refused(fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _case(**fields)


def test_known_failure_lists_may_only_name_cases_in_the_suite() -> None:
    with pytest.raises(ValidationError):
        PhraseSuite(
            schema_version="1.0",
            suite_id="test",
            review_status="reviewed",
            cases=(_case(phrase="tufe", category="series", expected=["curated.cpi"]),),
            known_false_exact=("MISSING",),
        )
