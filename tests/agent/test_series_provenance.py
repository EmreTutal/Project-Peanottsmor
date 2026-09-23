"""T04.4: every series the run read is classified from the run's own searches."""

from __future__ import annotations

import pytest

from peanottsmor.agent.completion import CompletionGate
from peanottsmor.agent.contracts import (
    AgentBudget,
    AgentObservation,
    AnalysisPlan,
    DeliverableSpec,
    PlannedStep,
    SeriesSelection,
    VerifiedClaimRef,
)
from peanottsmor.agent.series_provenance import (
    SearchRecord,
    ShownCandidate,
    classify_series,
    item_key,
    search_record,
    selection_note_tr,
    selection_sentence_tr,
    series_selections,
)
from peanottsmor.contracts import ExecutionStatus

TOTAL = "bddk.monthly.63e49226af6267f8.sektor.toplam"
TOTAL_TP = "bddk.monthly.63e49226af6267f8.sektor.tp"
KAMU = "bddk.monthly.63e49226af6267f8.kamu.toplam"


def _shown(*ids: str, alternative_only: bool = False) -> tuple[ShownCandidate, ...]:
    return tuple(ShownCandidate(series_id, alternative_only) for series_id in ids)


def test_item_key_groups_bddk_variants_only() -> None:
    assert item_key(TOTAL) == item_key(KAMU) == "bddk.monthly.63e49226af6267f8"
    assert item_key("evds.cpi") == "evds.cpi"


@pytest.mark.parametrize("origin", ["user", "synonym"])
def test_exact_winner_of_user_or_synonym_is_exact(origin: str) -> None:
    searches = [SearchRecord("exact", _shown("evds.cpi"), exact_origin=origin)]

    assert classify_series("evds.cpi", searches) == "exact"


def test_defaulted_exact_winner_is_default() -> None:
    searches = [SearchRecord("exact", _shown(TOTAL, TOTAL_TP), exact_origin="user", defaulted=True)]

    assert classify_series(TOTAL, searches) == "default"


def test_a_later_clean_exact_outranks_a_default() -> None:
    searches = [
        SearchRecord("exact", _shown(TOTAL), exact_origin="user", defaulted=True),
        SearchRecord("exact", _shown(TOTAL), exact_origin="user"),
    ]

    assert classify_series(TOTAL, searches) == "exact"


def test_exact_only_from_a_model_alternative_is_alternative() -> None:
    searches = [SearchRecord("exact", _shown("bddk.total_credit.month_end"), exact_origin="alternative")]

    assert classify_series("bddk.total_credit.month_end", searches) == "alternative"


def test_candidate_picked_from_an_ambiguous_search_is_candidate() -> None:
    searches = [SearchRecord("ambiguous", _shown("a", "b"))]

    assert classify_series("b", searches) == "candidate"


def test_candidate_only_alternatives_found_is_alternative() -> None:
    searches = [
        SearchRecord(
            "ambiguous", (ShownCandidate("a"), ShownCandidate("b", alternative_only=True))
        )
    ]

    assert classify_series("b", searches) == "alternative"
    assert classify_series("a", searches) == "candidate"


def test_another_variant_of_a_shown_item_is_candidate() -> None:
    searches = [SearchRecord("exact", _shown(TOTAL), exact_origin="user", defaulted=True)]

    assert classify_series(KAMU, searches) == "candidate"


def test_series_no_search_showed_is_unsearched() -> None:
    searches = [SearchRecord("none"), SearchRecord("ambiguous", _shown("a"))]

    assert classify_series("evds.cpi", searches) == "unsearched"
    assert classify_series("evds.cpi", []) == "unsearched"


def test_clean_exact_needs_no_sentence() -> None:
    assert selection_sentence_tr("exact", "TÜFE") is None


def test_default_sentence_names_the_default() -> None:
    sentence = selection_sentence_tr("default", "Tüketici Kredileri", default_tr="Sektör, Toplam")

    assert sentence == (
        "Tüketici Kredileri kullanıldı; soruda banka grubu ya da kolon belirtilmediği için "
        "varsayılan (Sektör, Toplam) alındı. Başka bir grup ya da kolonu kastettiyseniz belirtin."
    )


def test_candidate_sentence_lists_at_most_three_others_and_skips_itself() -> None:
    sentence = selection_sentence_tr(
        "candidate", "X", other_names_tr=["X", "Y", "Z", "W", "V"]
    )

    assert sentence == (
        "Soru birden fazla seriye uyuyordu; X kullanıldı (diğer adaylar: Y, Z, W). "
        "Başka bir seriyi kastettiyseniz belirtin."
    )


