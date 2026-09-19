"""Finance answer renderers referenced by finance ``RecipeDefinition`` records."""

from __future__ import annotations

from ...contracts import EvidenceGrade, RecipePayload, VerifiedValue
from ...evidence.claims import (
    GRADE_CAVEATS,
    NOMINAL_CAVEAT_TR,
    _count,
    _direction_tr,
    _month,
    _months_text,
    _number,
    _text,
    _year,
)
from ...scripts.spec import ClaimMaterial


def _material(answer: str, used: tuple[str, ...], caveats: list[str]) -> ClaimMaterial:
    return ClaimMaterial(answer_tr=answer, used_value_names=used, caveats_tr=tuple(caveats))


def housing_credit_rate_claim(values: dict[str, VerifiedValue], payload: RecipePayload) -> ClaimMaterial:
    start, end = _month(values, "start_month"), _month(values, "end_month")
    count, down = _count(values, "month_count"), _count(values, "rate_decreased_month_count")
    exceptions = _count(values, "rate_down_credit_not_increased_month_count")
    return _material(
        f"{start}–{end} döneminde {count} ay incelendi. Faiz {down} ayda düştü; "
        f"bu ayların {exceptions} tanesinde konut kredisi stoku artmadı.",
        ("start_month", "end_month", "month_count", "rate_decreased_month_count", "rate_down_credit_not_increased_month_count"),
        [NOMINAL_CAVEAT_TR, GRADE_CAVEATS[EvidenceGrade.DESCRIPTIVE]],
    )


def banking_ratio_claim(values: dict[str, VerifiedValue], payload: RecipePayload) -> ClaimMaterial:
    is_npl = payload.result.script_ref.script_id == "analyze_nonperforming_loan_ratio"
    start, end = _month(values, "start_month"), _month(values, "end_month")
    count = _count(values, "month_count"); opening = _number(values, "opening_ratio_percent"); closing = _number(values, "closing_ratio_percent")
    inc_period = _months_text(values, "fastest_increase_periods"); dec_period = _months_text(values, "fastest_decrease_periods")
    inc = _number(values, "fastest_increase_percentage_point"); dec = _number(values, "fastest_decrease_percentage_point")
    used = ("start_month", "end_month", "month_count", "opening_ratio_percent", "closing_ratio_percent", "fastest_increase_periods", "fastest_increase_percentage_point", "fastest_decrease_periods", "fastest_decrease_percentage_point")
    if is_npl:
        period = _month(values, "decomposition_period"); change = _number(values, "decomposition_ratio_change_percentage_point"); numerator = _number(values, "decomposition_numerator_contribution_percentage_point"); denominator = _number(values, "decomposition_denominator_contribution_percentage_point")
        answer = f"{start}–{end} dönemindeki {count} ayda takipteki alacak oranı %{opening} değerinden %{closing} değerine geldi. En hızlı artış {inc_period} döneminde {inc} yüzde puan, en hızlı düşüş {dec_period} döneminde {dec} yüzde puandır. En büyük mutlak hareket olan {period} değişimi {change} yüzde puandır; pay katkısı {numerator}, payda katkısı {denominator} yüzde puandır. Seviye kırılması ayrı devam turunda oran kolonu üzerinde incelenir."
        used += ("decomposition_period", "decomposition_ratio_change_percentage_point", "decomposition_numerator_contribution_percentage_point", "decomposition_denominator_contribution_percentage_point")
        caveats = ["Pay ve payda katkıları iki olası güncelleme sırasının simetrik ortalamasıdır; gösterim yuvarlama kalanı payda katkısına eklenir.", "Katkı ayrıştırması muhasebesel bir uzlaştırmadır; ekonomik neden veya nedensellik göstermez.", GRADE_CAVEATS[EvidenceGrade.DESCRIPTIVE]]
    else:
        answer = f"{start}–{end} dönemindeki {count} ayda kredi/mevduat oranı %{opening} değerinden %{closing} değerine geldi. En hızlı artış {inc_period} döneminde {inc} yüzde puan, en hızlı düşüş {dec_period} döneminde {dec} yüzde puandır. Seviye kırılması ayrı devam turunda oran kolonu üzerinde incelenir."
        caveats = ["Kredi ve mevduat değerleri ay sonu stok bakiyeleridir; dönem içi akımı göstermez.", "En hızlı artış ve düşüş aylık oran farkıdır; ekonomik neden atfetmez.", GRADE_CAVEATS[EvidenceGrade.DESCRIPTIVE]]
    return _material(answer, used, caveats)


