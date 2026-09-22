"""`rank_series` is the measurement view of `resolve_series`, not a second resolver.

T04.0 needs top-k hit rates, and `resolve_series` only keeps the candidates tied
at the top score. `rank_series` returns every scoring series in a fixed order.
These tests pin that order and check that it scores exactly as the resolver
does, so a ranking can never disagree with the verdict it is measured against.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from peanottsmor.catalog import rank_series, resolve_series
from peanottsmor.catalog.bank_groups import BankGroupVocabulary, load_bank_groups
from peanottsmor.contracts import CatalogStatus, SeriesMeta, TrustLevel
from peanottsmor.contracts.common import CumulationType, Frequency, MeasureType

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def vocab() -> BankGroupVocabulary:
    loaded = load_bank_groups(ROOT)
    assert loaded is not None
    return loaded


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
    _meta("bddk.consumer_loans.total", "Tüketici kredileri toplam (kredi kartları hariç)",
          aliases=("tuketici kredisi", "tuketici kredileri")),
    _meta("bddk.monthly.t1.sektor.toplam", "Tüketici Kredileri - Konut - Sektör - Toplam"),
    _meta("bddk.monthly.t1.kamu.toplam", "Tüketici Kredileri - Konut - Kamu - Toplam"),
    _meta("bddk.monthly.t2.sektor.toplam", "Tüketici Kredileri - Taşıt - Sektör - Toplam"),
    _meta("bddk.monthly.a1.kamu.toplam", "Bilanço - Takipteki Alacaklar - Kamu - Toplam"),
    _meta("bddk.monthly.a1.yerli_ozel.toplam", "Bilanço - Takipteki Alacaklar - Yerli Özel - Toplam"),
    _meta("bddk.monthly.a0.kamu.toplam", "Bilanço - Takipteki Alacaklar Karşılığı - Kamu - Toplam",
          status=CatalogStatus.NEEDS_DEFINITION_CHECK),
    _meta("evds.cpi", "Tüketici Fiyat Endeksi genel", aliases=("tufe",)),
)


def test_ranking_orders_by_score_then_usability_then_series_id() -> None:
    ranked = rank_series("tüketici kredileri toplam", catalog=CATALOG)

    ids = [candidate.series_id for candidate in ranked]
    # The alias hit (2 words at alias weight) beats the name overlaps (3 words
    # at name weight); the three tied name overlaps fall back to series_id.
    assert ids == [
        "bddk.consumer_loans.total",
        "bddk.monthly.t1.kamu.toplam",
        "bddk.monthly.t1.sektor.toplam",
        "bddk.monthly.t2.sektor.toplam",
    ]
    assert [candidate.score for candidate in ranked] == sorted(
        (candidate.score for candidate in ranked), reverse=True
    )


def test_unusable_series_rank_after_usable_ones_at_the_same_score() -> None:
    ranked = rank_series("takipteki alacaklar", catalog=CATALOG)

    ids = [candidate.series_id for candidate in ranked]
    # a0 sorts first by id, but it is not usable, so it goes last in the tie.
    assert ids == [
        "bddk.monthly.a1.kamu.toplam",
        "bddk.monthly.a1.yerli_ozel.toplam",
        "bddk.monthly.a0.kamu.toplam",
    ]
    assert len({candidate.score for candidate in ranked}) == 1
    assert not ranked[-1].status.usable


def test_bank_group_phrase_ranks_only_inside_the_named_group(vocab: BankGroupVocabulary) -> None:
    ranked = rank_series("kamu bankaları takipteki alacaklar", catalog=CATALOG, bank_groups=vocab)

    assert [c.series_id for c in ranked] == [
        "bddk.monthly.a1.kamu.toplam",
        "bddk.monthly.a0.kamu.toplam",
    ]


def test_ranking_is_empty_where_the_resolver_finds_nothing() -> None:
    assert rank_series("enflasyon", catalog=CATALOG) == ()
    assert resolve_series("enflasyon", catalog=CATALOG).verdict == "none"


@pytest.mark.parametrize(
    "phrase",
    [
        "tüketici kredileri toplam",
        "tüketici kredisi",
        "tufe",
        "kamu bankaları takipteki alacaklar",
        "takipteki alacaklar karşılığı",
    ],
)
def test_ranking_head_matches_the_resolver_candidates(phrase: str, vocab: BankGroupVocabulary) -> None:
    """The resolver's tied-top candidates are exactly the ranking's top-score block."""

    ranked = rank_series(phrase, catalog=CATALOG, bank_groups=vocab)
    resolution = resolve_series(phrase, catalog=CATALOG, bank_groups=vocab)

    top = ranked[0].score
    head = {c.series_id for c in ranked if c.score == top}
    assert head == {c.series_id for c in resolution.candidates}
    assert {c.why_matched for c in ranked if c.score == top} == {
        c.why_matched for c in resolution.candidates
    }


def test_ranking_is_deterministic_regardless_of_catalog_order() -> None:
    forward = rank_series("tüketici kredileri toplam", catalog=CATALOG)
    backward = rank_series("tüketici kredileri toplam", catalog=tuple(reversed(CATALOG)))

    assert forward == backward
