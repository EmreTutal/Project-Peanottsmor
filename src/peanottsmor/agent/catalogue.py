"""The model-facing menu: action descriptions derived from the tool registry,
and the ready slice of the series catalog.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, get_args

from ..analytics.operators import base as operator_base
from ..analytics.operators import measures as operator_measures
from ..analytics.operators import deflate as deflate_operator
from ..analytics.operators import delta as delta_operator
from ..analytics.operators import pct_change as pct_change_operator
from ..analytics.operators import ratio as ratio_operator
from ..analytics.operators import rebase_index as rebase_index_operator
from ..analytics.compute import OPERATION_OPTIONAL_FIELDS, OPERATION_REQUIRED_FIELDS
from ..catalog import load_catalog
from ..contracts import CatalogStatus, MeasureType, SeriesMeta
from .contracts import (
    AnswerAgentAction,
    DeliverableKind,
    PlanAgentAction,
    RevisePlanAgentAction,
    StopAgentAction,
)
from ..tools.registry import TOOL_REGISTRY

_FIELD_DESCRIPTIONS_TR: dict[str, dict[str, str]] = {
    "lakehouse": {
        "series_ids": (
            "catalog search sonucundaki exact id ya da gösterilen adaylardan "
            "seçilmiş kayıtlı seri id listesi (en az 1)"
        ),
        "selection_reason_tr": (
            "exact olmayan bir aday seçildiyse tek cümlelik Türkçe neden, rakamsız; "
            "cevaba girmez, iz kaydına yazılır"
        ),
        "queries": "geriye uyumluluk için doğal dil sorguları; yeni planlarda önce catalog search kullan",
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
        "frequency": (
            "kaynak sütunun doğal sıklığı: monthly (varsayılan; dönem YYYY-AA ya da "
            "Yıl|Ay) | weekly | daily (dönem tam tarih: YYYY-AA-GG veya GG.AA.YYYY)"
        ),
    },
    "compute": {
        "operation": "uygulanacak analitik operatör; tek işlemde zorunlu, operations kullanıyorsan gönderme",
        "column": "ana sütun adı (oranda pay, deflate'te nominal seri); conditional_flag hariç zorunlu",
        "other_column": "yalnız ratio (payda) ve deflate (fiyat endeksi) için; diğerlerinde null",
        "base_period": "yalnız rebase_index ve deflate için YYYY-MM; diğerlerinde null",
        "output_column": "yalnız conditional_flag için üretilecek boolean sütunun adı",
        "predicate": "yalnız conditional_flag için tipli koşul AST",
        "null_policy": (
            "yalnız conditional_flag için eksik değer politikası; diğer "
            "operasyonlarda alanı gönderme"
        ),
        "operations": (
            "opsiyonel; birbirine bağlı 2-4 türetmeyi TEK adımda sırayla yapmak için liste. "
            "Her öğe operasyon_argumanlari kurallarına uyan düz bir nesnedir "
            "(operation, column, ...). Sonraki öğe, önceki öğenin ürettiği sütunu "
            "uretilen_sutun_adi kuralındaki adıyla kullanabilir. Bunu gönderiyorsan "
            "dıştaki operation/column alanlarını gönderme. Biri reddedilirse hiçbiri uygulanmaz."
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
    "catalog": {
        "operation": "search | describe (zorunlu)",
        "query": (
            "yalnız search için aranan ekonomik kavramı, kapsamı ve gerekiyorsa "
            "banka grubunu açıkça belirten doğal dil sorgusu"
        ),
        "alternatives": (
            "yalnız search için en çok 2 ek ifade: aynı kavramın eşanlamı ya da "
            "katalogdaki resmi terimi (ör. 'enflasyon' için 'tüketici fiyat endeksi'); "
            "query ile birlikte aranır"
        ),
        "limit": "yalnız search için en fazla aday sayısı (1-10); varsayılan 3",
        "series_ids": "yalnız describe için tam açıklaması istenen seri id listesi",
        "start_month": "yalnız search için opsiyonel kapsam başlangıcı YYYY-MM; end_month ile birlikte",
        "end_month": "yalnız search için opsiyonel kapsam sonu YYYY-MM; start_month ile birlikte",
        "source": "yalnız search için opsiyonel kaynak filtresi: bddk | evds",
        "frequency": "yalnız search için opsiyonel frekans filtresi",
        "datagroup": "yalnız search için opsiyonel EVDS veri grubu kodu filtresi",
        "status": "yalnız search için opsiyonel katalog durum filtresi; kullanım izni değildir",
    },
    "sql": {
        "inputs": (
            "önceki bir adımın gözleminde gösterilen table_ref listesi "
            "(örn. t1, t2); en fazla 8 ref"
        ),
        "query": (
            "tek bir SELECT (veya WITH ... SELECT) sorgusu; DuckDB lehçesi; "
            "yalnız inputs'taki ref'leri ve sorgudaki CTE adlarını okur"
        ),
        "preserve_current_table": (
            "true ise sonuç yeni çalışma tablosu olur ve aktif tablonun tüm "
            "satır/sütunlarını korumalıdır; false ise (varsayılan) sonuç tek "
            "seferlik özet/sayımdır ve aktif tablo değişmez"
        ),
        "subset_current_table": (
            "true ise sonuç aktif tablonun daraltılmış hali olarak yeni çalışma "
            "tablosu olur: bazı sütunları çıkar (period kalır) ya da satırları "
            "filtrele; yeni sütun ekleyemez, değer değiştiremez. "
            "preserve_current_table ile birlikte verilmez"
        ),
    },
    "document": {
        "operation": "inspect | extract | excerpt (zorunlu)",
        "input_ref": "önceki web_url veya upload gözlemindeki document_ref (örn. doc1)",
        "query": "yalnız inspect için isteğe bağlı arama ifadesi",
        "section": "inspect için text | tables | links (varsayılan text)",
        "cursor": "inspect sonucundaki next_cursor; devam için isteğe bağlı",
        "target": "extract için istenen alanların kısa açıklaması (zorunlu)",
        "table_id": "inspect tables sonucundaki tableN; extract için isteğe bağlı",
        "pages": "extract için en fazla 5 sayfa numarası",
        "locale": "sayı biçimi açıkça biliniyorsa tr_TR | en_US",
        "passage_refs": "excerpt için inspect sonucundaki passage ref listesi",
    },
    "correlation": {
        "input_ref": "önceki gözlemde gösterilmiş table_ref (örn. t1)",
        "x": "ilk sayısal sütun adı",
        "y": "ikinci sayısal sütun adı",
        "method": "pearson | spearman (varsayılan pearson)",
    },
    "describe": {
        "input_ref": "önceki gözlemde gösterilmiş table_ref (örn. t1)",
        "column": "özetlenecek tek sayısal sütun adı",
        "start_month": "YYYY-MM, opsiyonel pencere başı; yalnız dönem sütunu olan tabloda",
        "end_month": "YYYY-MM, opsiyonel pencere sonu; yalnız dönem sütunu olan tabloda",
    },
    "visualize": {
        "input_ref": "önceki gözlemde gösterilmiş table_ref (örn. t1)",
        "kind": "line | bar | scatter",
        "x": "x ekseni için mevcut sütun adı",
        "y": (
            "çizilecek sayısal sütun adı ya da en çok 6 sütunluk liste; her sütun "
            "ayrı seri olur"
        ),
        "right_y": (
            "isteğe bağlı: sağ eksende çizilecek y sütunları; verilmezse birimlere "
            "göre (ör. yüzde sağda, endeks solda) otomatik ayrılır; iki eksen en "
            "çok iki farklı birim taşır"
        ),
        "group": "isteğe bağlı mevcut gruplama sütunu; yalnız tek y sütunuyla",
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


def _references_nested_type(schema: dict[str, Any]) -> bool:
    return '"$ref"' in json.dumps(schema)


def _schema_type_tr(schema: dict[str, Any]) -> str:
    """A compact type expression for one JSON-schema node."""

    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    if "const" in schema:
        return json.dumps(schema["const"], ensure_ascii=False)
    if "enum" in schema:
        return "|".join(str(value) for value in schema["enum"])
    branches = schema.get("oneOf") or schema.get("anyOf")
    if branches:
        return " | ".join(
            _schema_type_tr(branch) for branch in branches if branch.get("type") != "null"
        )
    if schema.get("type") == "array":
        return f"[{_schema_type_tr(schema.get('items', {}))}, ...]"
    return str(schema.get("type", "any"))


def _nested_types_tr(schema: dict[str, Any]) -> dict[str, str]:
    """Every nested type a tool's arguments reference, rendered from `$defs`.

    A field typed as a nested model (a predicate tree, an operand) is
    otherwise shown to the planner only by its prose description, which left
    it guessing the shape: measured live, `conditional_flag` predicates came
    back without their `kind` discriminator and with `<` instead of `lt`.
    A `const` field (a discriminator) is always shown as required, since the
    union cannot be resolved without it; other optional fields end in `?`.
    """

    rendered: dict[str, str] = {}
    for name, definition in schema.get("$defs", {}).items():
        if "enum" in definition:
            rendered[name] = _schema_type_tr(definition)
            continue
        required = set(definition.get("required", ()))
        parts = []
        for field, field_schema in definition.get("properties", {}).items():
            optional = field not in required and "const" not in field_schema
            parts.append(f"{field}{'?' if optional else ''}: {_schema_type_tr(field_schema)}")
        rendered[name] = "{" + ", ".join(parts) + "}"
    return rendered


#: The four control actions, mapped to the model whose own field set
#: `_control_action_fields_tr` renders -- the same models
#: `agent/contracts.py`'s `_normalise_control_envelope` and
#: `_CONTROL_ACTION_MODELS` (there) target, kept as one dict here rather
#: than re-imported so this module does not need a second name for the
#: same mapping; a test pins the two never drifting apart.
_CONTROL_ACTION_MODELS: dict[str, type[Any]] = {
    "plan": PlanAgentAction,
    "revise_plan": RevisePlanAgentAction,
    "answer": AnswerAgentAction,
    "stop": StopAgentAction,
}

#: Prose for the one or two fields a control action's own model carries
#: beyond `action`/`thought_tr`/`goal_tr` (every control action shares
#: those three from `_BaseAction`). `plan`'s own `plan: AnalysisPlan` field
#: is intentionally not described further here -- its shape is what
#: `menu["plan"]["alanlar"]`/`["tipler"]` already document in full.
_CONTROL_FIELD_DESCRIPTIONS_TR: dict[str, dict[str, str]] = {
    "plan": {
        "plan": "teslimler ve adımlardan oluşan tipli analiz planı",
    },
    "revise_plan": {
        "reason_code": "bu revizyonun nedeni",
        "plan": "güncellenmiş, tipli analiz planı",
    },
    "stop": {
        "reason_code": "sorunun cevaplanamama nedeni",
    },
}


def _control_action_fields_tr(
    action_name: str, model: type[Any]
) -> dict[str, str]:
    """A control action's own top-level fields, rendered the same way a
    tool's `zarf_alanlari` is -- required/default/enum included, read off
    the real pydantic model instead of hand-typed and left to drift from it
    (measured live: the menu's hand-typed `plan` kind list once lacked
    `chart`/`report`, and its `revise_plan` shape could not be recovered
    when a model nested `reason_code`/`plan` under `arguments`, because
    nothing here described `reason_code` as a top-level field at all)."""

    schema = model.model_json_schema()
    properties: dict[str, Any] = schema.get("properties", {})
    required_fields = set(schema.get("required", ()))
    base_descriptions = {
        "action": f"her zaman \"{action_name}\"",
        "thought_tr": "bu aksiyonu neden seçtiğin",
        "goal_tr": "bu aksiyondan ne beklediğin",
        **_CONTROL_FIELD_DESCRIPTIONS_TR.get(action_name, {}),
    }
    fields: dict[str, str] = {}
    for prop_name, prop_schema in properties.items():
        enums, default, _type_name = _extract_property_metadata(prop_schema)
        base_desc = base_descriptions.get(prop_name, "")
        is_req = prop_name in required_fields
        fields[prop_name] = _format_property_description(
            prop_name, base_desc, enums, default, is_req
        )
        if not enums and _references_nested_type(prop_schema):
            fields[prop_name] += f"; tip: {_schema_type_tr(prop_schema)}"
    return fields


def _build_action_menu() -> dict[str, dict[str, object]]:
    menu: dict[str, dict[str, object]] = {}
    for action_name, capability in TOOL_REGISTRY.items():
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
            if not enums and _references_nested_type(prop_schema):
                fields[prop_name] += f"; tip: {_schema_type_tr(prop_schema)}"

        menu[action_name] = {
            "aciklama": capability.description_tr,
            # The envelope, stated per tool. `alanlar` lists what goes *inside*
            # `arguments`; on its own that reads as a flat action whose fields
            # are these, which is exactly what MIA produced -- a `compute` call
            # with no `planned_step_id` and no `outputs_for`, refused by
            # `ToolAgentAction` before any tool ran. Measured live on Q1
            # (2026-09-20): twice in a row after a plan revision, which ended
            # the run. The menu now says the envelope out loud rather than
            # leaving it to the JSON schema further down the prompt.
            "zarf_alanlari": {
                "action": f"\"{action_name}\"",
                "planned_step_id": (
                    "current_plan içindeki, şimdi çalıştırdığın adımın id'si (zorunlu)"
                ),
                "outputs_for": (
                    "o adımın outputs_for listesiyle birebir aynı teslim id listesi; "
                    "adım bir keşif/hazırlık adımıysa boş liste de geçerlidir (zorunlu alan, boş olabilir)"
                ),
                "arguments": "aşağıdaki 'alanlar' anahtarlarından oluşan nesne (zorunlu)",
                "thought_tr": "neden bu adım (zorunlu)",
                "goal_tr": "bu adımdan ne bekliyorsun (zorunlu)",
            },
            "alanlar": fields,
            # What this tool's call can be bound to. Read off the registry,
            # not restated by hand: `plan_validation.py` already refuses a
            # step whose `outputs_for` names a deliverable of a kind this
            # tool cannot produce (e.g. `compute` -> `summary`, `web_search`
            # -> anything but `evidence`) -- measured live, the model kept
            # discovering that rule by refusal (`plan_invalid`) instead of
            # being told it up front, in 4 of 7 `plan_invalid` cases in one
            # T03 batch, all on the plan's very first turn.
            "uretebilecegi_teslim_turleri": sorted(capability.produces),
        }
        nested_types = _nested_types_tr(schema)
        if nested_types:
            menu[action_name]["tipler"] = nested_types

    #: The reverse of each tool's `uretebilecegi_teslim_turleri`: which tools
    #: can satisfy a deliverable of a given kind. Same registry data, shown
    #: from the other direction only under `plan`, where a first-time author
    #: is choosing a tool *for* a kind rather than checking one tool's reach.
    kind_producers: dict[str, list[str]] = {kind: [] for kind in get_args(DeliverableKind)}
    for action_name, capability in TOOL_REGISTRY.items():
        for kind in capability.produces:
            kind_producers.setdefault(kind, []).append(action_name)
    for producers in kind_producers.values():
        producers.sort()

    # Control actions
    menu["plan"] = {
        "aciklama": "Soruyu yanıtlamak için gereken teslimler ve adımlardan oluşan tipli bir analiz planı bildirir.",
        "alanlar": {
            "question_summary_tr": "sorunun Türkçe özeti (zorunlu)",
            "deliverables": (
                "en çok 6 teslim; her biri id, description_tr, required, "
                f"kind={'|'.join(get_args(DeliverableKind))} (zorunlu)"
            ),
            "steps": (
                "en çok 8 planlanan adım; her biri id, tool, purpose_tr, "
                "outputs_for (boş olabilir) (zorunlu)"
            ),
        },
        "teslim_turu_ureticileri": kind_producers,
    }
    menu["revise_plan"] = {
        "aciklama": (
            "Veri veya araç kısıtı durumunda mevcut planı günceller. "
            "Yürürlükteki planla birebir aynı bir plan gönderemezsin -- bir şey "
            "gerçekten değişmeyecekse revise_plan değil, planın açık bir adımını "
            "çalıştır. Henüz doğrulanmamış zorunlu bir teslimi silemez, "
            "required=False yapamaz ya da tamamlanmış bir adıma sonradan "
            "bağlayamazsın; kind'ını da değiştiremezsin."
        ),
    }
    menu["answer"] = {
        "aciklama": (
            "Soruyu cevaplamaya yetecek doğrulanmış adım(lar) tamamlandığında seç. "
            "Kendi metnini yazmazsın; cevap, tamamlanan adımların doğrulanmış "
            "cümlelerinden kurulur."
        ),
    }
    menu["stop"] = {
        "aciklama": "Soru kayıtlı veri veya araçlarla cevaplanamıyorsa nedeniyle birlikte dur.",
    }
    menu["reply"] = {
        "aciklama": (
            "Mesaj veri/analiz sorusu değilse (kimlik, yetenekler, hal hatır, "
            "alan dışı genel soru) yalnız ilk turda seç; plan kurulmaz."
        ),
        "ust_duzey_alanlar": {
            "intent": "identity | capabilities | smalltalk | off_topic (zorunlu)",
            "reply_tr": "en çok 3 cümlelik Türkçe cevap; rakam, sayı veya tarih içermez (zorunlu)",
        },
        "zarf_yok": (
            "bu aksiyonda arguments alanı yoktur; ust_duzey_alanlar'daki her "
            "alan doğrudan aksiyon nesnesinin kökünde yer alır"
        ),
    }

    # These carry no `arguments` field at all -- their own fields sit at the
    # action object's top level (`_BaseAction`, `extra="forbid"`). Stated
    # under `ust_duzey_alanlar`, never `alanlar` (the tool-action key the
    # menu itself defines as "goes inside `arguments`", `zarf_alanlari`
    # above), so nothing here invites the mistake `_normalise_control_envelope`
    # (`agent/contracts.py`) exists to repair:
    # `{"action":"stop","arguments":{"reason_code":...}}`.
    for action_name, action_model in _CONTROL_ACTION_MODELS.items():
        menu[action_name]["ust_duzey_alanlar"] = _control_action_fields_tr(
            action_name, action_model
        )
        menu[action_name]["zarf_yok"] = (
            "bu aksiyonda arguments alanı yoktur; ust_duzey_alanlar'daki her "
            "alan doğrudan aksiyon nesnesinin kökünde yer alır"
        )
        nested_types = _nested_types_tr(action_model.model_json_schema())
        if nested_types:
            menu[action_name].setdefault("tipler", nested_types)
    return menu


def _compute_output_column_rules_tr() -> dict[str, str]:
    """What `compute` will actually name the column it adds.

    Read off the operators themselves rather than restated by hand, so this
    can never drift from `derived_name`. This is purely informational: a
    `table` deliverable extended by `compute` is verified from the step's own
    real output (`deliverables.py`), never from a name the model promised in
    the plan, so a revision that swaps operators no longer has an acceptance
    field to keep in sync.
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
    """The usable catalog slice, projected to what a planner needs to name a
    series: id, human name, unit, measure type, status, and coverage.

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
            "kullanim_durumu": series.status.value,
            "kaynak_kumulasyon": series.cumulation.value,
            "analitik_deger": (
                "donemsel_value"
                if series.cumulation.value != "none"
                else "kaynakla_ayni"
            ),
            "kapsam": f"{series.coverage_start or '?'}..{series.coverage_end or '?'}",
        }
        for series in catalog
        if series.status.usable
    )