def consumer_loan_claim(values: dict[str, VerifiedValue], payload: RecipePayload) -> ClaimMaterial:
    start, end = _year(values, "start_year"), _year(values, "end_year")
    rows = _count(values, "row_count"); changes = _count(values, "ranking_change_count")
    diff = values["reconciliation_max_abs_diff_try_million"].value
    answer = f"{start}–{end} yıl sonları için {rows} bileşen satırı hesaplandı. Pay sıralaması {changes} kez değişti. BDDK doğrudan toplamı ile bileşen toplamı en fazla {diff:g} milyon TL farkla uzlaştı."
    return _material(answer, ("start_year", "end_year", "year_count", "row_count", "ranking_change_count", "reconciliation_max_abs_diff_try_million"), ["İlk yılın nominal ve reel yıllık değişimi, önceki yıl sonu paket dışında olduğu için kullanılamaz.", "Değerler BDDK ay sonu stokudur; dönem içi kredi kullandırımını göstermez.", "Bireysel kredi kartları tüketici kredileri paydasına dahil değildir.", "Reel yıllık değişim TÜFE 2025=100 endeksiyle hesaplanmıştır.", GRADE_CAVEATS[EvidenceGrade.DESCRIPTIVE]])


def province_credit_deposit_claim(values: dict[str, VerifiedValue], payload: RecipePayload) -> ClaimMaterial:
    year = _year(values, "year"); quarter = _count(values, "quarter"); province = _count(values, "valid_province_count"); top = _count(values, "top_row_count"); bottom = _count(values, "bottom_row_count"); aggregate = _count(values, "aggregate_context_count"); coverage = values["coverage_status"].value
    if coverage == "complete": answer = f"{year} yılının {quarter}. çeyreğinde {province} il hesaplandı. Kredi/mevduat oranı en yüksek {top} ve en düşük {bottom} il, yuvarlanmamış oranla sıralandı; {aggregate} yurt dışı/toplam satırı sıralamadan ayrı gösterildi."
    elif coverage == "partial_result": answer = f"{year} yılının {quarter}. çeyreği için kısmi sonuç üretildi: {province} geçerli il arasında en yüksek {top} ve en düşük {bottom} satır gösterildi; tam il evreni iddiası yapılmadı. {aggregate} yurt dışı/toplam satırı sıralamadan ayrı tutuldu."
    else: raise ValueError("Doğrulanmış kapsama durumu eksik")
    return _material(answer, ("year", "quarter", "valid_province_count", "top_row_count", "bottom_row_count", "aggregate_context_count", "coverage_status"), ["Kaynak değerler bin TL, gösterim değerleri milyon TL ölçeğindedir; oran aynı ölçekli ham değerlerden hesaplanmıştır.", "Harita, güvenilir il-geometri eşlemesi bulunmadığı için yayımlanmadı.", "Araştırma hipotezleri test edilmemiştir ve il bazında neden atfetmez.", GRADE_CAVEATS[EvidenceGrade.DESCRIPTIVE]])


