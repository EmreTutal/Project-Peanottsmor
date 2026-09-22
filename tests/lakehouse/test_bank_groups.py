"""A phrase that names a bank group resolves inside that group, never outside it."""

from __future__ import annotations

from pathlib import Path

import pytest

from peanottsmor.catalog import resolve_series
from peanottsmor.catalog.bank_groups import BankGroupVocabulary, load_bank_groups
from peanottsmor.contracts import CatalogStatus, SeriesMeta, TrustLevel
from peanottsmor.contracts.common import CumulationType, Frequency, MeasureType

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def vocab() -> BankGroupVocabulary:
    loaded = load_bank_groups(ROOT)
    assert loaded is not None
    return loaded


def _meta(series_id: str, name: str, *, source: str = "bddk", aliases: tuple[str, ...] = ()) -> SeriesMeta:
    return SeriesMeta(
        series_id=series_id,
        source=source,
        source_series_code="TEST",
        name_tr=name,
        aliases=list(aliases),
        frequency=Frequency.MONTHLY,
        measure_type=MeasureType.STOCK,
        cumulation=CumulationType.NONE,
        unit="million_try",
        coverage_start="2021-01",
        coverage_end="2026-06",
        status=CatalogStatus.READY,
        aggregation_rule="last_observation",
        catalog_revision="test@1",
        trust=TrustLevel.AUTHORITATIVE,
    )


CATALOG = (
    # A curated sector-wide series whose reviewed alias is the bare item name.
    _meta("bddk.nonperforming_loans.month_end", "Takipteki alacaklar (ay sonu)",
          aliases=("takipteki alacaklar",)),
    _meta("bddk.monthly.a1.kamu.toplam", "Bilanço - Takipteki Alacaklar - Kamu - Toplam"),
    _meta("bddk.monthly.a1.yerli_ozel.toplam", "Bilanço - Takipteki Alacaklar - Yerli Özel - Toplam"),
    _meta("bddk.monthly.a1.mevduat_kamu.toplam", "Bilanço - Takipteki Alacaklar - Mevduat-Kamu - Toplam"),
    _meta("bddk.monthly.b2.sektor.toplam", "Bilanço - Toplam Aktifler - Sektör - Toplam"),
    _meta("bddk.monthly.b2.yerli_ozel.toplam", "Bilanço - Toplam Aktifler - Yerli Özel - Toplam"),
    _meta("bddk.monthly.c3.kamu.toplam", "Bilanço - Mevduat - Kamu - Toplam"),
    _meta("evds.housing_loan_rate", "Konut kredisi faizi", source="evds",
          aliases=("konut kredisi faizi",)),
)


def _resolve(phrase: str, vocab: BankGroupVocabulary):
    return resolve_series(phrase, catalog=CATALOG, bank_groups=vocab)


# --- Detection over the whole phrase ---------------------------------------------


@pytest.mark.parametrize(
    ("phrase", "groups"),
    [
        ("kamu bankalarının takipteki alacakları", ("kamu",)),
        ("kamu ve özel bankaların takipteki alacakları", ("kamu", "yerli_ozel")),
        ("kamu, katılım ya da yabancı bankalar", ("kamu", "katilim", "yabanci")),
        ("özel sektör bankaları toplam aktifler", ("yerli_ozel",)),
        ("kamu mevduat bankalarının kredileri", ("mevduat_kamu",)),
        ("kalkınma ve yatırım bankaları", ("kalkinma_ve_yatirim",)),
        ("bankacılık sektörü konut kredisi faizi", ("sektor",)),
        ("toplam mevduat", ()),
        ("özel sektör kredileri", ()),
        ("takipteki alacaklar", ()),
    ],
)
def test_every_group_the_phrase_names_is_found_and_nothing_else(
    phrase: str, groups: tuple[str, ...], vocab: BankGroupVocabulary
) -> None:
    assert vocab.detect(phrase).groups == groups


def test_the_group_words_are_not_left_as_content(vocab: BankGroupVocabulary) -> None:
    mention = vocab.detect("özel sektör bankaları toplam aktifler")

    assert mention.content_tokens == frozenset({"toplam", "aktifler"})


def test_series_groups_come_from_the_id_or_the_source(vocab: BankGroupVocabulary) -> None:
    groups = {item.series_id: vocab.group_of(item) for item in CATALOG}

    assert groups["bddk.monthly.a1.mevduat_kamu.toplam"] == "mevduat_kamu"
    assert groups["bddk.nonperforming_loans.month_end"] == "sektor"
    assert groups["evds.housing_loan_rate"] is None


# --- Resolution inside the named groups -------------------------------------------


def test_without_a_group_the_curated_series_still_wins(vocab: BankGroupVocabulary) -> None:
    resolution = _resolve("takipteki alacaklar", vocab)

    assert resolution.verdict == "exact"
    assert resolution.series_id == "bddk.nonperforming_loans.month_end"


def test_a_named_group_overrides_a_sector_alias(vocab: BankGroupVocabulary) -> None:
    resolution = _resolve("kamu bankaları takipteki alacaklar", vocab)

    assert resolution.verdict == "exact"
    assert resolution.series_id == "bddk.monthly.a1.kamu.toplam"


def test_the_sector_inside_ozel_sektor_is_not_the_sector_group(vocab: BankGroupVocabulary) -> None:
    resolution = _resolve("özel sektör bankaları toplam aktifler", vocab)

    assert resolution.series_id == "bddk.monthly.b2.yerli_ozel.toplam"


def test_two_named_groups_keep_one_candidate_each_and_pick_neither(
    vocab: BankGroupVocabulary,
) -> None:
    resolution = _resolve("kamu ve özel bankalar takipteki alacaklar", vocab)

    assert resolution.verdict == "ambiguous"
    assert [item.series_id for item in resolution.candidates] == [
        "bddk.monthly.a1.kamu.toplam",
        "bddk.monthly.a1.yerli_ozel.toplam",
    ]


def test_a_group_with_no_series_is_none_and_names_what_exists(vocab: BankGroupVocabulary) -> None:
    resolution = _resolve("katılım bankaları takipteki alacaklar", vocab)

    assert resolution.verdict == "none"
    assert "katilim" in resolution.reason_tr
    assert resolution.candidates  # the nearest series of other groups, for the answer
    assert resolution.series_id is None


def test_a_system_wide_series_answers_for_the_sector_group_only(vocab: BankGroupVocabulary) -> None:
    assert _resolve("bankacılık sektörü konut kredisi faizi", vocab).series_id == (
        "evds.housing_loan_rate"
    )
    assert _resolve("kamu bankaları konut kredisi faizi", vocab).verdict == "none"


def test_an_item_word_is_not_a_group(vocab: BankGroupVocabulary) -> None:
    # "mevduat" here is the deposits item, not the Mevduat bank group.
    resolution = _resolve("kamu bankaları toplam mevduat", vocab)

    assert resolution.series_id == "bddk.monthly.c3.kamu.toplam"
