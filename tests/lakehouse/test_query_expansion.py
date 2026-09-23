"""T04.4: reviewed synonyms, model alternatives and the rule that merges them.

Resolutions here are synthetic, so each merge rule is tested on its own; the
T04.0 gate measures the same function over the pinned slice.
"""

from __future__ import annotations

import hashlib

import pytest

from peanottsmor.catalog.matching import fold, load_series_matching
from peanottsmor.catalog.query_expansion import (
    MERGE_REASON_TR,
    UNCOVERED_REASON_TR,
    QueryForm,
    SeriesSynonyms,
    SeriesSynonymsDocument,
    expand_forms,
    load_series_synonyms,
    merge_resolutions,
    resolve_forms,
)
from peanottsmor.contracts import SeriesCandidate, SeriesResolution
from tests.support.catalog import ROOT

MATCHING = load_series_matching(ROOT)


def _synonyms(**overrides: object) -> SeriesSynonyms:
    document = {
        "schema_version": "1.0",
        "max_model_alternatives": 2,
        "max_forms": 6,
        "entries": [
            {
                "entry_id": "enflasyon",
                "phrases": ["enflasyon"],
                "catalog_term": "tüfe",
                "olcu_ipucu": "yillik_degisim",
            },
            {
                "entry_id": "batik",
                "phrases": ["batık krediler"],
                "catalog_term": "takipteki alacaklar",
            },
            {"entry_id": "aylik_stok", "phrases": ["aylık stoku"], "catalog_term": "ay sonu"},
        ],
    }
    document.update(overrides)
    return SeriesSynonyms(SeriesSynonymsDocument.model_validate(document))


SYNONYMS = _synonyms()


def _candidate(series_id: str, name_tr: str = "", why: str = "") -> SeriesCandidate:
    return SeriesCandidate(
        series_id=series_id,
        name_tr=name_tr or series_id,
        source="bddk",
        frequency="monthly",
        measure_type="stock",
        unit="TRY_million",
        score=1.0,
        trust="verified",
        why_matched=why,
    )


def _resolution(verdict: str, *candidates: SeriesCandidate, reason: str = "") -> SeriesResolution:
    return SeriesResolution(
        verdict=verdict, phrase_sha256="0" * 64, candidates=candidates, reason_tr=reason
    )


def _merge(forms: list[QueryForm], resolutions: list[SeriesResolution]):
    return merge_resolutions(forms, resolutions, matching=MATCHING, synonyms=SYNONYMS)


# -- dictionary --------------------------------------------------------------


def test_reviewed_dictionary_loads_and_every_entry_has_a_phrase() -> None:
    synonyms = load_series_synonyms(ROOT)
    ids = [entry.entry_id for entry in synonyms.document.entries]

    assert "enflasyon" in ids
    assert synonyms.entry("enflasyon").olcu_ipucu == "yillik_degisim"
    assert synonyms.max_forms >= 2


def test_duplicate_entry_ids_are_rejected() -> None:
    entry = {"entry_id": "x", "phrases": ["a"], "catalog_term": "b"}
    with pytest.raises(ValueError, match="entry_id"):
        _synonyms(entries=[entry, entry])


def test_unknown_measure_hint_is_rejected() -> None:
    entry = {"entry_id": "x", "phrases": ["a"], "catalog_term": "b", "olcu_ipucu": "reel"}
    with pytest.raises(ValueError):
        _synonyms(entries=[entry])


