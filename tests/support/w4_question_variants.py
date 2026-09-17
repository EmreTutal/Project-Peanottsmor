"""Reusable W4 wording variants for Q17–Q20.

Golden question text and dispositions are read from the agent-question fixture.
Variants keep the material facts but must not be the exact golden string.
Later workflow packages should import ``variant_disposition_table`` rather than
copying these strings.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "agent_questions_v1.json"
W4_QUESTION_IDS = ("Q17", "Q18", "Q19", "Q20")


def _load_cases() -> dict[str, dict]:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return {case["id"]: case for case in payload["cases"]}


GOLDEN_CASES = _load_cases()


def golden_question(question_id: str) -> str:
    return str(GOLDEN_CASES[question_id]["question_tr"])


def golden_disposition(question_id: str) -> str:
    return str(GOLDEN_CASES[question_id]["expected_disposition"])


@dataclass(frozen=True)
class W4QuestionVariant:
    """One rewording of a golden question, with disposition from the fixture."""

    variant_id: str
    question_id: str
    question_tr: str

    @property
    def expected_disposition(self) -> str:
        return golden_disposition(self.question_id)


# Rewordings. None of these may equal ``golden_question(question_id)``.
W4_WORDING_VARIANTS: tuple[W4QuestionVariant, ...] = (
    W4QuestionVariant(
        variant_id="Q17_host_excel_export",
        question_id="Q17",
        question_tr=(
            "www.bddk.org.tr üzerindeki GelismisExceleAktar Excel çıktısından "
            "2024 konut kredisi stoklarını oku ve her ayın yeni kullandırım "
            "tutarını hesapla."
        ),
    ),
    W4QuestionVariant(
        variant_id="Q17_url_new_originations",
        question_id="Q17",
        question_tr=(
            "Şu BDDK Excel dosyasından 2024 yılı aylık konut kredisi bakiyelerini "
            "çekip yeni kullandırılan konut kredisi miktarını ay ay üret: "
            "https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisExceleAktar"
            "?baslangicYil=2024&baslangicAy=1&bitisYil=2024&bitisAy=12"
            "&periyot=1&paraBirimi=TL&taraf=10001&kalemSutun=1534"
        ),
    ),
    W4QuestionVariant(
        variant_id="Q18_kmp_pdf_evds",
        question_id="Q18",
        question_tr=(
            "borsaistanbul kıymetli madenler sayfasındaki en son Altın İşlemleri "
            "PDF'inden dönem, toplam işlem miktarı ve hacmi çıkar; aynı dönemin "
            "EVDS altın fiyatıyla yönünü karşılaştır."
        ),
    ),
    W4QuestionVariant(
        variant_id="Q18_kmp_path_gold",
        question_id="Q18",
        question_tr=(
            "https://www.borsaistanbul.com/veriler/kiymetli-madenler-ve-kiymetli-taslar-piyasasi/piyasa-verileri "
            "altındaki Altın İşlemleri PDF'ini oku ve EVDS gram altın serisiyle "
            "karşılaştır."
        ),
    ),
    W4QuestionVariant(
        variant_id="Q19_iso_months",
        question_id="Q19",
        question_tr=(
            "https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/main/q19_total_credit.png görselinden 2025-12 ve "
            "2026-06 toplam kredi rakamlarını OCR ile oku, yüzde değişimi hesapla "
            "ve lakehouse BDDK serisiyle karşılaştır."
        ),
    ),
    W4QuestionVariant(
        variant_id="Q19_named_months",
        question_id="Q19",
        question_tr=(
            "Görsel https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/main/q19_total_credit.png içinden "
            "2025 Aralık ile 2026 Haziran toplam kredisini karşılaştır; uyuşmazsa "
            "açıkça söyle."
        ),
    ),
    W4QuestionVariant(
        variant_id="Q20_bist_then_xtumy",
        question_id="Q20",
        question_tr=(
            "BIST 100 endeksinin 2025 aylık değişimini xtumy sayfasındaki "
            "veriden hesapla."
        ),
    ),
    W4QuestionVariant(
        variant_id="Q20_path_xtumy",
        question_id="Q20",
        question_tr=(
            "Lütfen BIST 100 için https://www.borsaistanbul.com/endeks/xtumy "
            "adresindeki seriyi kullan."
        ),
    ),
)

# Detector negatives: not Q20 conflicts, so they are not in the disposition table.
Q20_NON_CONFLICT_TEXTS: tuple[tuple[str, str], ...] = (
    ("Q20_bist100_only", "BIST 100 endeksinin 2025 yılındaki aylık değişimini hesapla."),
    (
        "Q20_xtumy_only",
        "https://www.borsaistanbul.com/endeks/xtumy sayfasındaki endeksin "
        "2025 aylık değişimini hesapla.",
    ),
)


def variant_disposition_table() -> dict[str, str]:
    """Maps variant_id → expected_disposition for later Q17–Q20 workflow tests."""

    return {
        variant.variant_id: variant.expected_disposition
        for variant in W4_WORDING_VARIANTS
    }