@pytest.mark.parametrize("provenance", ["alternative", "unsearched"])
def test_every_non_exact_class_invites_a_correction(provenance: str) -> None:
    sentence = selection_sentence_tr(provenance, "X")

    assert sentence is not None
    assert sentence.startswith(("Sorudaki", "X,"))
    assert sentence.endswith("Başka bir seriyi kastettiyseniz belirtin.")


# -- from the run's own observations -------------------------------------------


def _search_obs(summary: dict[str, object], *, status: ExecutionStatus = ExecutionStatus.OK):
    return AgentObservation(
        step_index=1,
        action="catalog",
        thought_tr="Seriyi ariyorum",
        goal_tr="Katalog aramasi",
        status=status,
        summary={"operation": "search", **summary},
    )


def _row(series_id: str, name: str, **extra: object) -> dict[str, object]:
    return {"id": series_id, "ad": name, **extra}


def _no_lookup(ids: frozenset[str]) -> dict[str, str]:
    raise AssertionError(f"katalog okunmamaliydi: {sorted(ids)}")


def test_search_record_reads_what_the_digest_showed() -> None:
    record = search_record(
        {
            "operation": "search",
            "verdict": "ambiguous",
            "sorgular": ["tuketim harcamasi", "tuketici kredileri"],
            "sorgu_kaynaklari": ["kullanici", "alternatif"],
            "results": [_row("a", "A", bulan=[0, 1]), _row("b", "B", bulan=[1])],
        }
    )

    assert record == SearchRecord(
        "ambiguous", (ShownCandidate("a"), ShownCandidate("b", alternative_only=True))
    )
    assert search_record({"operation": "describe", "results": []}) is None


@pytest.mark.parametrize(
    ("kaynak", "origin"), [(None, "user"), ("esanlam", "synonym"), ("alternatif", "alternative")]
)
def test_search_record_maps_the_exact_origin_back(kaynak: str | None, origin: str) -> None:
    summary: dict[str, object] = {
        "operation": "search",
        "verdict": "exact",
        "results": [_row("a", "A")],
    }
    if kaynak is not None:
        summary["exact_kaynagi"] = kaynak

    record = search_record(summary)

    assert record is not None and record.exact_origin == origin


def test_a_defaulted_exact_is_traced_with_its_default() -> None:
    searches = [
        _search_obs(
            {
                "verdict": "exact",
                "results": [
                    _row(
                        TOTAL,
                        "Krediler - Sektor - Toplam",
                        varsayilan="varsayilan boyut: banka grubu=sektor, kolon=toplam",
                    )
                ],
            }
        )
    ]

    (selection,) = series_selections(
        {"series_ids": [TOTAL]}, searches, lookup_names_tr=_no_lookup
    )

    assert selection.provenance == "default"
    assert "varsayılan (banka grubu: sektor, kolon: toplam) alındı" in (selection.sentence_tr or "")


def test_a_shown_candidate_is_traced_with_the_reason_and_the_other_candidates() -> None:
    searches = [
        _search_obs(
            {
                "verdict": "ambiguous",
                "results": [_row("a", "Tuketici Kredileri"), _row("b", "Konut Kredileri")],
            },
            status=ExecutionStatus.INCONCLUSIVE,
        )
    ]
    arguments = {"series_ids": ["b"], "selection_reason_tr": "Soru konut kredisini soruyor"}

    (selection,) = series_selections(arguments, searches, lookup_names_tr=_no_lookup)

    assert selection.provenance == "candidate"
    assert selection.name_tr == "Konut Kredileri"
    assert selection.selection_reason_tr == "Soru konut kredisini soruyor"
    assert selection.sentence_tr == (
        "Soru birden fazla seriye uyuyordu; Konut Kredileri kullanıldı "
        "(diğer adaylar: Tuketici Kredileri). Başka bir seriyi kastettiyseniz belirtin."
    )


def test_a_reason_carrying_a_digit_is_withheld_but_the_id_is_not_refused() -> None:
    searches = [_search_obs({"verdict": "ambiguous", "results": [_row("a", "A"), _row("b", "B")]})]

    (selection,) = series_selections(
        {"series_ids": ["a"], "selection_reason_tr": "2024 verisi daha yeni"},
        searches,
        lookup_names_tr=_no_lookup,
    )

    assert selection.provenance == "candidate"
    assert selection.selection_reason_tr is None
    assert selection.reason_withheld