def test_missing_dictionary_is_an_error(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        load_series_synonyms(tmp_path)


# -- expansion ---------------------------------------------------------------


def test_synonym_matches_inflected_words_and_keeps_the_rest() -> None:
    text, applied, carried = SYNONYMS.expand("kamu bankalarının batık kredileri", MATCHING)

    assert text == "kamu bankalarının takipteki alacaklar"
    assert applied == (("batik", "batik kredileri->takipteki alacaklar"),)
    assert carried == ("kamu", "bankalarının")


def test_synonym_words_may_be_separated_but_must_keep_their_order() -> None:
    text, _, carried = SYNONYMS.expand("aylık tüketici kredisi stoku", MATCHING)

    assert text == "ay sonu tüketici kredisi"
    assert carried == ("tüketici", "kredisi")
    assert SYNONYMS.expand("stoku aylık", MATCHING) is None


def test_phrase_without_a_synonym_is_not_expanded() -> None:
    assert SYNONYMS.expand("konut kredileri", MATCHING) is None


def test_forms_are_ordered_deduplicated_and_capped() -> None:
    forms = expand_forms(
        "enflasyon",
        ["Enflasyon", "enflasyon oranı", "tüketici fiyatları", "fazla"],
        synonyms=SYNONYMS,
        matching=MATCHING,
    )

    assert [(form.text, form.origin, form.parent) for form in forms] == [
        ("enflasyon", "user", None),
        ("tüfe", "synonym", 0),
        ("enflasyon oranı", "alternative", None),
        ("tüfe oranı", "alternative_synonym", 2),
    ]

    capped = expand_forms(
        "enflasyon", ["a b", "c d"], synonyms=_synonyms(max_forms=3), matching=MATCHING
    )
    assert [form.text for form in capped] == ["enflasyon", "tüfe", "a b"]


def test_empty_phrase_is_rejected() -> None:
    with pytest.raises(ValueError):
        expand_forms("  ", synonyms=SYNONYMS, matching=MATCHING)


# -- merge -------------------------------------------------------------------


def _user_and_synonym(user: str = "enflasyon") -> list[QueryForm]:
    return list(expand_forms(user, synonyms=SYNONYMS, matching=MATCHING))


def test_synonym_exact_wins_when_the_user_phrase_finds_nothing() -> None:
    forms = _user_and_synonym()
    merged = _merge(
        forms,
        [_resolution("none"), _resolution("exact", _candidate("evds.cpi", "TÜFE", "esanlamli: tufe"))],
    )

    assert merged.resolution.verdict == "exact"
    assert merged.resolution.series_id == "evds.cpi"
    assert merged.exact_origin == "synonym"
    assert merged.measure_hints == (("enflasyon", "yillik_degisim"),)
    assert "esanlam sozlugu: enflasyon->tufe" in merged.resolution.candidates[0].why_matched
    assert merged.resolution.phrase_sha256 == hashlib.sha256(fold("enflasyon").encode()).hexdigest()


def test_exact_needs_every_form_that_found_something_to_agree() -> None:
    forms = _user_and_synonym("aylık tüketici kredisi stoku")
    total = _candidate("bddk.consumer_loans.total")
    month_end = _candidate(
        "bddk.consumer_loans.month_end", "Tüketici kredileri toplam (ay sonu, kredi kartları hariç)"
    )
    merged = _merge(forms, [_resolution("exact", total), _resolution("exact", month_end)])

    assert merged.resolution.verdict == "ambiguous"
    assert merged.resolution.reason_tr == MERGE_REASON_TR
    assert [c.series_id for c in merged.resolution.candidates] == [
        "bddk.consumer_loans.total",
        "bddk.consumer_loans.month_end",
    ]
    assert merged.found_by == {
        "bddk.consumer_loans.total": (0,),
        "bddk.consumer_loans.month_end": (1,),
    }
    assert merged.exact_origin is None


def test_exact_stands_when_the_other_form_lists_it_among_ambiguous_candidates() -> None:
    forms = _user_and_synonym("aylık tüketici kredisi stoku")
    month_end = _candidate(
        "bddk.consumer_loans.month_end", "Tüketici kredileri toplam (ay sonu, kredi kartları hariç)"
    )
    merged = _merge(
        forms,
        [
            _resolution("ambiguous", _candidate("bddk.consumer_loans.total"), month_end),
            _resolution("exact", month_end),
        ],
    )

    assert merged.resolution.verdict == "exact"
    assert merged.resolution.series_id == "bddk.consumer_loans.month_end"
    assert merged.exact_origin == "synonym"


def test_user_exact_is_reported_as_the_users_own() -> None:
    forms = _user_and_synonym()
    cpi = _candidate("evds.cpi")
    merged = _merge(forms, [_resolution("exact", cpi), _resolution("exact", cpi)])

    assert merged.exact_origin == "user"
    assert "esanlam" not in merged.resolution.candidates[0].why_matched


def test_exact_found_only_by_a_model_alternative_is_marked_as_such() -> None:
    forms = list(
        expand_forms("tüketim harcaması", ["tüketici kredileri"], synonyms=SYNONYMS, matching=MATCHING)
    )
    merged = _merge(
        forms, [_resolution("none"), _resolution("exact", _candidate("bddk.consumer_loans.total"))]
    )

    assert merged.resolution.verdict == "exact"
    assert merged.exact_origin == "alternative"


def test_alternative_that_drops_a_named_qualifier_is_set_aside() -> None:
    forms = list(
        expand_forms(
            "takipteki alacak oranı", ["takipteki alacaklar"], synonyms=SYNONYMS, matching=MATCHING
        )
    )
    stock = _candidate("bddk.nonperforming_loans.month_end")
    ratio = _candidate("bddk.monthly.aaaa.sektor.rasyo")
    merged = _merge(forms, [_resolution("ambiguous", ratio), _resolution("exact", stock)])

    assert merged.resolution.verdict == "ambiguous"
    assert [c.series_id for c in merged.resolution.candidates] == ["bddk.monthly.aaaa.sektor.rasyo"]
    assert merged.dropped == ((1, "kullanicinin adlandirdigi nitelik dusmus: ratio"),)
    assert "bddk.nonperforming_loans.month_end" not in merged.found_by


def test_synonym_exact_must_cover_every_carried_word() -> None:
    synonyms = _synonyms(
        entries=[
            {
                "entry_id": "ozkaynak",
                "phrases": ["bankaların özkaynakları"],
                "catalog_term": "bilanço toplam özkaynaklar",
            }
        ]
    )
    forms = list(expand_forms("bankaların özkaynak kârlılığı", synonyms=synonyms, matching=MATCHING))
    equity = _candidate("bddk.monthly.bbbb.sektor.toplam", "Bilanço - Toplam Özkaynaklar - Sektör - Toplam")
    merged = merge_resolutions(
        forms, [_resolution("none"), _resolution("exact", equity)], matching=MATCHING, synonyms=synonyms
    )

    assert merged.resolution.verdict == "ambiguous"
    assert merged.resolution.reason_tr == f"{UNCOVERED_REASON_TR}: kârlılığı"
    assert merged.exact_origin is None

    covered = list(expand_forms("kamu bankalarının özkaynakları", synonyms=synonyms, matching=MATCHING))
    kamu = _candidate("bddk.monthly.bbbb.kamu.toplam", "Bilanço - Toplam Özkaynaklar - Kamu - Toplam")
    merged = merge_resolutions(
        covered, [_resolution("none"), _resolution("exact", kamu)], matching=MATCHING, synonyms=synonyms
    )
    assert merged.resolution.verdict == "exact"
    assert merged.resolution.series_id == "bddk.monthly.bbbb.kamu.toplam"


def test_all_none_keeps_the_refusal_that_carries_components() -> None:
    forms = list(expand_forms("enflasyon oranı", synonyms=SYNONYMS, matching=MATCHING))
    derived = _resolution("none", _candidate("evds.cpi"), reason="turetme gerekiyor")
    merged = _merge(forms, [_resolution("none", reason="eslesme yok"), derived])

    assert merged.resolution.verdict == "none"
    assert merged.resolution.reason_tr == "turetme gerekiyor"
    assert [c.series_id for c in merged.resolution.candidates] == ["evds.cpi"]


def test_all_blocked_stays_blocked() -> None:
    forms = _user_and_synonym()
    blocked = _resolution("blocked", _candidate("evds.cpi"), reason="incelemede reddedildi")
    merged = _merge(forms, [blocked, _resolution("none")])

    assert merged.resolution.verdict == "blocked"
    assert merged.resolution.reason_tr == "incelemede reddedildi"


def test_ambiguous_merge_interleaves_forms_best_first() -> None:
    forms = _user_and_synonym("aylık tüketici kredisi stoku")
    user = _resolution("ambiguous", *(_candidate(f"u{i}") for i in range(3)))
    synonym = _resolution("ambiguous", _candidate("s0"), _candidate("u1"))
    merged = _merge(forms, [user, synonym])

    assert [c.series_id for c in merged.resolution.candidates] == ["u0", "s0", "u1", "u2"]
    assert merged.found_by["u1"] == (0, 1)


def test_merge_requires_the_user_phrase_first() -> None:
    with pytest.raises(ValueError):
        _merge([QueryForm("x", "alternative")], [_resolution("none")])


def test_resolve_forms_calls_the_resolver_once_per_form() -> None:
    calls: list[str] = []

    def resolve(text: str) -> SeriesResolution:
        calls.append(text)
        if text == "tüfe":
            return _resolution("exact", _candidate("evds.cpi"))
        return _resolution("none")

    merged = resolve_forms("enflasyon", resolve=resolve, synonyms=SYNONYMS, matching=MATCHING)

    assert calls == ["enflasyon", "tüfe"]
    assert merged.resolution.series_id == "evds.cpi"