def province_real_growth_claim(values: dict[str, VerifiedValue], payload: RecipePayload) -> ClaimMaterial:
    start, end = _text(values, "start_period"), _text(values, "end_period"); count = _count(values, "eligible_province_count"); credit = _count(values, "credit_top_count"); deposit = _count(values, "deposit_top_count"); overlap = _count(values, "overlap_count"); coverage = _text(values, "coverage_status")
    if _text(values, "population_robustness_status") != "not_testable": raise ValueError("Doğrulanmış sağlamlık durumu eksik")
    prefix = "tam kapsamayla" if coverage == "complete" else "kısmi kapsamayla"
    answer = f"{start}–{end} arasında {count} ortak il {prefix} incelendi. Kişi başına reel kredi için {credit}, reel mevduat için {deposit} ilk-grup satırı üretildi; iki grupta ortak {overlap} il var. TÜİK nüfusuyla bağımsız uç-dönem kontrolü mevcut dönemle test edilemedi."
    return _material(answer, ("start_period", "end_period", "eligible_province_count", "credit_top_count", "deposit_top_count", "overlap_count", "coverage_status", "population_robustness_status"), ["Ulusal TÜFE bütün illere ortak uygulandığı için reel ve nominal büyüme sıralaması aynıdır.", "Sonuç il bazlı fiyat veya yaşam maliyeti farkını ölçmez.", "TÜİK nüfusu yıllık ve son doğrulanmış referans tarihi 2025 yıl sonu olduğu için 2026 ikinci çeyrek sağlamlık hesabı yapılmadı.", "Harita, güvenilir il-geometri eşlemesi bulunmadığı için yayımlanmadı.", GRADE_CAVEATS[EvidenceGrade.DESCRIPTIVE]])


def province_sector_claim(values: dict[str, VerifiedValue], payload: RecipePayload) -> ClaimMaterial:
    start, end = _text(values, "start_period"), _text(values, "end_period"); periods = _count(values, "period_count"); provinces = _count(values, "province_count"); tourism = _count(values, "tourism_tracked_count"); agriculture = _count(values, "agriculture_tracked_count")
    hhi_names = ("start_tourism_hhi", "start_agriculture_hhi", "end_tourism_hhi", "end_agriculture_hhi"); hhi = {name: float(values[name].value) for name in hhi_names}
    labels = {"tourism": "turizm", "agriculture": "tarım"}; start_sector = _text(values, "start_more_concentrated_sector"); end_sector = _text(values, "end_more_concentrated_sector")
    start_cmp = "iki sektörün HHI'sı eşitti" if start_sector == "equal" else f"{labels[start_sector]} daha yoğundu"; end_cmp = "iki sektörün HHI'sı eşitti" if end_sector == "equal" else f"{labels[end_sector]} daha yoğundu"
    answer = f"{start}–{end} arasında {provinces} il ve {periods} çeyrek incelendi. HHI (0–10.000) başlangıçta turizm için {hhi['start_tourism_hhi']:.2f}, tarım için {hhi['start_agriculture_hhi']:.2f}; bitişte turizm için {hhi['end_tourism_hhi']:.2f}, tarım için {hhi['end_agriculture_hhi']:.2f}. HHI'ya göre başlangıçta {start_cmp}, bitişte {end_cmp}; uç-dönem birleşiminde turizm için {tourism}, tarım için {agriculture} il izlendi."
    used = ("start_period", "end_period", "period_count", "province_count", "tourism_tracked_count", "agriculture_tracked_count", *hhi_names, "start_more_concentrated_sector", "end_more_concentrated_sector", "broad_exposure_status", "map_status")
    return _material(answer, used, ["Değerler nominal sektör kredi stokudur; yeni kredi kullandırımını veya reel büyümeyi göstermez.", "Geniş maruziyet bileşenlerinin ayrık olduğu doğrulanmadığı için ikincil kontrol test edilemedi.", "Harita, güvenilir il-geometri eşlemesi bulunmadığı için yayımlanmadı.", GRADE_CAVEATS[EvidenceGrade.DESCRIPTIVE]])


def deflate_claim(values: dict[str, VerifiedValue], payload: RecipePayload) -> ClaimMaterial:
    base = _month(values, "base_month"); count = _count(values, "month_count"); index_base = _text(values, "cpi_index_base")
    answer = f"Nominal konut kredisi sütunu korunarak {base} fiyatlarıyla reel konut kredisi sütunu eklendi. {count} aylık satır ve önceki kolonlar korundu."
    caveats = [f"TÜFE endeks bazı {index_base}; hesapta kullanılan fiyat referans ayı {base}.", GRADE_CAVEATS[EvidenceGrade.DESCRIPTIVE]]
    if payload.result.summary.get("base_month_defaulted"): answer += f" Referans ay belirtilmedi; aktif tablonun son ayı ({base}) kullanıldı."; caveats.append(f"Referans ay belirtilmediği için aktif tablonun son ayı ({base}) baz alındı.")
    return _material(answer, ("base_month", "month_count", "cpi_index_base"), caveats)


