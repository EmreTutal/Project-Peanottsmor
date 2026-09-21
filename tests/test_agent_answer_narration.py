"""`narration.py`: the model may rewrite the verified answer, never restate it.

The guard is the whole feature. Everything the narrator returns is discarded
unless its numeric tokens match the deterministic composition exactly, so
these tests pin the three ways a rewrite can go wrong -- an invented number, a
changed number, a dropped one -- plus the two ways the layer can be absent
(no narrator, a failing one) and still leave the verified answer intact.
"""

from __future__ import annotations

from peanottsmor.agent.narration import narrate_or_fallback, safe_narration

_VERIFIED = (
    "2021-01–2025-12 arası 60 aylık satır tek tabloda toplandı (2 seri).\n"
    "Faiz farkı 3,25 puan olarak hesaplandı."
)


class _FixedNarrator:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls: list[tuple[str, str]] = []

    def narrate(self, *, question_tr: str, verified_text: str) -> str:
        self.calls.append((question_tr, verified_text))
        return self.text


class _FailingNarrator:
    def narrate(self, *, question_tr: str, verified_text: str) -> str:
        raise RuntimeError("endpoint down")


def test_faithful_rewrite_is_accepted() -> None:
    candidate = (
        "2021-01–2025-12 arası 60 aylık satırı 2 seri hâlinde tek tabloda "
        "topladık; bu pencerede faiz farkı 3,25 puan olarak hesaplandı."
    )
    assert safe_narration(_VERIFIED, candidate) == candidate


def test_invented_number_is_rejected() -> None:
    candidate = (
        "2021-01–2025-12 arası 60 aylık satır, 2 seri; faiz farkı 3,25 puan, "
        "yani yaklaşık %12 yıllık etki."
    )
    assert safe_narration(_VERIFIED, candidate) is None


def test_changed_number_is_rejected() -> None:
    candidate = (
        "2021-01–2025-12 arası 60 aylık satır, 2 seri; faiz farkı yaklaşık "
        "3,3 puan."
    )
    assert safe_narration(_VERIFIED, candidate) is None


def test_dropped_verified_number_is_rejected() -> None:
    candidate = "Faiz farkı 3,25 puan olarak hesaplandı."
    assert safe_narration(_VERIFIED, candidate) is None


def test_json_echo_is_rejected() -> None:
    candidate = '{"dogrulanmis_bulgular": ["2021-01–2025-12 arası 60 aylık satır (2 seri) 3,25"]}'
    assert safe_narration(_VERIFIED, candidate) is None


def test_runaway_length_is_rejected() -> None:
    filler = " ve bu tablo üzerinde çalışıldı" * 60
    candidate = _VERIFIED.replace("\n", " ") + filler
    assert safe_narration(_VERIFIED, candidate) is None


def test_empty_candidate_is_rejected() -> None:
    assert safe_narration(_VERIFIED, "   ") is None


def test_fallback_keeps_verified_text_without_narrator() -> None:
    assert narrate_or_fallback(None, question_tr="soru", verified_text=_VERIFIED) == _VERIFIED


def test_fallback_keeps_verified_text_when_narrator_raises() -> None:
    text = narrate_or_fallback(
        _FailingNarrator(), question_tr="soru", verified_text=_VERIFIED
    )
    assert text == _VERIFIED


def test_fallback_keeps_verified_text_when_guard_rejects() -> None:
    narrator = _FixedNarrator("Faiz farkı yaklaşık 4 puan civarında.")
    text = narrate_or_fallback(narrator, question_tr="soru", verified_text=_VERIFIED)
    assert text == _VERIFIED


def test_accepted_rewrite_replaces_the_template_text() -> None:
    candidate = (
        "Soru için 2021-01–2025-12 arası 60 aylık satırı 2 seri hâlinde "
        "topladık ve faiz farkını 3,25 puan bulduk."
    )
    narrator = _FixedNarrator(candidate)
    text = narrate_or_fallback(narrator, question_tr="soru", verified_text=_VERIFIED)
    assert text == candidate
    assert narrator.calls == [("soru", _VERIFIED)]


def test_empty_verified_text_never_calls_the_narrator() -> None:
    narrator = _FixedNarrator("uydurma cevap")
    assert narrate_or_fallback(narrator, question_tr="soru", verified_text="") == ""
    assert narrator.calls == []


def test_completion_gate_narrates_the_ok_answer() -> None:
    """The gate's OK path hands its composed text to the narrator, and the
    accepted rewrite is what the reader gets."""

    from peanottsmor.agent.completion import CompletionGate
    from peanottsmor.agent.contracts import (
        AgentBudget,
        AgentObservation,
        AnalysisPlan,
        DeliverableSpec,
        ExecutionStatus,
        PlannedStep,
        TableAcceptance,
        VerifiedClaimRef,
    )
    from peanottsmor.contracts import ArtifactRef

    plan = AnalysisPlan(
        question_summary_tr="Tablo istendi",
        deliverables=(
            DeliverableSpec(
                id="d1",
                description_tr="Tablo",
                required=True,
                acceptance=TableAcceptance(min_row_count=1),
            ),
        ),
        steps=(
            PlannedStep(id="s1", tool="lakehouse", goal_tr="Tablo", satisfies=("d1",)),
        ),
    )
    claims = [
        VerifiedClaimRef(
            claim_id="c1",
            deliverable_id="d1",
            observation_step=1,
            artifact_id="art_1",
            artifact_version=1,
            evidence_ids=("ev_1",),
            answer_tr="Tablo 12 satırla üretildi.",
        )
    ]
    obs = [
        AgentObservation(
            step_index=1,
            action="lakehouse",
            thought_tr="Veri çek",
            goal_tr="Tablo oluştur",
            planned_step_id="s1",
            status=ExecutionStatus.OK,
        )
    ]
    narrator = _FixedNarrator("Sorduğunuz dönem için tabloyu 12 satırla kurduk.")
    gate = CompletionGate(narrator=narrator, question_tr="tablo ver")
    outcome = gate.evaluate(
        run_id="run_1",
        plan=plan,
        action="answer",
        observations=obs,
        claims=claims,
        published_tables={
            "d1": ArtifactRef(
                artifact_id="art_1",
                version=1,
                kind="table",
                relative_path="data/artifacts/art_1/v0001/table.parquet",
                media_type="application/vnd.apache.parquet",
                sha256="0" * 64,
            )
        },
        documents=[],
        budget=AgentBudget(),
    )

    assert outcome.status is ExecutionStatus.OK
    assert outcome.answer_tr == "Sorduğunuz dönem için tabloyu 12 satırla kurduk."
    assert narrator.calls == [("tablo ver", "Tablo 12 satırla üretildi.")]
