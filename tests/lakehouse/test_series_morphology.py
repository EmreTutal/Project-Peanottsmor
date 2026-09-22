"""Turkish inflection in series resolution (Goal_Uygulama_Plani.md T04.1).

Stemming closes the gap between "konut kredisi" and "konut kredilerinin". The
tests below also pin what it must not do: turn a word Snowball conflates
("kurum", "kâr") into a match, let one phrase word count twice, or let a
stronger subset match bind a phrase whose calculation ("oranı", "reel") or
dimension ("TL") the winner does not carry. Both of those used to be held at
`ambiguous` or `none` by literal matching; stemming must not release them.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from peanottsmor.catalog.bank_groups import BankGroupVocabulary, load_bank_groups
from peanottsmor.catalog.matching import load_series_matching
from peanottsmor.catalog.resolve import rank_series, resolve_series
from peanottsmor.contracts import CatalogStatus, SeriesMeta, TrustLevel
from peanottsmor.contracts.common import CumulationType, Frequency, MeasureType, PriceBasis
from tests.support.catalog import load_phrase_slice

ROOT = Path(__file__).resolve().parents[2]


def _meta(
    series_id: str,
    name: str,
    *,
    aliases: tuple[str, ...] = (),
    measure_type: MeasureType = MeasureType.STOCK,
    unit: str = "TRY_million",
    price_basis: PriceBasis = PriceBasis.NOT_APPLICABLE,
) -> SeriesMeta:
    return SeriesMeta(
        series_id=series_id,
        source="bddk",
        source_series_code="TEST",
        name_tr=name,
        aliases=list(aliases),
        frequency=Frequency.MONTHLY,
        measure_type=measure_type,
        cumulation=CumulationType.NONE,
        unit=unit,
        price_basis=price_basis,
        coverage_start="2021-01",
        coverage_end="2026-06",
        status=CatalogStatus.READY,
        aggregation_rule="last_observation",
        catalog_revision="test@1",
        trust=TrustLevel.AUTHORITATIVE,
    )


HOUSING = _meta("housing", "Konut kredileri (TL+YP)", aliases=("konut kredisi",))
PERSONAL = _meta("personal", "İhtiyaç kredileri", aliases=("ihtiyac kredisi",))
NPL = _meta("npl", "Takipteki alacaklar (ay sonu)", aliases=("takipteki alacaklar",))
USD = _meta("usd", "ABD doları kuru", aliases=("dolar kuru",), unit="TRY_per_USD")
CATALOG = (HOUSING, PERSONAL, NPL, USD)


def _exact(phrase: str, catalog: tuple[SeriesMeta, ...] = CATALOG) -> str | None:
    resolution = resolve_series(phrase, catalog=catalog)
    return resolution.candidates[0].series_id if resolution.verdict == "exact" else None


@pytest.fixture(scope="module")
def vocab() -> BankGroupVocabulary:
    loaded = load_bank_groups(ROOT)
    assert loaded is not None
    return loaded


# --- Inflection ---------------------------------------------------------------


@pytest.mark.parametrize(
    "phrase",
    ["konut kredisi", "konut kredisinin", "konut kredileri", "konut kredilerinin", "konut kredisinde"],
)
def test_inflected_forms_resolve_to_the_bare_alias(phrase: str) -> None:
    assert _exact(phrase) == "housing"


def test_plural_and_bare_nouns_meet() -> None:
    assert _exact("takipteki alacak") == "npl"
    assert _exact("takipteki alacakları") == "npl"


def test_dotted_and_dotless_capitals_fold_the_turkish_way() -> None:
    assert _exact("KONUT KREDİSİ") == "housing"
    assert _exact("İHTİYAÇ KREDİLERİNİN") == "personal"


def test_punctuation_and_numbers_do_not_block_a_match() -> None:
    assert _exact("konut kredisi, 2024 (yıllık)") == "housing"


def test_number_and_code_tokens_are_not_stemmed() -> None:
    matching = load_series_matching(ROOT)
    tokens = matching.phrase_tokens("2024 tp12")
    assert [token.literal for token in tokens] == ["2024", "tp12"]
    assert all(not token.stems for token in tokens)


def test_a_literal_match_keeps_its_reason_and_a_stem_match_names_the_pair() -> None:
    literal = resolve_series("konut kredisi", catalog=CATALOG)
    stemmed = resolve_series("konut kredilerinin", catalog=CATALOG)
    assert literal.candidates[0].why_matched == "esanlamli: konut kredisi"
    assert stemmed.candidates[0].why_matched == (
        "kok esanlamli: konut kredisi (kredilerinin->kredisi)"
    )
    # The digest is of the folded phrase, as before stemming existed.
    assert literal.phrase_sha256 != stemmed.phrase_sha256


def test_an_ascii_alias_is_stemmed_through_the_turkish_name() -> None:
    # Snowball cannot strip "lari" from ASCII "kartlari"; the name's
    # "kartları" gives the stem "kart", which meets "kartı".
    turkish = _meta("cards", "Bireysel kredi kartları", aliases=("bireysel kredi kartlari",))
    ascii_only = _meta("cards", "Bireysel kredi kartlari", aliases=("bireysel kredi kartlari",))
    via_name = resolve_series("bireysel kredi kartı", catalog=(turkish,))
    ascii_path = resolve_series("bireysel kredi kartı", catalog=(ascii_only,))
    assert via_name.candidates[0].why_matched.startswith("kok esanlamli: bireysel kredi kartlari")
    # Without the Turkish spelling only the two-word name overlap is left.
    assert ascii_path.candidates[0].why_matched == "ad ortusmesi: bireysel kredi"


def test_every_alias_word_must_still_appear() -> None:
    mortgaged = _meta("mortgaged", "İpotekli konut satışları", aliases=("ipotekli konut satisi",))
    sales = _meta("sales", "Konut satışları", aliases=("konut satislari",))
    assert _exact("konut satışlarının", (mortgaged, sales)) == "sales"
    assert _exact("ipotekli konut satışları", (mortgaged, sales)) == "mortgaged"


# --- What stemming must not merge ------------------------------------------------


def test_literal_only_words_do_not_stem_match() -> None:
    # Snowball: kurum -> kur, kurunun -> kur. Only the second is the exchange rate.
    assert _exact("dolar kurunun") == "usd"
    assert resolve_series("dolar kurum", catalog=CATALOG).verdict == "none"
    matching = load_series_matching(ROOT)
    (card,) = matching.phrase_tokens("kartı")  # stems to "kar"
    (profit,) = matching.text_tokens("kar", "Net kâr")
    assert not matching.matches(card, profit)


def test_consumer_is_not_consumption() -> None:
    # tüketici -> tüketiç and tüketim -> tüket meet under the prefix rule;
    # "tüketim" forms are literal-only so a consumer-price phrase never binds
    # to an electricity consumption series.
    consumption = _meta("electricity", "Tüketim", aliases=("tuketim",))
    assert resolve_series("tüketici", catalog=(consumption,)).verdict == "none"
    assert _exact("tüketim", (consumption,)) == "electricity"


def test_one_phrase_word_counts_for_one_name_word() -> None:
    # "kredisi" meets both "kredi" and "krediler"; that is one shared word,
    # below the two-word floor for a name match.
    series = _meta("mixed", "Kredi ve krediler")
    assert resolve_series("kredisi", catalog=(series,)).verdict == "none"


def test_parenthetical_name_words_are_not_evidence_even_when_stemmed() -> None:
    series = _meta("consumer", "Tüketici kredileri (kredi kartları hariç)")
    assert resolve_series("kredi kartlarının", catalog=(series,)).verdict == "none"


def test_group_words_are_removed_before_the_rest_is_stemmed(vocab: BankGroupVocabulary) -> None:
    catalog = (
        _meta("bddk.monthly.a1.kamu.toplam", "Bilanço - Takipteki Alacaklar - Kamu - Toplam"),
        _meta("bddk.monthly.a1.yerli_ozel.toplam", "Bilanço - Takipteki Alacaklar - Yerli Özel - Toplam"),
    )
    resolution = resolve_series(
        "kamu bankalarının takipteki alacaklarının", catalog=catalog, bank_groups=vocab
    )
    assert resolution.verdict == "exact"
    assert resolution.candidates[0].series_id == "bddk.monthly.a1.kamu.toplam"


# --- Derived intent and dimensions ------------------------------------------------


RATIO = _meta(
    "npl_ratio",
    "Rasyolar - Takipteki Alacaklar (Brüt) / Toplam Nakdi Krediler (%) - Sektör - Rasyo",
    measure_type=MeasureType.RATIO,
    unit="percent",
)


def test_a_ratio_phrase_binds_to_a_ratio_never_to_the_stock() -> None:
    assert _exact("takipteki alacak oranı", (NPL, RATIO)) == "npl_ratio"


def test_a_ratio_phrase_without_a_ratio_series_is_none_with_the_reason() -> None:
    resolution = resolve_series("takipteki alacak oranı", catalog=(NPL,))
    assert resolution.verdict == "none"
    assert "turetme" in (resolution.reason_tr or "")
    assert [candidate.series_id for candidate in resolution.candidates] == ["npl"]
    # The ranking still shows the component.
    assert [c.series_id for c in rank_series("takipteki alacak oranı", catalog=(NPL,))] == ["npl"]


def test_real_needs_a_real_series() -> None:
    assert resolve_series("reel konut kredisi", catalog=CATALOG).verdict == "none"
    real = _meta("housing_real", "Konut kredileri reel", price_basis=PriceBasis.REAL)
    assert _exact("reel konut kredisi", (HOUSING, real)) == "housing_real"


def test_a_basis_qualifier_needs_its_own_preceding_word() -> None:
    provinces = _meta("by_province", "İl bazında toplam krediler", aliases=("il bazinda toplam kredi",))
    assert resolve_series("dolar bazında toplam krediler", catalog=(provinces,)).verdict == "none"
    dollars = _meta("in_usd", "Dolar bazında toplam krediler")
    assert _exact("dolar bazında toplam krediler", (provinces, dollars)) == "in_usd"


def test_a_currency_the_winner_does_not_carry_blocks_the_exact() -> None:
    try_part = _meta("housing_tp", "Konut kredileri - Sektör - TP")
    assert _exact("TL konut kredisi", (HOUSING, try_part)) == "housing_tp"
    only_total = resolve_series("TL konut kredisi", catalog=(HOUSING,))
    assert only_total.verdict == "none"
    assert "TL" in (only_total.reason_tr or "")


def test_a_parenthetical_currency_does_not_satisfy_the_dimension() -> None:
    # "(TL+YP)" says the series is not split by currency.
    assert resolve_series("TL konut kredisi", catalog=(HOUSING,)).verdict == "none"


# --- One scorer ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "phrase",
    ["konut kredilerinin", "toplam mevduatın", "dolar kurunun", "taşıt kredilerindeki"],
)
def test_the_ranking_leads_with_the_exact_winner(phrase: str, vocab: BankGroupVocabulary) -> None:
    catalog = load_phrase_slice().catalog
    resolution = resolve_series(phrase, catalog=catalog, bank_groups=vocab)
    ranked = rank_series(phrase, catalog=catalog, bank_groups=vocab)
    assert resolution.verdict == "exact"
    assert ranked[0].series_id == resolution.candidates[0].series_id
    assert ranked[0].score == resolution.candidates[0].score


def test_missing_configuration_is_an_error_not_literal_matching(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_series_matching(tmp_path)