def mortgaged_share_claim(values: dict[str, VerifiedValue], payload: RecipePayload) -> ClaimMaterial:
    count = _count(values, "month_count"); down = _count(values, "rate_down_month_count"); increased = _count(values, "share_increased_month_count"); decreased = _count(values, "share_decreased_month_count"); unchanged = _count(values, "share_unchanged_month_count")
    if values["share_column"].value != "mortgaged_housing_sales_share_percent" or increased + decreased + unchanged != down: raise ValueError("Doğrulanmış ipotekli satış payı özeti tutarsız")
    return _material(f"Ipotekli satis payi {count} aylik tabloya eklendi. Faizin dustugu {down} ayin {increased} tanesinde pay artti, {decreased} tanesinde azaldi, {unchanged} tanesinde degismedi.", ("month_count", "rate_down_month_count", "share_increased_month_count", "share_decreased_month_count", "share_unchanged_month_count", "share_column"), [GRADE_CAVEATS[EvidenceGrade.DESCRIPTIVE]])


def housing_price_index_claim(values: dict[str, VerifiedValue], payload: RecipePayload) -> ClaimMaterial:
    count = _count(values, "month_count"); start, end = _month(values, "start_month"), _month(values, "end_month"); opening, closing = _number(values, "opening_index"), _number(values, "closing_index")
    if values["index_column"].value != "housing_price_index": raise ValueError("Doğrulanmış KFE sütunu eksik")
    return _material(f"{start}–{end} arasindaki {count} aylik Q02 tablosuna Konut Fiyat Endeksi sutunu eklendi. Endeks {opening:g} duzeyinden {closing:g} duzeyine geldi; onceki hucreler korundu.", ("month_count", "start_month", "end_month", "opening_index", "closing_index", "index_column"), ["Bu adim yalniz KFE serisini ekler; iliski veya nedensellik sonucu uretmez.", GRADE_CAVEATS[EvidenceGrade.DESCRIPTIVE]])


def bist_gold_claim(values: dict[str, VerifiedValue], payload: RecipePayload) -> ClaimMaterial:
    report = _text(values, "report_period"); sq, eq = values["start_quantity"].value, values["end_quantity"].value; qu = _text(values, "quantity_unit"); sp, ep = values["start_evds_price"].value, values["end_evds_price"].value; pu = _text(values, "evds_price_unit"); qd, pd = _text(values, "quantity_direction"), _text(values, "price_direction"); same = _text(values, "directions_same")
    answer = f"Borsa İstanbul Altın İşlemleri belgesinin rapor dönemi {report}. İşlem miktarı {sq} {qu} düzeyinden {eq} {qu} düzeyine {_direction_tr(qd)}. EVDS BIST altın kapanışı ({pu}) {sp} düzeyinden {ep} düzeyine {_direction_tr(pd)}. Fiyat yönü ile işlem miktarı yönü {same}. Nedensellik iddiası yoktur."
    return _material(answer, ("report_period", "start_quantity", "end_quantity", "quantity_unit", "quantity_direction", "start_evds_price", "end_evds_price", "evds_price_unit", "price_direction", "directions_same"), [GRADE_CAVEATS[EvidenceGrade.DESCRIPTIVE]])


def ocr_credit_claim(values: dict[str, VerifiedValue], payload: RecipePayload) -> ClaimMaterial:
    start, end = _month(values, "start_month"), _month(values, "end_month"); sv, ev, pct = _text(values, "start_web_value"), _text(values, "end_web_value"), _text(values, "percent_change")
    return _material(f"Görseldeki toplam kredi stoku {start} döneminde {sv} milyon TL, {end} döneminde {ev} milyon TL olarak okundu ve BDDK aylık serisiyle uzlaştı. Dönemler arası yüzde değişim {pct}.", ("start_month", "end_month", "start_web_value", "end_web_value", "percent_change"), [GRADE_CAVEATS[EvidenceGrade.DESCRIPTIVE]])


def unavailable_claim(values: dict[str, VerifiedValue], payload: RecipePayload) -> ClaimMaterial:
    raise ValueError("Bu tarif doğrulanmış cevap yerine sınırlama sonucu üretir")
