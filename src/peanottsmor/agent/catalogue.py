"""The model-facing menu: nine hand-written action descriptions, and the
ready slice of the series catalog.

`model_json_schema()` was measured against the eight tool/recipe params models
this loop drives and comes out to ~6.9KB once `$defs`, titles and descriptions
are all included -- too much to spend on every one of up to eight turns. What
the model actually needs per action is the field name, its type in one word,
and one Turkish sentence; real validation still happens downstream against the
real params model (`LakehouseToolRequest`, `WebSearchArgs`, `ApplyOperatorParams`,
...), so nothing here has to be exhaustive or authoritative.
"""

from __future__ import annotations

from pathlib import Path

from ..catalog import load_catalog
from ..contracts import CatalogStatus, SeriesMeta

#: Hand-authored, compact. Keys are `AgentActionName` values; kept as plain
#: dicts (not a pydantic model) because this is prompt text, never validated.
ACTIONS_TR: dict[str, dict[str, object]] = {
    "lakehouse": {
        "aciklama": "Kayıtlı seri id'lerini ve ay aralığını lakehouse'tan tek tabloya getirir.",
        "alanlar": {
            "series_ids": "aşağıdaki katalogdan kayıtlı seri id listesi (en az 1)",
            "start_month": "YYYY-MM",
            "end_month": "YYYY-MM",
            "entity": "panel serisiyse il/varlık adı; değilse null",
        },
    },
    "web_search": {
        "aciklama": "Lakehouse'ta olmayan bir bilgiyi web'de arar; kanıt üretmez, yalnız aday listesi döner.",
        "alanlar": {
            "query": "arama sorgusu, en az 3 karakter",
            "max_results": "1-5 arası, varsayılan 5",
        },
    },
    "web_url": {
        "aciklama": (
            "Bir web sayfasını veya bir önceki web_search adımının adayını "
            "getirip okur; HTML, PDF, Excel, görsel içerikten metin/tablo çıkarır."
        ),
        "alanlar": {
            "url": "doğrudan https URL; candidate_id ile birlikte kullanılamaz",
            "candidate_id": "önceki web_search adımının döndürdüğü aday id'si",
        },
    },
    "compute": {
        "aciklama": (
            "Aktif tablodaki bir veya iki sütundan yeni bir sütun türetir. "
            "Aktif tablo yoksa önce lakehouse ile bir tablo oluşturulmalı."
        ),
        "alanlar": {
            "operation": "ratio | pct_change | delta | rebase_index | deflate",
            "column": "ana sütun adı (oranda pay, deflate'te nominal seri)",
            "other_column": "yalnız ratio (payda) ve deflate (fiyat endeksi) için; diğerlerinde null",
            "base_period": "yalnız rebase_index ve deflate için YYYY-MM; diğerlerinde null",
        },
    },
    "anomaly": {
        "aciklama": "Aktif tablodaki bir sütunda sıra dışı (aykırı) ayları işaretler.",
        "alanlar": {
            "column": "aktif tablodaki sütun adı",
            "transform": "level | pct_change | diff, varsayılan level",
            "threshold": "eşik (z-skoru), opsiyonel",
        },
    },
    "change_detection": {
        "aciklama": "Aktif tablodaki bir sütunda trend/seviye kırılma noktalarını bulur.",
        "alanlar": {
            "column": "aktif tablodaki sütun adı",
            "transform": "level | pct_change | diff, varsayılan level",
        },
    },
    "causality": {
        "aciklama": "Aktif tablodaki iki sütun arasında gecikmeli (lagged) ilişkiyi test eder.",
        "alanlar": {
            "cause_column": "sebep olduğu düşünülen sütun",
            "effect_column": "etkilendiği düşünülen sütun",
            "hypothesis_tr": "kısa Türkçe hipotez cümlesi",
            "claim_level": "association | causal (zorunlu); yalnız hüküm etiketini seçer",
        },
    },
    "answer": {
        "aciklama": (
            "Soruyu cevaplamaya yetecek doğrulanmış adım(lar) tamamlandığında seç. "
            "Kendi metnini yazmazsın; cevap, tamamlanan adımların doğrulanmış "
            "cümlelerinden kurulur."
        ),
        "alanlar": {},
    },
    "stop": {
        "aciklama": "Soru kayıtlı veri veya araçlarla cevaplanamıyorsa nedeniyle birlikte dur.",
        "alanlar": {
            "reason_code": "no_matching_data | missing_context | unsupported_question",
        },
    },
}


def ready_series_catalogue(repo_root: Path) -> tuple[dict[str, object], ...]:
    """The `status == ready` slice of the catalog, projected to what a planner
    needs to name a series: id, human name, unit, coverage. Everything else on
    `SeriesMeta` (aliases, aggregation rule, trust, ...) is reviewer/verifier
    material, not something a model chooses between."""

    catalog: tuple[SeriesMeta, ...] = load_catalog(repo_root)
    return tuple(
        {
            "id": series.series_id,
            "ad": series.name_tr,
            "birim": series.unit,
            "kapsam": f"{series.coverage_start or '?'}..{series.coverage_end or '?'}",
        }
        for series in catalog
        if series.status == CatalogStatus.READY
    )
