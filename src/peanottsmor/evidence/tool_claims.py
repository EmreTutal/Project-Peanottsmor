"""Deterministic answer renderers for verified analytics tool results."""

from __future__ import annotations

import re

from ..contracts import AnalysisPayload, EvidenceGrade, VerifiedValue
from .analytics_claims import (
    render_anomaly,
    render_change_point,
    render_lagged_association,
)
from .claims import ClaimMaterial


DESCRIPTIVE_CAVEAT = "Bu betimsel karşılaştırma nedensellik kanıtı değildir."
_GRADE_CAVEATS = {
    EvidenceGrade.DESCRIPTIVE: DESCRIPTIVE_CAVEAT,
    EvidenceGrade.NOT_TESTABLE: "Bu iddia mevcut veriyle test edilemedi.",
    EvidenceGrade.INCONCLUSIVE: "Analiz bu iddia için yeterli kanıt üretmedi.",
    EvidenceGrade.WEAK_ASSOCIATION: "Bu zayıf birliktelik nedensellik kanıtı değildir.",
    EvidenceGrade.HYPOTHESIS_SUPPORTED: "Hipotez desteklenmektedir; nedensellik kanıtı değildir.",
    EvidenceGrade.CAUSAL_CLAIM_NOT_IDENTIFIED: "Nedensellik bu analizle belirlenemedi.",
}
_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _count(values: dict[str, VerifiedValue], name: str) -> int:
    item = values.get(name)
    if item is None or isinstance(item.value, bool) or not isinstance(item.value, int):
        raise ValueError(f"Doğrulanmış sayaç eksik: {name}")
    return item.value


def _month(values: dict[str, VerifiedValue], name: str) -> str:
    item = values.get(name)
    if item is None or not isinstance(item.value, str) or not _MONTH.match(item.value):
        raise ValueError(f"Doğrulanmış ay eksik: {name}")
    return item.value


def registered_series_table_claim(
    values: dict[str, VerifiedValue], payload: AnalysisPayload
) -> ClaimMaterial:
    start, end = _month(values, "start_month"), _month(values, "end_month")
    rows, series = _count(values, "row_count"), _count(values, "series_count")
    return ClaimMaterial(
        answer_tr=(
            f"Katalogdaki {series} kayıtlı seri, {start}–{end} dönemi için "
            f"{rows} aylık tek tabloda hazırlandı."
        ),
        used_value_names=("series_count", "start_month", "end_month", "row_count"),
        caveats_tr=(
            "Bu adım yalnız kayıtlı serileri tabloya getirir; oran, reel dönüşüm, "
            "ilişki veya nedensellik sonucu üretmez.",
            DESCRIPTIVE_CAVEAT,
        ),
    )


def external_monthly_series_claim(
    values: dict[str, VerifiedValue], payload: AnalysisPayload
) -> ClaimMaterial:
    start, end = _month(values, "start_month"), _month(values, "end_month")
    rows = _count(values, "row_count")
    unit, measure = values["unit"].value, values["measure_type"].value
    return ClaimMaterial(
        answer_tr=(
            f"Dış kaynaktaki aylık seri ({unit}, {measure}), {start}–{end} dönemi "
            f"için {rows} satırlık tabloya alındı."
        ),
        used_value_names=(
            "unit", "measure_type", "start_month", "end_month", "row_count", "column",
        ),
        caveats_tr=(
            "Birim ve ölçü türü kullanıcı onayıyla kaydedildi; sistem tahmin etmedi.",
            DESCRIPTIVE_CAVEAT,
        ),
    )


_CONTINUATION_PHRASES = {
    "ratio": "{column} sütununun {other_column} sütununa oranı (yüzde)",
    "pct_change": "{column} sütununun aylık yüzde değişimi",
    "delta": "{column} sütununun aylık farkı",
    "rebase_index": "{column} sütununun {base_period} = 100 endeksi",
    "deflate": (
        "{column} sütununun {other_column} fiyat endeksiyle {base_period} "
        "fiyatlarına çevrilmiş reel değeri"
    ),
    "conditional_flag": "{predicate_tr} koşulu",
}


