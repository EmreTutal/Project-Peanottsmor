"""Closed answer templates built only from verified values and fixed caveats."""

from __future__ import annotations

import re
import unicodedata

from ..contracts import (
    AssertionStatus, EvidenceGrade, ExecutionStatus, RecipePayload, ReportedClaim,
    VerificationReport, VerifiedValue, verification_subject_sha256,
)
from .analytics_claims import ANALYTICS_RENDERERS, ANALYTICS_SCRIPT_IDS


RENDERER_VERSION = "q01_q02_q05_q13_q14_q15_q21@1.5.0"
NOMINAL_CAVEAT_TR = (
    "Konut kredisi değerleri nominal TL'dir; enflasyondan arındırılmamıştır."
)
GRADE_CAVEATS = {
    EvidenceGrade.DESCRIPTIVE: "Bu betimsel karşılaştırma nedensellik kanıtı değildir.",
    EvidenceGrade.NOT_TESTABLE: "Bu iddia mevcut veriyle test edilemedi.",
    EvidenceGrade.INCONCLUSIVE: "Analiz bu iddia için yeterli kanıt üretmedi.",
    EvidenceGrade.WEAK_ASSOCIATION: "Bu zayıf birliktelik nedensellik kanıtı değildir.",
    EvidenceGrade.HYPOTHESIS_SUPPORTED: "Hipotez desteklenmektedir; nedensellik kanıtı değildir.",
    EvidenceGrade.CAUSAL_CLAIM_NOT_IDENTIFIED: "Nedensellik bu analizle belirlenemedi.",
}

# No current EvidenceGrade authorises a positive causal claim. This policy also
# applies when Q03 arrives; adding a causal grade requires a separate contract.
_CAUSAL_PATTERNS = (
    r"\bneden\s+ol(?:du|ur|mus|makta|acaktir|uyor)\w*\b",
    r"\byol\s+ac(?:ti|ar|mis|maktadir|acaktir|iyor)\w*\b",
    r"\bsebep\s+ol(?:du|ur|mus|uyor)\w*\b",
    r"\bnedensellik\s+kanitlan(?:di|mistir)\b",
    r"\bcaus(?:e[ds]?|ed|es)\b",
    r"\bled\s+to\b",
    r"\bcausal\s+(?:effect|proof)\b",
)


class UnsafeSynthesis(RuntimeError):
    """The material result or proposed output does not authorise publication."""


def enforce_grade_language(text_tr: str, grade: EvidenceGrade) -> None:
    """Refuse positive causal language for every currently supported grade."""

    if grade not in GRADE_CAVEATS:
        raise UnsafeSynthesis("Kayıtlı olmayan evidence grade")
    normalised = unicodedata.normalize("NFKD", text_tr.casefold())
    normalised = "".join(
        character for character in normalised
        if not unicodedata.combining(character)
    ).translate(str.maketrans("ı", "i"))
    if any(re.search(pattern, normalised) for pattern in _CAUSAL_PATTERNS):
        raise UnsafeSynthesis(f"{grade.value} grade'i nedensellik iddiasına izin vermiyor")


def add_required_caveats(payload: RecipePayload) -> RecipePayload:
    """Supply mandatory nonnumeric caveats before property verification.

    A recipe forgetting its warning should not destroy a valid calculation.
    The warning verifier still checks the material that will be published.
    """

    script_id = payload.result.script_ref.script_id
    grade = EvidenceGrade.DESCRIPTIVE
    if script_id in ANALYTICS_SCRIPT_IDS and payload.result.status is ExecutionStatus.INCONCLUSIVE:
        grade = EvidenceGrade.INCONCLUSIVE
    required = [GRADE_CAVEATS[grade]]
    if script_id == "analyze_housing_credit_rate":
        required.insert(0, NOMINAL_CAVEAT_TR)
    elif script_id not in {
        "analyze_consumer_loan_composition",
        "analyze_credit_deposit_ratio",
        "analyze_nonperforming_loan_ratio",
        "analyze_province_credit_deposit",
        "analyze_province_real_per_capita_growth",
        "analyze_province_sector_concentration",
        "deflate_housing_credit",
        "append_housing_price_index",
        "append_mortgaged_sales_share",
    } and script_id not in ANALYTICS_SCRIPT_IDS:
        raise UnsafeSynthesis("Bu script için kayıtlı claim renderer yok")
    warnings = list(dict.fromkeys([*payload.result.warnings_tr, *required]))
    result = payload.result.model_copy(update={"warnings_tr": warnings})
    return payload.model_copy(update={"result": result})


