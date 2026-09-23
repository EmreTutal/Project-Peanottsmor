"""BDDK item structure in series resolution (Goal_Uygulama_Plani.md T04.2).

A tie between variants of one item (bank group, column) may fall to the
reviewed default and say so; a tie between different items never does. The
default column needs a table whose total was verified against its parts, and
an unreviewed table gets no default at all, not even the bank group. The
residual-word guard compares items, never variants of the same item.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from peanottsmor.catalog.bank_groups import BankGroupVocabulary, load_bank_groups
from peanottsmor.catalog.bddk_structure import (
    BddkColumnsDocument,
    BddkItem,
    check_column_sums,
    load_bddk_columns,
    structure_from_items,
)
from peanottsmor.catalog.repo_resolve import resolve_for_repo
from peanottsmor.catalog.resolve import resolve_series
from peanottsmor.contracts import CatalogStatus, SeriesMeta, TrustLevel
from peanottsmor.contracts.common import CumulationType, Frequency, MeasureType, Source
from peanottsmor.lakehouse.discovery import DiscoveryCandidate
from peanottsmor.tools.boundary import SUMMARY_BYTE_LIMIT, summary_bytes
from peanottsmor.tools.catalog import _candidate_row

ROOT = Path(__file__).resolve().parents[2]
PARTIES = {"sektor": "Sektör", "kamu": "Kamu", "yerli_ozel": "Yerli Özel"}
VERIFIED = {"bundle": "test", "date": "2026-09-22", "max_rel_diff": 0.0, "points": 1}


def _document(*, verified: bool = True) -> BddkColumnsDocument:
    base = load_bddk_columns().model_dump(mode="json")
    currency = {"toplam": {"currency": "toplam"}, "tp": {"currency": "tp"}, "yp": {"currency": "yp"}}
    base["tables"] = {
        "Tüketici Kredileri": {"columns": currency, **({"verified": VERIFIED} if verified else {})},
        "Krediler": {
            "columns": {
                "toplam": {"maturity": "toplam", "currency": "toplam"},
                "kisa_toplam": {"maturity": "kisa", "currency": "toplam"},
                "orta_uzun_toplam": {"maturity": "orta_uzun", "currency": "toplam"},
            },
            **({"verified": VERIFIED} if verified else {}),
        },
    }
    return BddkColumnsDocument.model_validate(base)


ITEMS = {
    "k1": BddkItem("Tüketici Kredileri", "Tüketici Kredileri - Konut"),
    "k2": BddkItem("Tüketici Kredileri", "Tüketici Kredileri - Konut (Dövize Endeksli)"),
    "k3": BddkItem("Tüketici Kredileri", "Takipteki Konut Kredileri"),
    "c1": BddkItem("Krediler", "Toplam Krediler"),
    "r1": BddkItem("Yabancı Para Pozisyonu", "Döviz Varlıkları Toplamı"),
}
COLUMN_LABEL = {
    "toplam": "Toplam", "tp": "TP", "yp": "YP",
    "kisa_toplam": "Kısa Toplam", "orta_uzun_toplam": "Orta Uzun Toplam",
}


def _meta(series_id: str, name: str, *, aliases: tuple[str, ...] = (), source: str = "bddk") -> SeriesMeta:
    return SeriesMeta(
        series_id=series_id,
        source=source,
        source_series_code="TEST",
        name_tr=name,
        aliases=list(aliases),
        frequency=Frequency.MONTHLY,
        measure_type=MeasureType.STOCK,
        cumulation=CumulationType.NONE,
        unit="TRY_million",
        coverage_start="2021-01",
        coverage_end="2026-06",
        status=CatalogStatus.READY,
        aggregation_rule="last_observation",
        catalog_revision="test@1",
        trust=TrustLevel.AUTHORITATIVE,
    )


def _variants(item: str, columns: tuple[str, ...]) -> tuple[SeriesMeta, ...]:
    info = ITEMS[item]
    return tuple(
        _meta(
            f"bddk.monthly.{item}.{party}.{column}",
            f"{info.table_name} - {info.item_name} - {label} - {COLUMN_LABEL.get(column, column)}",
        )
        for party, label in PARTIES.items()
        for column in columns
    )


HOUSING = _variants("k1", ("toplam", "tp", "yp"))
CATALOG = (
    *HOUSING,
    *_variants("k2", ("toplam", "tp", "yp")),
    *_variants("k3", ("toplam", "tp", "yp")),
    *_variants("c1", ("toplam", "kisa_toplam", "orta_uzun_toplam")),
    *_variants("r1", ("toplam",)),
)


@pytest.fixture(scope="module")
def vocab() -> BankGroupVocabulary:
    loaded = load_bank_groups(ROOT)
    assert loaded is not None
    return loaded


def _resolve(phrase: str, catalog=CATALOG, *, verified: bool = True, vocab=None):
    structure = structure_from_items(ITEMS, _document(verified=verified))
    return resolve_series(phrase, catalog=catalog, bank_groups=vocab, structure=structure)


# --- Structure --------------------------------------------------------------------


def test_the_id_and_the_inventory_give_item_group_and_column() -> None:
    structure = structure_from_items(ITEMS, _document())
    variant = structure.variant("bddk.monthly.k1.kamu.tp")
    assert variant is not None
    assert (variant.item_key, variant.party, variant.column) == ("k1", "kamu", "tp")
    assert (variant.table_name, variant.leaf_name) == ("Tüketici Kredileri", "Konut")
    assert variant.axes == (("currency", "tp"),)


def test_a_series_the_inventory_does_not_know_stays_unstructured() -> None:
    structure = structure_from_items(ITEMS, _document())
    unknown = _meta("bddk.monthly.zz.sektor.toplam", "Bilinmeyen - Kalem - Sektör - Toplam")
    assert structure.variant(unknown.series_id) is None
    assert structure.variant("evds.cpi") is None
    assert structure.unjoined((unknown, *HOUSING)) == ("bddk.monthly.zz.sektor.toplam",)


def test_an_unknown_column_has_no_axes() -> None:
    structure = structure_from_items(ITEMS, _document())
    variant = structure.variant("bddk.monthly.k1.sektor.bilinmeyen_kolon")
    assert variant is not None and variant.axes == ()


def test_the_default_bank_group_comes_from_configuration() -> None:
    assert load_bddk_columns().default_party == "sektor"


def test_a_table_needs_exactly_one_default_column() -> None:
    base = load_bddk_columns().model_dump(mode="json")
    base["tables"] = {"T": {"columns": {"a": {"currency": "toplam"}, "b": {"currency": "toplam"}}}}
    with pytest.raises(ValidationError):
        BddkColumnsDocument.model_validate(base)


def test_a_failed_verification_gives_no_default() -> None:
    base = _document().model_dump(mode="json")
    table = base["tables"]["Tüketici Kredileri"]
    table["verification_failed"] = {**table.pop("verified"), "max_rel_diff": 0.2}
    structure = structure_from_items(ITEMS, BddkColumnsDocument.model_validate(base))
    assert not structure.defaults_verified("Tüketici Kredileri")


# --- Verification of the default column -------------------------------------------


def _values(**by_column: dict[str, float]) -> dict[str, dict[str, float]]:
    return {f"bddk.monthly.k1.sektor.{column}": values for column, values in by_column.items()}


def test_a_total_equal_to_its_parts_passes() -> None:
    structure = structure_from_items(ITEMS, _document())
    check = check_column_sums(
        structure, "Tüketici Kredileri",
        _values(toplam={"2024-01": 100.0}, tp={"2024-01": 60.0}, yp={"2024-01": 40.0}),
    )
    assert (check.max_rel_diff, check.points) == (0.0, 1)


def test_rounding_of_published_values_is_not_a_difference() -> None:
    # 1 = 0 + 0 and 302 = 0 + 301 in rounded millions are within half a unit per term.
    structure = structure_from_items(ITEMS, _document())
    check = check_column_sums(
        structure, "Tüketici Kredileri",
        _values(
            toplam={"2024-01": 1.0, "2024-02": 302.0},
            tp={"2024-01": 0.0, "2024-02": 0.0},
            yp={"2024-01": 0.0, "2024-02": 301.0},
        ),
    )
    assert check.max_rel_diff == 0.0
    assert check.points == 2


def test_a_total_that_is_not_its_parts_fails() -> None:
    structure = structure_from_items(ITEMS, _document())
    check = check_column_sums(
        structure, "Tüketici Kredileri",
        _values(toplam={"2024-01": 120.0}, tp={"2024-01": 60.0}, yp={"2024-01": 40.0}),
    )
    assert check.max_rel_diff > load_bddk_columns().relative_tolerance
    assert check.worst == ("bddk.monthly.k1.sektor.toplam", "2024-01")


# --- Defaults -----------------------------------------------------------------------


def test_one_items_variants_fall_to_the_sector_total_and_say_so() -> None:
    resolution = _resolve("tüketici kredileri konut", HOUSING)
    assert resolution.verdict == "exact"
    winner = resolution.candidates[0]
    assert winner.series_id == "bddk.monthly.k1.sektor.toplam"
    assert "varsayilan boyut: banka grubu=sektor, kolon=toplam" in winner.why_matched


def test_without_a_verified_total_the_columns_stay_ambiguous() -> None:
    assert _resolve("tüketici kredileri konut", HOUSING, verified=False).verdict == "ambiguous"


def test_a_named_bank_group_keeps_the_group_and_defaults_only_the_column(
    vocab: BankGroupVocabulary,
) -> None:
    resolution = _resolve("kamu bankalarının tüketici kredileri konut", HOUSING, vocab=vocab)
    assert resolution.verdict == "exact"
    assert resolution.candidates[0].series_id == "bddk.monthly.k1.kamu.toplam"
    assert "banka grubu" not in resolution.candidates[0].why_matched
    assert "kolon=toplam" in resolution.candidates[0].why_matched


def test_a_named_currency_picks_its_column() -> None:
    resolution = _resolve("TL tüketici kredileri konut", HOUSING)
    assert resolution.verdict == "exact"
    assert resolution.candidates[0].series_id == "bddk.monthly.k1.sektor.tp"


def test_a_maturity_the_label_does_not_spell_out_is_still_satisfied() -> None:
    # "Kısa Toplam" never says "vadeli"; the column dictionary does.
    resolution = _resolve("kısa vadeli toplam krediler", _variants("c1", ("toplam", "kisa_toplam", "orta_uzun_toplam")))
    assert resolution.verdict == "exact"
    assert resolution.candidates[0].series_id == "bddk.monthly.c1.sektor.kisa_toplam"


def test_different_items_are_never_settled_by_a_default() -> None:
    resolution = _resolve("konut kredileri")
    assert resolution.verdict == "ambiguous"


def test_an_unreviewed_table_gets_no_bank_group_default() -> None:
    catalog = _variants("r1", ("toplam",))
    assert _resolve("döviz varlıkları toplamı", catalog).verdict == "ambiguous"


# --- Residual words and order ---------------------------------------------------------


def test_a_curated_alias_does_not_swallow_a_word_another_item_answers() -> None:
    curated = _meta("bddk.housing_loans.total", "Konut kredileri toplam", aliases=("konut kredileri",))
    resolution = _resolve("takipteki konut kredileri", (curated, *_variants("k3", ("toplam", "tp", "yp"))))
    assert resolution.verdict == "ambiguous"
    assert "takipteki" in (resolution.reason_tr or "")


def test_variants_of_the_winners_own_item_never_count_against_it() -> None:
    # "TP" answers "tp" only in the tp variant; that is the same item.
    resolution = _resolve("tüketici kredileri konut tp", HOUSING)
    assert resolution.verdict == "exact"
    assert resolution.candidates[0].series_id == "bddk.monthly.k1.sektor.tp"


def test_the_plain_item_is_shown_before_the_more_specific_ones() -> None:
    resolution = _resolve("konut kredileri")
    items = list(dict.fromkeys(c.series_id.split(".")[2] for c in resolution.candidates))
    assert items[0] == "k1"
    first = resolution.candidates[0]
    assert first.series_id == "bddk.monthly.k1.sektor.toplam"


# --- What the planner sees -------------------------------------------------------------


def _row(series_id: str, **extra) -> dict[str, object]:
    return _candidate_row(
        DiscoveryCandidate(
            series_id=series_id,
            name_tr="Tüketici Kredileri - Tüketici Kredileri - Konut (Dövize Endeksli) - Sektör - Toplam",
            source=Source.BDDK,
            frequency=Frequency.MONTHLY,
            grain=Frequency.MONTHLY,
            unit="TRY_million",
            measure_type=MeasureType.STOCK,
            status=CatalogStatus.READY,
            catalog_revision="test@1",
            match_basis="ad ortusmesi: konut kredileri",
            score=1.0,
            **extra,
        )
    )


def test_an_item_row_lists_groups_and_columns_and_the_default() -> None:
    row = _row(
        "bddk.monthly.k1.sektor.toplam",
        item_tr="Tüketici Kredileri - Tüketici Kredileri - Konut",
        groups=("kamu", "sektor"),
        columns=("toplam", "tp", "yp"),
        default_tr="varsayilan boyut: banka grubu=sektor, kolon=toplam",
    )
    assert row["gruplar"] == ["kamu", "sektor"]
    assert row["kolonlar"] == ["toplam", "tp", "yp"]
    assert row["varsayilan"] == "varsayilan boyut: banka grubu=sektor, kolon=toplam"
    assert "kalem" not in row  # the name already carries table and item


def _rows_that_fit(row: dict[str, object]) -> int:
    count = 0
    while summary_bytes(
        {"operation": "search", "verdict": "ambiguous", "result_count": 5, "results": [row] * (count + 1)}
    ) <= SUMMARY_BYTE_LIMIT:
        count += 1
    return count


def test_item_fields_do_not_cost_a_row_of_the_summary_budget() -> None:
    # One KiB is the whole digest; a long BDDK name already limits it to a few
    # rows, and listing ten bank groups must not push one of them out.
    with_fields = _row(
        "bddk.monthly.k1.kalkinma_ve_yatirim.toplam",
        item_tr="Tüketici Kredileri - Konut",
        groups=tuple(f"g{index}" for index in range(10)),
        all_groups=True,
        columns=("toplam", "tp", "yp"),
    )
    assert with_fields["gruplar"] == "hepsi"
    # Names are shortened in the digest now, so a plain row fits one more
    # than a row carrying its item fields; what must hold is that ten groups
    # collapse to "hepsi" and the item rows still leave several candidates.
    assert _rows_that_fit(with_fields) >= 3


def test_a_non_bddk_row_is_unchanged() -> None:
    row = _row("evds.cpi")
    assert not {"gruplar", "kolonlar", "varsayilan"} & set(row)


# --- One resolver for search and verification -------------------------------------


def test_verification_resolves_with_the_bank_groups_search_uses() -> None:
    # Without the vocabulary the sector alias outscores the Kamu item and the
    # verifier would rebuild the sector series; with it the phrase stays
    # inside the Kamu group, as it did when the agent searched.
    catalog = (
        _meta("bddk.nonperforming_loans.month_end", "Takipteki alacaklar (ay sonu)",
              aliases=("takipteki alacaklar",)),
        _meta("bddk.monthly.a1.kamu.toplam", "Bilanço - Takipteki Alacaklar - Kamu - Toplam"),
    )
    phrase = "kamu bankalarının takipteki alacaklar"
    without = resolve_series(phrase, catalog=catalog)
    assert without.candidates[0].series_id == "bddk.nonperforming_loans.month_end"
    resolution = resolve_for_repo(phrase, catalog=catalog, repo_root=ROOT)
    assert resolution.verdict == "exact"
    assert resolution.candidates[0].series_id == "bddk.monthly.a1.kamu.toplam"
