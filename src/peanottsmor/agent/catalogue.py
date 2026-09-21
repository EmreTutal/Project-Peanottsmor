"""The model-facing menu: action descriptions derived from tool capabilities,
and the ready slice of the series catalog.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ..analytics.operators import base as operator_base
from ..analytics.operators import measures as operator_measures
from ..analytics.operators import deflate as deflate_operator
from ..analytics.operators import delta as delta_operator
from ..analytics.operators import pct_change as pct_change_operator
from ..analytics.operators import ratio as ratio_operator
from ..analytics.operators import rebase_index as rebase_index_operator
from ..analytics.anomaly import AnomalyParams
from ..analytics.change_detection import ChangePointParams
from ..analytics.causality import LaggedAssociationParams
from ..analytics.compute import (
    OPERATION_OPTIONAL_FIELDS,
    OPERATION_REQUIRED_FIELDS,
    ApplyOperatorParams,
)
from ..catalog import load_catalog
from ..contracts import CatalogStatus, MeasureType, SeriesMeta, WebSearchArgs, WebUrlArgs
from ..tools import CatalogSearchRequest, IngestSeriesRequest, LakehouseToolRequest
from .contracts import DeliverableKind, ToolActionName


@dataclass(frozen=True)
class ToolCapability:
    action: ToolActionName
    description_tr: str
    params_model: type[BaseModel]
    requires_active_table: bool
    produces: frozenset[DeliverableKind]
    intent_tags: frozenset[str]
    negative_intent_tags: frozenset[str]
    default_timeout_seconds: float
    mutates_table: bool


TOOL_CAPABILITIES: dict[ToolActionName, ToolCapability] = {
    "catalog_search": ToolCapability(
        action="catalog_search",
        description_tr=(
            "Doğal dildeki veri ihtiyacını katalogda arar; en fazla top-K aday, "
            "tekil/kararsız/engelli/yok kararı ve seri metadata'sı döndürür."
        ),
        params_model=CatalogSearchRequest,
        requires_active_table=False,
        produces=frozenset({"evidence"}),
        intent_tags=frozenset({"catalog", "discover", "series", "metadata"}),
        negative_intent_tags=frozenset({"compute", "web"}),
        default_timeout_seconds=10.0,
        mutates_table=False,
    ),
    "lakehouse": ToolCapability(
        action="lakehouse",
        description_tr=(
            "Kayıtlı seri id'lerini ve ay aralığını lakehouse'tan tek tabloya getirir; "
            "extend_active=true ile aktif tabloyu koruyup seriyi yeni sütun olarak ekler."
        ),
        params_model=LakehouseToolRequest,
        requires_active_table=False,
        produces=frozenset({"table", "evidence"}),
        intent_tags=frozenset({"fetch", "raw_data", "table", "series"}),
        negative_intent_tags=frozenset({"analysis", "flag", "ratio"}),
        default_timeout_seconds=30.0,
        mutates_table=True,
    ),
    "web_search": ToolCapability(
        action="web_search",
        description_tr="Lakehouse'ta olmayan bir bilgiyi web'de arar; kanıt üretmez, yalnız aday listesi döner.",
        params_model=WebSearchArgs,
        requires_active_table=False,
        produces=frozenset({"evidence"}),
        intent_tags=frozenset({"search", "candidates", "query"}),
        negative_intent_tags=frozenset({"table", "compute"}),
        default_timeout_seconds=15.0,
        mutates_table=False,
    ),
    "web_url": ToolCapability(
        action="web_url",
        description_tr=(
            "Bir web sayfasını veya bir önceki web_search adımının adayını "
            "getirip okur ve belge kanıtı olarak saklar; aktif tablo üretmez. "
            "Belgedeki aylık bir seriyi tabloya almak için ingest_series kullan."
        ),
        params_model=WebUrlArgs,
        requires_active_table=False,
        produces=frozenset({"evidence", "summary"}),
        intent_tags=frozenset({"fetch_document", "extract", "url"}),
        negative_intent_tags=frozenset({"compute"}),
        default_timeout_seconds=30.0,
        mutates_table=False,
    ),
    "ingest_series": ToolCapability(
        action="ingest_series",
        description_tr=(
            "Kullanıcının verdiği HTTPS kaynaktan açıkça adlandırılmış tek bir "
            "aylık seriyi edinir, kalite kapısından geçirir ve lakehouse kataloğuna kaydeder."
        ),
        params_model=IngestSeriesRequest,
        requires_active_table=False,
        produces=frozenset({"summary", "evidence"}),
        intent_tags=frozenset({"ingest", "acquire", "register", "external_url"}),
        negative_intent_tags=frozenset({"analysis", "compute", "search"}),
        default_timeout_seconds=30.0,
        mutates_table=False,
    ),
    "compute": ToolCapability(
        action="compute",
        description_tr=(
            "Aktif tablodaki sütunlardan yeni bir sütun türetir: oran (ratio), "
            "yüzde değişim (pct_change), fark (delta), baz endeks (rebase_index), "
            "reel dönüşüm (deflate) veya koşullu işaret (conditional_flag)."
        ),
        params_model=ApplyOperatorParams,
        requires_active_table=True,
        produces=frozenset({"column", "flag", "evidence"}),
        intent_tags=frozenset(
            {
                "derive",
                "ratio",
                "pct_change",
                "delta",
                "rebase_index",
                "deflate",
                "conditional_flag",
            }
        ),
        negative_intent_tags=frozenset({"anomaly", "causality", "break"}),
        default_timeout_seconds=15.0,
        mutates_table=True,
    ),
    "anomaly": ToolCapability(
        action="anomaly",
        description_tr="Aktif tablodaki bir sütunda sıra dışı (aykırı) ayları işaretler.",
        params_model=AnomalyParams,
        requires_active_table=True,
        produces=frozenset({"analysis", "flag", "evidence"}),
        intent_tags=frozenset({"anomaly", "outlier", "unusual"}),
        negative_intent_tags=frozenset({"ratio", "deflate"}),
        default_timeout_seconds=20.0,
        mutates_table=True,
    ),
    "change_detection": ToolCapability(
        action="change_detection",
        description_tr="Aktif tablodaki bir sütunda trend/seviye kırılma noktalarını bulur.",
        params_model=ChangePointParams,
        requires_active_table=True,
        produces=frozenset({"analysis", "evidence"}),
        intent_tags=frozenset({"change_point", "regime", "break", "structural_change"}),
        negative_intent_tags=frozenset({"ratio", "deflate"}),
        default_timeout_seconds=20.0,
        mutates_table=True,
    ),
    "causality": ToolCapability(
        action="causality",
        description_tr="Aktif tablodaki iki sütun arasında gecikmeli (lagged) ilişkiyi test eder.",
        params_model=LaggedAssociationParams,
        requires_active_table=True,
        produces=frozenset({"analysis", "evidence"}),
        intent_tags=frozenset({"lagged_association", "causality", "relationship", "granger"}),
        negative_intent_tags=frozenset({"ratio", "growth"}),
        default_timeout_seconds=25.0,
        mutates_table=False,
    ),
}

_FIELD_DESCRIPTIONS_TR: dict[str, dict[str, str]] = {
    "catalog_search": {
        "query": "aranan ekonomik kavramı, kapsamı ve gerekiyorsa banka grubunu açıkça belirten doğal dil sorgusu",
        "start_month": "opsiyonel kapsam başlangıcı YYYY-MM; end_month ile birlikte",
        "end_month": "opsiyonel kapsam sonu YYYY-MM; start_month ile birlikte",
        "source": "opsiyonel kaynak filtresi: bddk | evds",
        "frequency": "opsiyonel frekans filtresi",
        "top_k": "döndürülecek aday sayısı, 1-5; varsayılan 3",
    },
    "lakehouse": {
        "series_ids": "catalog_search sonucundan seçilmiş kayıtlı seri id listesi (en az 1)",
        "queries": "geriye uyumluluk için doğal dil sorguları; yeni planlarda önce catalog_search kullan",
        "start_month": "YYYY-MM",
        "end_month": "YYYY-MM",
        "entity": "panel serisiyse il/varlık adı; değilse null",
        "extend_active": (
            "true ise aktif tablo korunur ve series_ids yeni sütun olarak ay "
            "anahtarıyla eklenir (pencere aktif tablonunkidir); false/yoksa yeni tablo kurulur"
        ),
    },
    "web_search": {
        "query": "arama sorgusu, en az 3 karakter",
        "date_range": "opsiyonel tarih aralığı",
        "source_policy": "kaynak filtreleme politikası",
        "max_results": "sonuç sayısı (1-5)",
    },
    "web_url": {
        "url": "doğrudan https URL; candidate_id ile birlikte kullanılamaz",
        "candidate_id": "önceki web_search adımının döndürdüğü aday id'si",
        "expected_content_hint": "içerik türü ipucu",
    },
    "ingest_series": {
        "url": "kullanıcının verdiği doğrudan HTTPS kaynak adresi",
        "series_name": "serinin açık insan adı",
        "period_label": "kaynak tablodaki dönem sütununun etiketi; gerekirse Yıl|Ay",
        "value_label": "kaynak tablodaki değer sütununun etiketi",
        "unit": "serinin açık birimi",
        "measure_type": "stock | flow | rate | ratio | index",
        "expected_content_hint": "auto | html | text | excel | pdf | image",
    },
    "compute": {
        "operation": "uygulanacak analitik operatör",
        "column": "ana sütun adı (oranda pay, deflate'te nominal seri); conditional_flag hariç zorunlu",
        "other_column": "yalnız ratio (payda) ve deflate (fiyat endeksi) için; diğerlerinde null",
        "base_period": "yalnız rebase_index ve deflate için YYYY-MM; diğerlerinde null",
        "output_column": "yalnız conditional_flag için üretilecek boolean sütunun adı",
        "predicate": "yalnız conditional_flag için tipli koşul AST",
        "null_policy": (
            "yalnız conditional_flag için eksik değer politikası; diğer "
            "operasyonlarda alanı gönderme"
        ),
    },
    "anomaly": {
        "column": "aktif tablodaki tek bir sayısal sütun adı",
        "transform": "dönüşüm türü",
        "threshold": "sağlam z-skoru eşiği (2.0-6.0)",
        "deseasonalize": "mevsimsellik ayrıştırma tercihi",
        "start_month": "YYYY-MM, opsiyonel pencere başı",
        "end_month": "YYYY-MM, opsiyonel pencere sonu",
    },
    "change_detection": {
        "column": "aktif tablodaki tek bir sayısal sütun adı",
        "transform": "dönüşüm türü",
        "penalty": "PELT ceza parametresi",
        "min_segment_months": "asgari rejim uzunluğu (ay)",
        "start_month": "YYYY-MM, opsiyonel pencere başı",
        "end_month": "YYYY-MM, opsiyonel pencere sonu",
    },
    "causality": {
        "cause_column": "sebep olduğu düşünülen sütun",
        "effect_column": "etkilendiği düşünülen sütun",
        "hypothesis_tr": "kısa Türkçe hipotez cümlesi",
        "claim_level": "hüküm etiketi düzeyi; yalnız hüküm etiketini seçer",
        "max_lag": "en fazla gecikme ayı (1-12)",
        "transform": "dönüşüm türü",
        "start_month": "YYYY-MM, opsiyonel pencere başı",
        "end_month": "YYYY-MM, opsiyonel pencere sonu",
    },
}


def _extract_property_metadata(prop_schema: dict[str, Any]) -> tuple[list[Any] | None, Any | None, str | None]:
    """Extract enum values, default value, and type name from property schema."""
    enums = prop_schema.get("enum")
    if not enums and "anyOf" in prop_schema:
        for branch in prop_schema["anyOf"]:
            if "enum" in branch:
                enums = branch["enum"]
                break
    default = prop_schema.get("default")
    type_name = prop_schema.get("type")
    if not type_name and "anyOf" in prop_schema:
        types = [b.get("type") for b in prop_schema["anyOf"] if b.get("type") and b.get("type") != "null"]
        if types:
            type_name = types[0]
    return enums, default, type_name


def _format_property_description(
    field_name: str,
    base_desc: str,
    enums: list[Any] | None,
    default: Any | None,
    is_required: bool,
) -> str:
    """Format programmatic property description with enums, defaults, and requirements."""
    parts: list[str] = []
    if enums:
        parts.append(" | ".join(str(e) for e in enums))
    if base_desc:
        parts.append(base_desc)
    elif not parts:
        parts.append(field_name)

    annotations: list[str] = []
    if is_required:
        annotations.append("zorunlu")
    if default is not None:
        annotations.append(f"varsayılan {default}")

    prefix = "; ".join(parts)
    if annotations:
        return f"{prefix} ({', '.join(annotations)})"
    return prefix


def _build_action_menu() -> dict[str, dict[str, object]]:
    menu: dict[str, dict[str, object]] = {}
    for action_name, capability in TOOL_CAPABILITIES.items():
        schema = capability.params_model.model_json_schema()
        properties: dict[str, Any] = schema.get("properties", {})
        required_fields = set(schema.get("required", ()))
        base_descriptions = _FIELD_DESCRIPTIONS_TR.get(action_name, {})

        fields: dict[str, str] = {}
        for prop_name, prop_schema in properties.items():
            enums, default, _type_name = _extract_property_metadata(prop_schema)
            base_desc = base_descriptions.get(prop_name, "")
            is_req = prop_name in required_fields
            fields[prop_name] = _format_property_description(
                prop_name, base_desc, enums, default, is_req
            )

        menu[action_name] = {
            "aciklama": capability.description_tr,
            # The envelope, stated per tool. `alanlar` lists what goes *inside*
            # `arguments`; on its own that reads as a flat action whose fields
            # are these, which is exactly what MIA produced -- a `compute` call
            # with no `planned_step_id` and no `satisfies`, refused by
            # `ToolAgentAction` before any tool ran. Measured live on Q1
            # (2026-09-20): twice in a row after a plan revision, which ended
            # the run. The menu now says the envelope out loud rather than
            # leaving it to the JSON schema further down the prompt.
            "zarf_alanlari": {
                "action": f"\"{action_name}\"",
                "planned_step_id": (
                    "current_plan içindeki, şimdi çalıştırdığın adımın id'si (zorunlu)"
                ),
                "satisfies": (
                    "o adımın satisfies listesiyle birebir aynı teslim id listesi (zorunlu)"
                ),
                "arguments": "aşağıdaki 'alanlar' anahtarlarından oluşan nesne (zorunlu)",
                "thought_tr": "neden bu adım (zorunlu)",
                "goal_tr": "bu adımdan ne bekliyorsun (zorunlu)",
            },
            "alanlar": fields,
        }

    # Control actions
    menu["plan"] = {
        "aciklama": "Soruyu yanıtlamak için gereken teslimler ve adımlardan oluşan tipli bir analiz planı bildirir.",
        "alanlar": {
            "question_summary_tr": "sorunun Türkçe özeti (zorunlu)",
            "deliverables": "teslim listesi (DeliverableSpec) (zorunlu)",
            "steps": "planlanan adımlar listesi (PlannedStep) (zorunlu)",
        },
    }
    menu["revise_plan"] = {
        "aciklama": "Veri veya araç kısıtı durumunda mevcut planı günceller.",
        "alanlar": {
            "reason_code": "tool_refused | data_shape_discovered | data_limitation | source_required | verification_failed (zorunlu)",
            "plan": "güncellenmiş analiz planı (zorunlu)",
        },
    }
    menu["answer"] = {
        "aciklama": (
            "Soruyu cevaplamaya yetecek doğrulanmış adım(lar) tamamlandığında seç. "
            "Kendi metnini yazmazsın; cevap, tamamlanan adımların doğrulanmış "
            "cümlelerinden kurulur."
        ),
        "alanlar": {},
    }
    menu["stop"] = {
        "aciklama": "Soru kayıtlı veri veya araçlarla cevaplanamıyorsa nedeniyle birlikte dur.",
        "alanlar": {
            "reason_code": "no_matching_data | missing_context | unsupported_question (zorunlu)",
        },
    }
    menu["reply"] = {
        "aciklama": (
            "Mesaj veri/analiz sorusu değilse (kimlik, yetenekler, hal hatır, "
            "alan dışı genel soru) yalnız ilk turda seç; plan kurulmaz."
        ),
        "alanlar": {
            "intent": "identity | capabilities | smalltalk | off_topic (zorunlu)",
            "reply_tr": "en çok 3 cümlelik Türkçe cevap; rakam, sayı veya tarih içermez (zorunlu)",
        },
    }
    return menu


def _compute_output_column_rules_tr() -> dict[str, str]:
    """What `compute` will actually name the column it adds.

    Read off the operators themselves rather than restated by hand, so this can
    never drift from `derived_name`. The model needs it because a plan declares
    the column *before* the step runs: a `column`/`flag` deliverable is only
    counted verified when its `acceptance.output_column` equals the name the
    step produced (`completion.py`). Measured live on Q1 (2026-09-20): a
    revision swapped `pct_change` for `delta` in the step but left the
    deliverable naming `..._pct_change`, and a run whose every step succeeded
    still finished `data_limitation`.
    """

    sample = "<column>"
    return {
        "delta": operator_base.derived_name(sample, delta_operator.SUFFIX),
        "pct_change": operator_base.derived_name(sample, pct_change_operator.SUFFIX),
        "ratio": operator_base.derived_name(
            "<column>", ratio_operator.suffix_for("<other_column>")
        ),
        # Both of these put the base period in the name with its dash turned
        # into an underscore, so they are shown with a real period rather than
        # a placeholder that would hide the substitution.
        "rebase_index": operator_base.derived_name(
            sample, rebase_index_operator.suffix_for("2021-01")
        )
        + " (base_period 2021-01 için)",
        "deflate": operator_base.derived_name(
            sample, deflate_operator.suffix_for("2021-01")
        )
        + " (base_period 2021-01 için)",
        "conditional_flag": "verdiğin output_column değerinin aynısı",
    }


def _compute_operation_arguments_tr() -> dict[str, dict[str, object]]:
    """Exact argument subset for every operation in the flat compute model.

    The Pydantic model intentionally exposes one flat field set, but a planner
    must not infer from that shape that every field belongs to every operation.
    These lists come from the validator's own constants, so prompt and runtime
    cannot disagree about which fields are required, optional, or forbidden.
    """

    operation_fields = {
        field
        for fields in (
            *OPERATION_REQUIRED_FIELDS.values(),
            *OPERATION_OPTIONAL_FIELDS.values(),
        )
        for field in fields
    }
    contracts: dict[str, dict[str, object]] = {}
    for operation, required in OPERATION_REQUIRED_FIELDS.items():
        optional = OPERATION_OPTIONAL_FIELDS[operation]
        allowed = set(required) | set(optional)
        contracts[operation] = {
            "zorunlu": ["operation", *required],
            "opsiyonel": list(optional),
            "gonderme": sorted(operation_fields - allowed),
        }
    return contracts


def _compute_measure_type_rules_tr() -> dict[str, str]:
    """Which measure types each `compute` operator accepts.

    Read off `analytics/operators/measures.py`'s own frozensets, so the menu
    cannot promise something the operator refuses. Without this the model had
    to discover the rule by being refused: measured live on Q1 (2026-09-20),
    every single run opened by applying `pct_change` to a rate column, took
    `measure_type_unsupported`, and spent a plan revision and ~90 s arriving at
    `delta` -- the same detour, every time, over a rule that is a constant.
    """

    def names(accepted) -> str:
        return ", ".join(sorted(measure.value for measure in accepted))

    return {
        "delta": names(operator_measures._DELTA_ACCEPTS),
        "pct_change": names(operator_measures._LEVEL_ONLY),
        "rebase_index": names(operator_measures._LEVEL_ONLY),
        "ratio": (
            f"{names(operator_measures._RATIO_ACCEPTS)}; pay ve payda aynı ölçü "
            "tipinde ve aynı birimde olmalı"
        ),
        # `deflate` takes the level types minus INDEX for its own column, and
        # its `other_column` must be an INDEX (the price series).
        "deflate": (
            f"{names(operator_measures._LEVEL_ONLY - {MeasureType.INDEX})}; "
            f"other_column {MeasureType.INDEX.value} olmalı"
        ),
        "conditional_flag": (
            "kolon başına değil; predicate'teki her karşılaştırma kendi kuralına "
            "tabidir, bkz. actions.compute.karsilastirma_kurallari"
        ),
    }


def _compute_comparison_rules_tr() -> dict[str, str]:
    """The rules `conditional_flag` enforces on every comparison in its
    predicate AST. Read off `measures.compare_columns`/`compare_literal` and
    `compute.reject_self_referential_comparisons`, so this cannot promise
    anything looser than what the operator actually checks.

    Measured live on Q1 (2026-09-20): a predicate compared a rate column to
    its own delta column (`evds_housing_loan_rate < evds_housing_loan_rate_delta`)
    instead of comparing the delta to a literal zero. Every row evaluated to
    `False`; the answer reported that no month qualified when four actually
    did, and nothing refused the call because the comparison was syntactically
    valid. These three rules are what closes that gap.
    """

    return {
        "sutun_sutun": (
            "iki sütun karşılaştırılıyorsa ikisinin ölçü tipi (measure_type) "
            "VE birimi (unit) aynı olmalı; örneğin bir oranı kendi yüzde puan "
            "cinsinden değişimiyle ya da bir stok sütununu bir yüzde "
            "sütunuyla karşılaştırma."
        ),
        "sutun_literal": (
            "boolean (flag) bir sütun yalnız true/false ile; sayısal bir "
            "sütun yalnız sayısal bir literal ile karşılaştırılabilir. Bir "
            "sütun adını literal (string) olarak yazma."
        ),
        "kendi_kaynagi_veya_turevi": (
            "bir sütunu, kendisinden türetilmiş (delta/pct_change/vb.) bir "
            "sütunla ya da türediği kaynak sütunla karşılaştırma; "
            "'faiz düştü' gibi bir koşul için delta sütununu 0 gibi bir "
            "literal ile karşılaştır, kaynak sütunla değil."
        ),
    }


ACTIONS_TR: dict[str, dict[str, object]] = _build_action_menu()
ACTIONS_TR["compute"]["operasyon_argumanlari"] = _compute_operation_arguments_tr()
ACTIONS_TR["compute"]["uretilen_sutun_adi"] = _compute_output_column_rules_tr()
ACTIONS_TR["compute"]["kabul_edilen_olcu_tipleri"] = _compute_measure_type_rules_tr()
ACTIONS_TR["compute"]["karsilastirma_kurallari"] = _compute_comparison_rules_tr()


def ready_series_catalogue(repo_root: Path) -> tuple[dict[str, object], ...]:
    """The `status == ready` slice of the catalog, projected to what a planner
    needs to name a series: id, human name, unit, measure type, coverage.

    `olcu_tipi` is here because it decides which `compute` operators a column
    will accept (`ACTIONS_TR["compute"]["kabul_edilen_olcu_tipleri"]`). Naming
    the unit but not the measure told the model a rate was "percent" and left
    it to find out by refusal that a percent is not a level.
    """
    catalog: tuple[SeriesMeta, ...] = load_catalog(repo_root)
    return tuple(
        {
            "id": series.series_id,
            "ad": series.name_tr,
            "birim": series.unit,
            "olcu_tipi": series.measure_type.value,
            "kaynak_kumulasyon": series.cumulation.value,
            "analitik_deger": (
                "donemsel_value"
                if series.cumulation.value != "none"
                else "kaynakla_ayni"
            ),
            "kapsam": f"{series.coverage_start or '?'}..{series.coverage_end or '?'}",
        }
        for series in catalog
        if series.status == CatalogStatus.READY
    )