def _verified_values(
    payload: RecipePayload, report: VerificationReport,
    *, requirement_id: str, required_verifiers: set[str],
) -> dict[str, VerifiedValue]:
    if not report.safe_to_synthesize:
        raise UnsafeSynthesis(
            "Doğrulama raporu senteze izin vermedi: "
            + ", ".join(report.blocking_failure_codes)
        )
    if report.script_ref != payload.result.script_ref:
        raise UnsafeSynthesis("Doğrulama raporu başka bir script'e ait")
    if report.subject_sha256 != verification_subject_sha256(payload):
        raise UnsafeSynthesis("Sonuç doğrulamadan sonra değişti")
    if requirement_id not in report.covered_requirement_ids:
        raise UnsafeSynthesis("Claim gereksinimi doğrulama raporunda kapsanmıyor")
    checks = {check.verifier_id: check for check in report.checks}
    if len(checks) != len(report.checks):
        raise UnsafeSynthesis("Doğrulama raporu yinelenen kontrol içeriyor")
    for verifier_id in required_verifiers:
        check = checks.get(verifier_id)
        allowed = {AssertionStatus.PASSED}
        if verifier_id == "deflate.reference_month_matches_request":
            allowed.add(AssertionStatus.NOT_APPLICABLE)
        if check is None or check.status not in allowed:
            raise UnsafeSynthesis(f"Claim için zorunlu kontrol eksik: {verifier_id}")
    values = {value.name: value for value in report.verified_values}
    if len(values) != len(report.verified_values):
        raise UnsafeSynthesis("Yinelenen verified value adı")
    evidence_id = payload.evidence.get("evidence_id")
    if evidence_id not in payload.result.evidence_ids:
        raise UnsafeSynthesis("Claim evidence kimliği script sonucu ile uyuşmuyor")
    expected_producer = (
        f"{payload.result.script_ref.script_id}@{payload.result.script_ref.version}"
    )
    if any(
        value.artifact_ref != evidence_id or value.computed_by != expected_producer
        for value in values.values()
    ):
        raise UnsafeSynthesis("Verified value provenance bağı uyuşmuyor")
    return values


#: A number as a reader sees it: digits, optionally joined by a separator that
#: keeps them one token — `2024-06`, `1.234,56`, `2025=100`.
_NUMBER = re.compile(r"\d+(?:[.,:/=-]\d+)*")


def _unverified_numbers(text_tr: str, values: dict[str, VerifiedValue]) -> list[str]:
    """Return the numbers in `text_tr` that no verified value accounts for.

    Verified values are removed whole and longest-first, so `2025=100` is
    recognised as one index base rather than as the digits 2025 and 100.
    """

    residue = text_tr
    for rendered in sorted(
        (str(value.value) for value in values.values()), key=len, reverse=True
    ):
        residue = residue.replace(rendered, " ")
    return _NUMBER.findall(residue)


def _count(values: dict[str, VerifiedValue], name: str) -> int:
    item = values.get(name)
    if item is None or isinstance(item.value, bool) or not isinstance(item.value, int):
        raise UnsafeSynthesis(f"Doğrulanmış sayaç eksik: {name}")
    if item.value < 0:
        raise UnsafeSynthesis(f"Doğrulanmış sayaç negatif: {name}")
    return item.value