def test_an_unsearched_id_is_named_from_the_catalog_and_an_invalid_search_counts_for_nothing() -> None:
    searches = [
        _search_obs(
            {"verdict": "exact", "results": [_row("evds.cpi", "TUFE")]},
            status=ExecutionStatus.INVALID,
        )
    ]
    asked: list[frozenset[str]] = []

    def lookup(ids: frozenset[str]) -> dict[str, str]:
        asked.append(ids)
        return {"evds.cpi": "Tuketici Fiyat Endeksi"}

    (selection,) = series_selections(
        {"series_ids": ["evds.cpi"]}, searches, lookup_names_tr=lookup
    )

    assert asked == [frozenset({"evds.cpi"})]
    assert selection.provenance == "unsearched"
    assert selection.sentence_tr == (
        "Tuketici Fiyat Endeksi, katalog aramasında gösterilmeden doğrudan seçildi. "
        "Başka bir seriyi kastettiyseniz belirtin."
    )


def test_selection_note_joins_each_sentence_once() -> None:
    chosen = SeriesSelection(
        series_id="b", provenance="candidate", name_tr="B", sentence_tr="B secildi."
    )
    clean = SeriesSelection(series_id="a", provenance="exact", name_tr="A")
    read = AgentObservation(
        step_index=2,
        action="lakehouse",
        thought_tr="Oku",
        goal_tr="Tablo",
        status=ExecutionStatus.OK,
        series_selections=(clean, chosen),
    )

    assert selection_note_tr([read, read]) == "B secildi."
    assert selection_note_tr([]) is None


_SENTENCE = "Soru birden fazla seriye uyuyordu; Konut Kredileri kullanıldı."


def _answered_run(narrator: object | None = None):
    """An OK run whose table came from a candidate the model picked."""

    plan = AnalysisPlan(
        question_summary_tr="Konut kredisinde aykiri deger var mi?",
        deliverables=(
            DeliverableSpec(id="analysis", description_tr="Tarama", required=True, kind="analysis"),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", purpose_tr="Oku", outputs_for=()),
            PlannedStep(id="s2", tool="anomaly", purpose_tr="Tara", outputs_for=("analysis",)),
        ),
    )
    read = AgentObservation(
        step_index=1,
        action="lakehouse",
        thought_tr="Oku",
        goal_tr="Tablo",
        status=ExecutionStatus.OK,
        planned_step_id="s1",
        series_selections=(
            SeriesSelection(
                series_id="b", provenance="candidate", name_tr="Konut Kredileri", sentence_tr=_SENTENCE
            ),
        ),
    )
    scan = AgentObservation(
        step_index=2,
        action="anomaly",
        thought_tr="Tara",
        goal_tr="Aykiri deger",
        status=ExecutionStatus.INCONCLUSIVE,
        artifact_ids=("artifact_analysis",),
        verified_answer_tr="Esikte aykiri donem bulunamadi.",
        planned_step_id="s2",
        outputs_for=("analysis",),
    )
    claim = VerifiedClaimRef(
        claim_id="claim_analysis",
        deliverable_id="analysis",
        observation_step=2,
        artifact_id="artifact_analysis",
        artifact_version=1,
        evidence_ids=("evidence",),
        answer_tr="Esikte aykiri donem bulunamadi.",
    )
    return CompletionGate(narrator=narrator).evaluate(  # type: ignore[arg-type]
        run_id="run",
        plan=plan,
        action="answer",
        observations=[read, scan],
        claims=[claim],
        budget=AgentBudget(),
    )


def test_the_answer_ends_with_the_selection_sentence() -> None:
    outcome = _answered_run()

    assert outcome.status is ExecutionStatus.OK
    assert outcome.answer_tr == f"Esikte aykiri donem bulunamadi.\n\n{_SENTENCE}"


def test_the_narrator_cannot_drop_the_selection_sentence() -> None:
    class Rephrasing:
        def narrate(self, *, question_tr: str, verified_text: str) -> str:
            return "Taramada esikte aykiri donem cikmadi."

    outcome = _answered_run(Rephrasing())

    assert outcome.answer_tr == f"Taramada esikte aykiri donem cikmadi.\n\n{_SENTENCE}"