def operator_continuation_claim(
    values: dict[str, VerifiedValue], payload: AnalysisPayload
) -> ClaimMaterial:
    operation = str(values["operation"].value)
    fields = {
        name: str(values[name].value)
        for name in ("column", "other_column", "base_period", "predicate_tr")
        if name in values
    }
    try:
        computed = _CONTINUATION_PHRASES[operation].format(**fields)
    except KeyError as exc:
        raise ValueError(f"İşlem için doğrulanmış değer eksik: {exc}") from exc
    start, end = _month(values, "start_month"), _month(values, "end_month")
    rows, empty = _count(values, "row_count"), _count(values, "empty_cell_count")
    new_column = values["new_column"].value
    answer = (
        f"{computed}, {new_column} sütunu olarak eklendi; {start}–{end} dönemindeki "
        f"{rows} aylık satır ve önceki sütunlar korundu."
    )
    if empty:
        answer += f" Tanımsız veya girdisi eksik {empty} hücre boş bırakıldı."
    used = [
        "operation", "new_column", "start_month", "end_month", "row_count",
        "empty_cell_count", *fields,
    ]
    if operation == "conditional_flag":
        matching_count = _count(values, "matching_period_count")
        used.append("matching_period_count")
        if matching_count:
            matching_periods = values.get("matching_periods")
            if matching_periods is None or not isinstance(matching_periods.value, str):
                raise ValueError("Doğrulanmış eşleşen ay listesi eksik")
            answer += (
                f" Koşul {matching_count} ayda sağlandı: "
                f"{matching_periods.value}."
            )
            used.append("matching_periods")
        else:
            answer += " Koşulu sağlayan ay yok."
    return ClaimMaterial(
        answer_tr=answer,
        used_value_names=tuple(used),
        caveats_tr=(
            "Bu adım aktif tablodaki sütunlardan kayıtlı bir operatörle tek sütun "
            "hesaplar; yeni veri getirmez, ilişki veya nedensellik sonucu üretmez.",
            DESCRIPTIVE_CAVEAT,
        ),
    )


def append_catalog_series_claim(
    values: dict[str, VerifiedValue], payload: AnalysisPayload
) -> ClaimMaterial:
    start, end = _month(values, "start_month"), _month(values, "end_month")
    rows, added = _count(values, "row_count"), _count(values, "added_count")
    columns = values["added_columns"].value
    return ClaimMaterial(
        answer_tr=(
            f"Katalogdaki {added} kayıtlı seri ({columns}) aktif tablonun "
            f"{start}–{end} dönemindeki {rows} ayına eklendi; önceki sütunlar korundu."
        ),
        used_value_names=(
            "added_count", "added_columns", "start_month", "end_month", "row_count",
        ),
        caveats_tr=(
            "Bu adım yalnız kayıtlı serileri aktif tabloya ekler; oran, reel dönüşüm, "
            "ilişki veya nedensellik sonucu üretmez.",
            DESCRIPTIVE_CAVEAT,
        ),
    )


def append_external_series_claim(
    values: dict[str, VerifiedValue], payload: AnalysisPayload
) -> ClaimMaterial:
    start, end = _month(values, "start_month"), _month(values, "end_month")
    parent_start = _month(values, "parent_start_month")
    parent_end = _month(values, "parent_end_month")
    rows, dropped = _count(values, "row_count"), _count(values, "dropped_count")
    unit, measure = values["unit"].value, values["measure_type"].value
    column = values["column"].value
    if dropped:
        answer = (
            f"Dış kaynaktaki aylık seri ({unit}, {measure}) {column} sütunu olarak "
            f"eklendi. Hizalama ortak dönem: tablo {parent_start}–{parent_end} "
            f"döneminden {start}–{end} dönemine kırpıldı, {dropped} ay dışarıda kaldı; "
            f"kalan {rows} ayda önceki sütunlar korundu."
        )
    else:
        answer = (
            f"Dış kaynaktaki aylık seri ({unit}, {measure}) {column} sütunu olarak "
            f"eklendi; {start}–{end} dönemindeki {rows} ayın tamamı kapsandı ve "
            "önceki sütunlar korundu."
        )
    return ClaimMaterial(
        answer_tr=answer,
        used_value_names=(
            "unit", "measure_type", "column", "start_month", "end_month",
            "parent_start_month", "parent_end_month", "row_count", "dropped_count",
        ),
        caveats_tr=(
            "Birim ve ölçü türü kullanıcı onayıyla kaydedildi; sistem tahmin etmedi.",
            DESCRIPTIVE_CAVEAT,
        ),
        grade=EvidenceGrade.DESCRIPTIVE,
    )


def _analytics_claim(values, payload, renderer) -> ClaimMaterial:
    answer, used, caveats, grade = renderer(values, payload.result, _GRADE_CAVEATS)
    return ClaimMaterial(
        answer_tr=answer,
        used_value_names=tuple(used),
        caveats_tr=tuple(caveats),
        grade=grade,
    )


def anomaly_claim(
    values: dict[str, VerifiedValue], payload: AnalysisPayload
) -> ClaimMaterial:
    return _analytics_claim(values, payload, render_anomaly)


def change_detection_claim(
    values: dict[str, VerifiedValue], payload: AnalysisPayload
) -> ClaimMaterial:
    return _analytics_claim(values, payload, render_change_point)


def causality_claim(
    values: dict[str, VerifiedValue], payload: AnalysisPayload
) -> ClaimMaterial:
    return _analytics_claim(values, payload, render_lagged_association)