def _number(values: dict[str, VerifiedValue], name: str) -> float:
    item = values.get(name)
    if item is None or isinstance(item.value, bool) or not isinstance(
        item.value, (int, float)
    ):
        raise UnsafeSynthesis(f"Doğrulanmış sayı eksik: {name}")
    return float(item.value)


def _months_text(values: dict[str, VerifiedValue], name: str) -> str:
    item = values.get(name)
    if item is None or not isinstance(item.value, str) or not re.fullmatch(
        r"\d{4}-(0[1-9]|1[0-2])(?:, \d{4}-(0[1-9]|1[0-2]))*", item.value
    ):
        raise UnsafeSynthesis(f"Doğrulanmış ay listesi eksik: {name}")
    return item.value


def _month(values: dict[str, VerifiedValue], name: str) -> str:
    item = values.get(name)
    if item is None or not isinstance(item.value, str) or not re.fullmatch(
        r"\d{4}-(0[1-9]|1[0-2])", item.value
    ):
        raise UnsafeSynthesis(f"Doğrulanmış ay eksik: {name}")
    return item.value


def _year(values: dict[str, VerifiedValue], name: str) -> int:
    item = values.get(name)
    if (
        item is None
        or isinstance(item.value, bool)
        or not isinstance(item.value, int)
        or not 1900 <= item.value <= 2100
    ):
        raise UnsafeSynthesis(f"Doğrulanmış yıl eksik: {name}")
    return item.value


