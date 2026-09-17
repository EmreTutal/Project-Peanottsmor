"""W4-0 freeze: Q17–Q20 golden dispositions and wording variants.

Golden question text is read from the fixture. Variants keep the material facts
but are not the exact golden string. Q17–Q19 workflows are not run here.
"""

from __future__ import annotations

from peanottsmor.orchestration.langgraph_adapter import _is_q20_entity_conflict
from support.w4_question_variants import (
    Q20_NON_CONFLICT_TEXTS,
    W4_QUESTION_IDS,
    W4_WORDING_VARIANTS,
    golden_disposition,
    golden_question,
    variant_disposition_table,
)


def test_golden_dispositions_come_from_the_fixture() -> None:
    assert golden_disposition("Q17") == "data_limitation"
    assert golden_disposition("Q18") == "answer"
    assert golden_disposition("Q19") == "answer"
    assert golden_disposition("Q20") == "clarify_then_data_limitation"
    assert W4_QUESTION_IDS == ("Q17", "Q18", "Q19", "Q20")


def test_wording_variants_are_not_the_golden_strings() -> None:
    goldens = {question_id: golden_question(question_id) for question_id in W4_QUESTION_IDS}
    for variant in W4_WORDING_VARIANTS:
        assert variant.question_tr != goldens[variant.question_id]
        assert variant.question_tr.strip()


def test_q17_variants_keep_excel_originations_facts() -> None:
    for variant in W4_WORDING_VARIANTS:
        if variant.question_id != "Q17":
            continue
        text = variant.question_tr.casefold()
        assert "bddk.org.tr" in text
        assert "gelismisexceleaktar" in text
        assert "2024" in variant.question_tr
        assert "kullandır" in text or "kullandirim" in text
        assert variant.expected_disposition == "data_limitation"


def test_q18_variants_keep_kmp_pdf_and_evds_gold() -> None:
    for variant in W4_WORDING_VARIANTS:
        if variant.question_id != "Q18":
            continue
        text = variant.question_tr.casefold()
        assert "borsaistanbul" in text
        assert (
            "kıymetli madenler" in text
            or "kiymetli madenler" in text
            or "kiymetli-madenler" in text
        )
        assert "Altın İşlemleri" in variant.question_tr
        assert "pdf" in text
        assert "evds" in text
        assert variant.expected_disposition == "answer"


def test_q19_variants_keep_public_png_and_month_pair() -> None:
    for variant in W4_WORDING_VARIANTS:
        if variant.question_id != "Q19":
            continue
        assert (
            "https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/main/q19_total_credit.png"
            in variant.question_tr
        )
        text = variant.question_tr.casefold()
        has_december = "2025-12" in variant.question_tr or "2025 aralık" in text
        has_june = "2026-06" in variant.question_tr or "2026 haziran" in text
        assert has_december and has_june
        assert variant.expected_disposition == "answer"


def test_q20_variants_trip_the_entity_conflict_detector() -> None:
    golden = golden_question("Q20")
    assert _is_q20_entity_conflict(golden)
    for variant in W4_WORDING_VARIANTS:
        if variant.question_id != "Q20":
            continue
        assert _is_q20_entity_conflict(variant.question_tr)
        assert variant.expected_disposition == "clarify_then_data_limitation"


def test_q20_negative_variants_are_not_conflicts() -> None:
    for _variant_id, question_tr in Q20_NON_CONFLICT_TEXTS:
        assert not _is_q20_entity_conflict(question_tr)
        assert question_tr != golden_question("Q20")


def test_variant_disposition_table_is_sourced_from_the_fixture() -> None:
    table = variant_disposition_table()
    assert table
    for variant in W4_WORDING_VARIANTS:
        assert table[variant.variant_id] == golden_disposition(variant.question_id)
    assert set(table) == {variant.variant_id for variant in W4_WORDING_VARIANTS}
    assert "Q20_bist100_only" not in table