def render_verified_payload(
    payload: RecipePayload, report: VerificationReport
) -> RecipePayload:
    """Build registered answer text from VerifiedValue records; never pass recipe prose."""

    script = payload.result.script_ref
    # An analytics tool that ran and found nothing defensible is a finding;
    # for the two MVP recipes anything but `ok` still cannot become a claim.
    inconclusive_finding = (
        script.script_id in ANALYTICS_SCRIPT_IDS
        and payload.result.status is ExecutionStatus.INCONCLUSIVE
    )
    if (
        payload.result.status is not ExecutionStatus.OK and not inconclusive_finding
    ) or payload.result.error_code:
        raise UnsafeSynthesis("Başarılı olmayan recipe sonucu claim olarak yayımlanamaz")
    grade = EvidenceGrade.DESCRIPTIVE
    if script.version != "1.0.0":
        raise UnsafeSynthesis("Bu script sürümü için kayıtlı claim renderer yok")
    if script.script_id == "analyze_housing_credit_rate":
        requirement_id = "R_housing_credit_rate_table"
        values = _verified_values(
            payload, report, requirement_id=requirement_id,
            required_verifiers={
                "housing.row_count", "housing.month_keys", "housing.rate_counters",
                "housing.nominal_warning", "common.evidence_binding",
                "common.series_binding",
            },
        )
        start, end = _month(values, "start_month"), _month(values, "end_month")
        count = _count(values, "month_count")
        down = _count(values, "rate_decreased_month_count")
        exceptions = _count(values, "rate_down_credit_not_increased_month_count")
        answer = (
            f"{start}–{end} döneminde {count} ay incelendi. "
            f"Faiz {down} ayda düştü; bu ayların {exceptions} tanesinde "
            "konut kredisi stoku artmadı."
        )
        used_names = (
            "start_month", "end_month", "month_count", "rate_decreased_month_count",
            "rate_down_credit_not_increased_month_count",
        )
        caveats = [NOMINAL_CAVEAT_TR, GRADE_CAVEATS[grade]]
    elif script.script_id in {
        "analyze_credit_deposit_ratio",
        "analyze_nonperforming_loan_ratio",
    }:
        is_npl = script.script_id == "analyze_nonperforming_loan_ratio"
        requirement_id = (
            "R_nonperforming_loan_ratio_table"
            if is_npl
            else "R_credit_deposit_ratio_table"
        )
        required_verifiers = {
            "operator.lineage_intact",
            "operator.ratio_recomputed",
            "operator.delta_recomputed",
            "banking_ratio.summary",
            "common.evidence_binding",
            "common.series_binding",
        }
        if is_npl:
            required_verifiers.add("banking_ratio.npl_decomposition")
        values = _verified_values(
            payload,
            report,
            requirement_id=requirement_id,
            required_verifiers=required_verifiers,
        )
        start, end = _month(values, "start_month"), _month(values, "end_month")
        count = _count(values, "month_count")
        opening = _number(values, "opening_ratio_percent")
        closing = _number(values, "closing_ratio_percent")
        increase_periods = _months_text(values, "fastest_increase_periods")
        decrease_periods = _months_text(values, "fastest_decrease_periods")
        increase = _number(values, "fastest_increase_percentage_point")
        decrease = _number(values, "fastest_decrease_percentage_point")
        used_names = (
            "start_month",
            "end_month",
            "month_count",
            "opening_ratio_percent",
            "closing_ratio_percent",
            "fastest_increase_periods",
            "fastest_increase_percentage_point",
            "fastest_decrease_periods",
            "fastest_decrease_percentage_point",
        )
        if is_npl:
            decomposition_period = _month(values, "decomposition_period")
            ratio_change = _number(
                values, "decomposition_ratio_change_percentage_point"
            )
            numerator = _number(
                values, "decomposition_numerator_contribution_percentage_point"
            )
            denominator = _number(
                values, "decomposition_denominator_contribution_percentage_point"
            )
            answer = (
                f"{start}–{end} dönemindeki {count} ayda takipteki alacak oranı "
                f"%{opening} değerinden %{closing} değerine geldi. En hızlı artış "
                f"{increase_periods} döneminde {increase} yüzde puan, en hızlı düşüş "
                f"{decrease_periods} döneminde {decrease} yüzde puandır. En büyük "
                f"mutlak hareket olan {decomposition_period} değişimi {ratio_change} "
                f"yüzde puandır; pay katkısı {numerator}, payda katkısı "
                f"{denominator} yüzde puandır. Seviye kırılması ayrı devam turunda "
                "oran kolonu üzerinde incelenir."
            )
            used_names = (
                *used_names,
                "decomposition_period",
                "decomposition_ratio_change_percentage_point",
                "decomposition_numerator_contribution_percentage_point",
                "decomposition_denominator_contribution_percentage_point",
            )
            caveats = [
                "Pay ve payda katkıları iki olası güncelleme sırasının simetrik ortalamasıdır; gösterim yuvarlama kalanı payda katkısına eklenir.",
                "Katkı ayrıştırması muhasebesel bir uzlaştırmadır; ekonomik neden veya nedensellik göstermez.",
                GRADE_CAVEATS[grade],
            ]
        else:
            answer = (
                f"{start}–{end} dönemindeki {count} ayda kredi/mevduat oranı "
                f"%{opening} değerinden %{closing} değerine geldi. En hızlı artış "
                f"{increase_periods} döneminde {increase} yüzde puan, en hızlı düşüş "
                f"{decrease_periods} döneminde {decrease} yüzde puandır. Seviye "
                "kırılması ayrı devam turunda oran kolonu üzerinde incelenir."
            )
            caveats = [
                "Kredi ve mevduat değerleri ay sonu stok bakiyeleridir; dönem içi akımı göstermez.",
                "En hızlı artış ve düşüş aylık oran farkıdır; ekonomik neden atfetmez.",
                GRADE_CAVEATS[grade],
            ]
    elif script.script_id == "analyze_consumer_loan_composition":
        requirement_id = "R_consumer_loan_composition_table"
        values = _verified_values(
            payload,
            report,
            requirement_id=requirement_id,
            required_verifiers={
                "consumer_loan.year_end_shape",
                "consumer_loan.denominator_reconciliation",
                "consumer_loan.arithmetic",
                "consumer_loan.ranking",
                "consumer_loan.semantics",
                "common.evidence_binding",
                "common.series_binding",
            },
        )
        start, end = _year(values, "start_year"), _year(values, "end_year")
        year_count = _count(values, "year_count")
        row_count = _count(values, "row_count")
        ranking_changes = _count(values, "ranking_change_count")
        difference = values.get("reconciliation_max_abs_diff_try_million")
        if (
            difference is None
            or isinstance(difference.value, bool)
            or not isinstance(difference.value, (int, float))
            or difference.value < 0
        ):
            raise UnsafeSynthesis("Doğrulanmış toplam uzlaşma farkı eksik")
        answer = (
            f"{start}–{end} yıl sonları için {row_count} bileşen satırı hesaplandı. "
            f"Pay sıralaması {ranking_changes} kez değişti. BDDK doğrudan toplamı ile "
            f"bileşen toplamı en fazla {difference.value:g} milyon TL farkla uzlaştı."
        )
        used_names = (
            "start_year",
            "end_year",
            "year_count",
            "row_count",
            "ranking_change_count",
            "reconciliation_max_abs_diff_try_million",
        )
        caveats = [
            "İlk yılın nominal ve reel yıllık değişimi, önceki yıl sonu paket dışında olduğu için kullanılamaz.",
            "Değerler BDDK ay sonu stokudur; dönem içi kredi kullandırımını göstermez.",
            "Bireysel kredi kartları tüketici kredileri paydasına dahil değildir.",
            "Reel yıllık değişim TÜFE 2025=100 endeksiyle hesaplanmıştır.",
            GRADE_CAVEATS[grade],
        ]
    elif script.script_id == "analyze_province_credit_deposit":
        requirement_id = "R_province_credit_deposit_ranking"
        values = _verified_values(
            payload,
            report,
            requirement_id=requirement_id,
            required_verifiers={
                "province_credit_deposit.panel_shape",
                "province_credit_deposit.arithmetic_units",
                "province_credit_deposit.ranking_ties",
                "province_credit_deposit.map_claim_semantics",
                "common.evidence_binding",
                "common.series_binding",
            },
        )
        year = _year(values, "year")
        quarter = _count(values, "quarter")
        province_count = _count(values, "valid_province_count")
        top_count = _count(values, "top_row_count")
        bottom_count = _count(values, "bottom_row_count")
        aggregate_count = _count(values, "aggregate_context_count")
        coverage = values.get("coverage_status")
        if coverage is None or coverage.value not in {"complete", "partial_result"}:
            raise UnsafeSynthesis("Doğrulanmış kapsama durumu eksik")
        if coverage.value == "complete":
            answer = (
                f"{year} yılının {quarter}. çeyreğinde {province_count} il hesaplandı. "
                f"Kredi/mevduat oranı en yüksek {top_count} ve en düşük {bottom_count} "
                f"il, yuvarlanmamış oranla sıralandı; {aggregate_count} yurt dışı/toplam "
                "satırı sıralamadan ayrı gösterildi."
            )
        else:
            answer = (
                f"{year} yılının {quarter}. çeyreği için kısmi sonuç üretildi: "
                f"{province_count} geçerli il arasında en yüksek {top_count} ve en düşük "
                f"{bottom_count} satır gösterildi; tam il evreni iddiası yapılmadı. "
                f"{aggregate_count} yurt dışı/toplam satırı sıralamadan ayrı tutuldu."
            )
        used_names = (
            "year",
            "quarter",
            "valid_province_count",
            "top_row_count",
            "bottom_row_count",
            "aggregate_context_count",
            "coverage_status",
        )
        caveats = [
            "Kaynak değerler bin TL, gösterim değerleri milyon TL ölçeğindedir; oran aynı ölçekli ham değerlerden hesaplanmıştır.",
            "Harita, güvenilir il-geometri eşlemesi bulunmadığı için yayımlanmadı.",
            "Araştırma hipotezleri test edilmemiştir ve il bazında neden atfetmez.",
            GRADE_CAVEATS[grade],
        ]
    elif script.script_id == "analyze_province_real_per_capita_growth":
        requirement_id = "R_province_real_per_capita_growth_ranking"
        values = _verified_values(
            payload,
            report,
            requirement_id=requirement_id,
            required_verifiers={
                "province_real_growth.panel_endpoints",
                "province_real_growth.deflation_growth",
                "province_real_growth.ranking_ties",
                "province_real_growth.robustness_claims",
                "common.evidence_binding",
                "common.series_binding",
            },
        )
        start = values.get("start_period")
        end = values.get("end_period")
        coverage = values.get("coverage_status")
        robustness = values.get("population_robustness_status")
        if (
            start is None
            or end is None
            or not isinstance(start.value, str)
            or not isinstance(end.value, str)
            or coverage is None
            or coverage.value not in {"complete", "partial_result"}
            or robustness is None
            or robustness.value != "not_testable"
        ):
            raise UnsafeSynthesis("Doğrulanmış Q14 dönem/kapsama bilgisi eksik")
        province_count = _count(values, "eligible_province_count")
        credit_count = _count(values, "credit_top_count")
        deposit_count = _count(values, "deposit_top_count")
        overlap_count = _count(values, "overlap_count")
        prefix = "tam kapsamayla" if coverage.value == "complete" else "kısmi kapsamayla"
        answer = (
            f"{start.value}–{end.value} arasında {province_count} ortak il {prefix} incelendi. "
            f"Kişi başına reel kredi için {credit_count}, reel mevduat için {deposit_count} "
            f"ilk-grup satırı üretildi; iki grupta ortak {overlap_count} il var. "
            "TÜİK nüfusuyla bağımsız uç-dönem kontrolü mevcut dönemle test edilemedi."
        )
        used_names = (
            "start_period",
            "end_period",
            "eligible_province_count",
            "credit_top_count",
            "deposit_top_count",
            "overlap_count",
            "coverage_status",
            "population_robustness_status",
        )
        caveats = [
            "Ulusal TÜFE bütün illere ortak uygulandığı için reel ve nominal büyüme sıralaması aynıdır.",
            "Sonuç il bazlı fiyat veya yaşam maliyeti farkını ölçmez.",
            "TÜİK nüfusu yıllık ve son doğrulanmış referans tarihi 2025 yıl sonu olduğu için 2026 ikinci çeyrek sağlamlık hesabı yapılmadı.",
            "Harita, güvenilir il-geometri eşlemesi bulunmadığı için yayımlanmadı.",
            GRADE_CAVEATS[grade],
        ]
    elif script.script_id == "analyze_province_sector_concentration":
        requirement_id = "R_province_sector_concentration_table"
        values = _verified_values(
            payload,
            report,
            requirement_id=requirement_id,
            required_verifiers={
                "province_sector_concentration.panel_shape",
                "province_sector_concentration.shares_hhi",
                "province_sector_concentration.change_contributions",
                "province_sector_concentration.ranking_ties",
                "province_sector_concentration.units_population_claims",
                "common.evidence_binding",
                "common.series_binding",
            },
        )
        start = values.get("start_period")
        end = values.get("end_period")
        coverage = values.get("coverage_status")
        tourism_periods = values.get("tourism_max_increase_periods")
        agriculture_periods = values.get("agriculture_max_increase_periods")
        tourism_change = values.get("tourism_max_hhi_change")
        agriculture_change = values.get("agriculture_max_hhi_change")
        if (
            start is None
            or end is None
            or not isinstance(start.value, str)
            or not isinstance(end.value, str)
            or coverage is None
            or coverage.value != "complete"
            or tourism_periods is None
            or agriculture_periods is None
            or not isinstance(tourism_periods.value, str)
            or not isinstance(agriculture_periods.value, str)
            or tourism_change is None
            or agriculture_change is None
            or isinstance(tourism_change.value, bool)
            or isinstance(agriculture_change.value, bool)
            or not isinstance(tourism_change.value, (int, float))
            or not isinstance(agriculture_change.value, (int, float))
        ):
            raise UnsafeSynthesis("Doğrulanmış Q15 dönem/HHI özeti eksik")
        period_count = _count(values, "period_count")
        province_count = _count(values, "expected_province_count")
        sector_count = _count(values, "sector_count")
        answer = (
            f"{start.value}–{end.value} arasında {period_count} çeyrekte "
            f"{province_count} il ve {sector_count} sektör incelendi. "
            f"Turizmde en yüksek çeyreklik HHI değişimi {tourism_periods.value} "
            f"döneminde {tourism_change.value:g} puan; Ziraat ve Balıkçılıkta "
            f"{agriculture_periods.value} döneminde {agriculture_change.value:g} "
            "puan oldu. Tam il payları ve değişime katkılar tabloda korunmuştur."
        )
        used_names = (
            "start_period",
            "end_period",
            "period_count",
            "expected_province_count",
            "sector_count",
            "tourism_max_increase_periods",
            "tourism_max_hhi_change",
            "agriculture_max_increase_periods",
            "agriculture_max_hhi_change",
        )
        caveats = [
            "Kaynak değerler çeyrek sonu stok bakiyeleridir; yeni kredi kullandırımını göstermez.",
            "YURT DIŞI bakiyesi yurt içi il HHI hesabından ayrılmış ve kanıtta korunmuştur.",
            "Harita, güvenilir il-geometri eşlemesi bulunmadığı için yayımlanmadı.",
            GRADE_CAVEATS[grade],
        ]
    elif script.script_id == "deflate_housing_credit":
        requirement_id = "R_real_housing_credit_column"
        values = _verified_values(
            payload, report, requirement_id=requirement_id,
            required_verifiers={
                "deflate.columns_preserved", "deflate.row_keys_preserved",
                "deflate.base_month_identity", "deflate.reference_month_matches_request",
                "deflate.index_base", "common.evidence_binding",
                "common.series_binding",
            },
        )
        base = _month(values, "base_month")
        count = _count(values, "month_count")
        index_base = values.get("cpi_index_base")
        if index_base is None or index_base.value != "2025=100":
            raise UnsafeSynthesis("Doğrulanmış TÜFE endeks bazı eksik")
        answer = (
            f"Nominal konut kredisi sütunu korunarak {base} fiyatlarıyla reel "
            f"konut kredisi sütunu eklendi. {count} aylık satır ve önceki kolonlar korundu."
        )
        used_names = ("base_month", "month_count", "cpi_index_base")
        caveats = [
            f"TÜFE endeks bazı {index_base.value}; hesapta kullanılan fiyat referans ayı {base}.",
            GRADE_CAVEATS[grade],
        ]
        if payload.result.summary.get("base_month_defaulted"):
            caveats.append(
                f"Referans ay belirtilmediği için aktif tablonun son ayı ({base}) baz alındı."
            )
            answer += f" Referans ay belirtilmedi; aktif tablonun son ayı ({base}) kullanıldı."
    elif script.script_id == "append_mortgaged_sales_share":
        requirement_id = "R_mortgaged_sales_share_column"
        values = _verified_values(
            payload,
            report,
            requirement_id=requirement_id,
            required_verifiers={
                "mortgage_share.columns_preserved",
                "mortgage_share.row_keys_preserved",
                "mortgage_share.arithmetic",
                "mortgage_share.rate_down_relation",
                "common.evidence_binding",
                "common.series_binding",
            },
        )
        count = _count(values, "month_count")
        down = _count(values, "rate_down_month_count")
        increased = _count(values, "share_increased_month_count")
        decreased = _count(values, "share_decreased_month_count")
        unchanged = _count(values, "share_unchanged_month_count")
        column = values.get("share_column")
        if column is None or column.value != "mortgaged_housing_sales_share_percent":
            raise UnsafeSynthesis("Dogrulanmis ipotekli satis payi sutunu eksik")
        if increased + decreased + unchanged != down:
            raise UnsafeSynthesis("Faiz dusus ayi pay yonu sayilari tutarsiz")
        answer = (
            f"Ipotekli satis payi {count} aylik tabloya eklendi. Faizin dustugu "
            f"{down} ayin {increased} tanesinde pay artti, {decreased} tanesinde "
            f"azaldi, {unchanged} tanesinde degismedi."
        )
        used_names = (
            "month_count",
            "rate_down_month_count",
            "share_increased_month_count",
            "share_decreased_month_count",
            "share_unchanged_month_count",
            "share_column",
        )
        caveats = [GRADE_CAVEATS[grade]]
    elif script.script_id == "append_housing_price_index":
        requirement_id = "R_housing_price_index_column"
        values = _verified_values(
            payload,
            report,
            requirement_id=requirement_id,
            required_verifiers={
                "housing_price_index.columns_preserved",
                "housing_price_index.row_keys_preserved",
                "housing_price_index.source_values",
                "housing_price_index.summary",
                "common.evidence_binding",
                "common.series_binding",
            },
        )
        count = _count(values, "month_count")
        start = _month(values, "start_month")
        end = _month(values, "end_month")
        opening = _number(values, "opening_index")
        closing = _number(values, "closing_index")
        column = values.get("index_column")
        if column is None or column.value != "housing_price_index":
            raise UnsafeSynthesis("Dogrulanmis KFE sutunu eksik")
        answer = (
            f"{start}–{end} arasindaki {count} aylik Q02 tablosuna Konut Fiyat "
            f"Endeksi sutunu eklendi. Endeks {opening:g} duzeyinden {closing:g} "
            "duzeyine geldi; onceki hucreler korundu."
        )
        used_names = (
            "month_count",
            "start_month",
            "end_month",
            "opening_index",
            "closing_index",
            "index_column",
        )
        caveats = [
            "Bu adim yalniz KFE serisini ekler; iliski veya nedensellik sonucu uretmez.",
            GRADE_CAVEATS[grade],
        ]
    elif script.script_id in ANALYTICS_SCRIPT_IDS:
        requirement_id, required_verifiers, render = ANALYTICS_RENDERERS[script.script_id]
        values = _verified_values(
            payload, report, requirement_id=requirement_id,
            required_verifiers=set(required_verifiers),
        )
        try:
            answer, used_names, caveats, grade = render(values, payload.result, GRADE_CAVEATS)
        except ValueError as exc:
            raise UnsafeSynthesis(str(exc)) from exc
    else:
        raise UnsafeSynthesis("Bu script için kayıtlı claim renderer yok")

    # Operational warnings survive, but only if every number in them is one the
    # verification report established. Dropping such a warning silently would
    # lose something the user needs to see — that some data was missing, say —
    # with no trace that it happened; publishing it unchecked would put an
    # unverified number back into the answer. So an unrecognised one stops the
    # run instead, where a developer sees it rather than a reader missing it.
    extra_warnings: list[str] = []
    for warning in payload.result.warnings_tr:
        if warning in caveats:
            continue
        unverified = _unverified_numbers(warning, values)
        if unverified:
            raise UnsafeSynthesis(
                "Uyarıdaki sayılar doğrulanmış değerlere bağlı değil: "
                + ", ".join(unverified)
            )
        extra_warnings.append(warning)
    warnings = list(dict.fromkeys([*caveats, *extra_warnings]))
    for text in (answer, *warnings):
        enforce_grade_language(text, grade)
    claim = ReportedClaim(
        claim_id=f"{report.run_id}:answer", requirement_id=requirement_id,
        text_tr=answer, grade=grade,
        verified_value_ids=[values[name].value_id for name in used_names],
        evidence_id=str(payload.evidence["evidence_id"]), caveats_tr=caveats,
    )
    evidence = {
        **payload.evidence,
        "verification": report.model_dump(mode="json"),
        "verified_values": [value.model_dump(mode="json") for value in values.values()],
        "claims": [claim.model_dump(mode="json")],
        "grade": grade.value, "renderer_version": RENDERER_VERSION,
    }
    result = payload.result.model_copy(update={"warnings_tr": warnings})
    return payload.model_copy(
        update={"answer_tr": answer, "result": result, "evidence": evidence}
    )
