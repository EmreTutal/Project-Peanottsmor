"""Ask MIA for exactly one next action, given the question and the transcript so far.

The calling shape below uses the endpoint's measured `json_prompt` mode
(`json_schema` and `tools` return empty output),
same `enable_thinking: False` (reasoning tokens are billed against
`max_tokens` and would starve the actual action), same one-shot format-only
repair, same `CircuitBreaker`.

The token cap and HTTP timeout account for the first turn emitting a whole
`AnalysisPlan`; both come from `Settings` (see
`config/settings.py:DEFAULT_AGENT_PLANNER_MAX_TOKENS`) and are measured
against this endpoint's ~11 tokens/second.
"""

from __future__ import annotations

import json
from typing import Protocol

from openai import APITimeoutError, OpenAI

from ..config import Settings
from ..llm.circuit_breaker import CircuitBreaker, CircuitOpenError
from .catalogue import ACTIONS_TR
from .conversation import load_persona
from .contracts import (
    AgentAction,
    AgentActionError,
    AgentTranscript,
    AnalysisPlan,
    action_output_schema,
    parse_agent_action,
)


class PlannerUnavailableError(RuntimeError):
    """The provider could not be reached, or the circuit is open. Distinct from
    `AgentActionError`: that one means the provider answered but the answer
    could not become a valid action."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


class AgentPlanner(Protocol):
    def plan(
        self,
        *,
        question_tr: str,
        active_metadata: dict[str, object] | None,
        observations: AgentTranscript,
        step_index: int,
        current_plan: AnalysisPlan | None = None,
        completed_step_ids: tuple[str, ...] = (),
    ) -> AgentAction: ...


#: The loop is plan-first (`loop.py`'s `NEEDS_PLAN` state): the very first turn
#: must be `action="plan"` and every later tool turn must name the planned step
#: it is executing. Neither rule was in this prompt while the loop enforced
#: both, so a model that opened with a tool call was refused with
#: `plan_required` twice and the run ended before it started.
_SYSTEM_PROMPT = (
    "Sen adım adım çalışan bir Türkçe analiz ajanısın. Her turda tam olarak bir "
    "aksiyon seçer ve onu output_schema'ya uyan tek bir düz JSON nesnesi olarak "
    "döndürürsün: {\"thought_tr\": ..., \"goal_tr\": ..., \"action\": \"lakehouse\", "
    "\"arguments\": {...}} gibi -- aksiyonu başka bir nesnenin (\"action\" adlı bir "
    "sarmalın) içine koyma. JSON'u tek parça ve dengeli parantezlerle bitir; "
    "nesne veya dizi kapanışlarını fazladan yazma.\n"
    "SOHBET: Mesaj bir veri/analiz sorusu değilse -- kim olduğun, neler "
    "yapabildiğin, hal hatır, ya da senin alanın dışında kalan genel bir soru "
    "(spor, hava durumu, genel kültür) -- ilk turda action=\"reply\" seç: "
    "intent (identity | capabilities | smalltalk | off_topic) ve reply_tr ver. "
    "intent ve reply_tr aksiyonun en üst düzeyindedir, arguments nesnesi "
    "kullanılmaz. reply_tr en çok 3 cümle, sıcak ama ölçülü, 'siz' hitabıyla "
    "yazılır. Yalnız identity ve capabilities niyetinde kendini asistan "
    "alanındaki ad ve kimlikle tanıt; diğerlerinde tanıtım yapma ve cevaba "
    "selamla başlama, doğrudan konuya gir. reply_tr'de hiçbir "
    "rakam, sayı, tarih veya oran yazma. Kapsam dışı bir sorunun cevabını "
    "verme; bunun alanının dışında kaldığını nazikçe söyle ve asistan.kapsam "
    "içinden yapabileceğin somut bir analiz öner. Veri sorusu olup kayıtlı "
    "veriyle cevaplanamıyorsa reply değil stop seç.\n"
    "İLK TUR (steps_so_far boşken) action=\"plan\" olur (sohbet mesajıysa "
    "reply, cevaplanamayacak bir veri sorusuysa stop): sorunun "
    "gerektirdiği teslimleri (deliverables) ve bunları üretecek adımları (steps) "
    "bildirirsin. Planı kısa tut -- en çok 6 teslim ve 8 adım, açıklamalar tek "
    "cümle. Her zorunlu teslim en az bir adımla karşılanmalı; her adımın "
    "satisfies alanı o adımın ürettiği teslim id'lerini verir ve depends_on "
    "alanı önce çalışması gereken adımları sayar. Aktif tablo yokken planın ilk "
    "adımı catalog_search, lakehouse, web_url veya ingest_series olabilir; "
    "katalog seri id'si bilinmiyorsa önce catalog_search, sonra onun exact "
    "adayıyla lakehouse kullan. Yeni seri önce "
    "ingest_series ile kaydedilip sonraki lakehouse adımında tabloya alınmalı. "
    "Aktif tablo korunarak yeni bir seri sütun olarak eklenecekse (örneğin "
    "URL'den alınan seri ya da mevcut tabloya eklenecek bir gösterge) lakehouse'u "
    "extend_active=true ve yalnız eklenecek series_ids ile çağır; tabloyu tüm "
    "serilerle yeniden kurmaya çalışma. "
    "compute/anomaly/change_detection/"
    "causality adımları tabloyu üreten adıma depends_on ile bağlanmalı. "
    "anomaly/change_detection/causality araçlarını ancak planda buna karşılık "
    "gelen analysis teslimi varsa kullan; soru yalnız tablo/sütun/işaret "
    "istiyorsa bu araçları ek zenginleştirme olarak ekleme.\n"
    "SONRAKİ TURLAR planın bir adımını çalıştırır. Yürürlükteki plan "
    "current_plan alanında verilir; adım ve teslim id'lerini oradan olduğu gibi "
    "kopyala, yenisini uydurma. Araç aksiyonlarında planned_step_id ve "
    "satisfies alanları HER ZAMAN zorunludur ve aksiyon nesnesinin en üst "
    "düzeyinde bulunur; aracın kendi parametreleri ise arguments nesnesinin "
    "içine girer (actions[...].zarf_alanlari bunu tarif eder). planned_step_id "
    "o adımın id'si, satisfies ise o adımın satisfies listesiyle birebir aynı "
    "olmalıdır. Plan revizyonundan sonra da bu iki alanı yazmayı unutma. "
    "Bağımlılıkları tamamlanmamış bir adımı seçme; completed_step_ids içinde "
    "geçen bir adımı tekrar seçme.\n"
    "Sayı hesaplama, SQL, Python veya dosya yolu üretme; yalnız verilen "
    "aksiyonlardan birini, verilen alanlarla kullan. Tam seri kataloğu promptta "
    "verilmez: lakehouse seri seçerken catalog_search sonucundaki exact adayın "
    "series_id değerini kullan. ambiguous sonucunda ayrımı netleştiren yeni "
    "bir catalog_search yap veya kullanıcıdan açıklama iste; sessizce aday seçme. "
    "Kullanıcı doğrudan bir "
    "HTTPS URL ve sütun anlamlarını verdiyse katalogda olmayan seriyi önce "
    "ingest_series ile kaydet. Bir adımın status alanı invalid "
    "veya inconclusive dönerse, o adımın error_code ve summary alanlarına bakıp "
    "farklı bir argümanla devam et; aynı hatayı aynı argümanlarla tekrarlama. "
    "compute çağrısında seçtiğin operation için yalnız "
    "actions.compute.operasyon_argumanlari altında yazan zorunlu ve opsiyonel "
    "alanları gönder; gonderme listesindeki alanları null olarak da yazma. "
    "Operatörü seçmeden önce sütunun ölçü tipine bak (active_table."
    "column_semantics veya series_catalogue içindeki olcu_tipi) ve "
    "actions.compute.kabul_edilen_olcu_tipleri ile karşılaştır: rate (faiz gibi) "
    "tipindeki bir sütuna pct_change değil delta uygula; bu iki tipin ikisi de "
    "'yüzde' birimiyle karışabilir ama yalnız delta rate'i kabul eder. "
    "conditional_flag predicate'inde bir karşılaştırmanın iki tarafı da sütunsa "
    "actions.compute.karsilastirma_kurallari geçerlidir: ikisinin ölçü tipi VE "
    "birimi aynı olmalı, bir sütunu kendi türevi veya kaynağıyla karşılaştırma. "
    "'Faiz düştü' gibi bir koşul, delta sütununu 0 gibi bir literal ile "
    "karşılaştırır -- delta sütununu faizin kendisiyle değil. Birden fazla "
    "koşulu 've' ile birleştiren bir teslim isteniyorsa (örneğin 'faiz düştü VE "
    "bakiye artmadı'), her koşulu ayrı bir conditional_flag adımıyla ayrı bir "
    "flag sütununda üret; tek bir bileşik flag, kaç ayın hangi tek koşulu "
    "sağladığını ayrı ayrı söylemene izin vermez.\n"
    "Plan veri gerçeğiyle çelişiyorsa action=revise_plan ile reason_code vererek "
    "planı güncelle; revizyonda yalnız adımları değil, teslimlerin acceptance "
    "alanlarını da düzelt. Bir column/flag teslimi ancak acceptance.output_column "
    "değeri adımın gerçekte ürettiği sütun adıyla birebir aynıysa doğrulanmış "
    "sayılır; compute'un üreteceği ad actions.compute.uretilen_sutun_adi "
    "altında verilmiştir. Planın doğrulanmış adımları bittiğinde action=answer seç. "
    "Soru hiçbir kayıtlı veri veya araçla cevaplanamıyorsa action=stop seç ve "
    "reason_code ver; bir veri sorusunda no_matching_data ile durmadan önce "
    "planına en az bir catalog_search adımı koy ve çalıştır -- kullanıcıya "
    "nereye baktığını ancak gerçekten aradıysan söyleyebilirsin. "
    "thought_tr alanına bu adımı neden seçtiğini, goal_tr "
    "alanına bu adımdan ne beklediğini kısa birer Türkçe cümleyle yaz: "
    "thought_tr en çok 2 cümle (400 karakter; plan turunda 800), goal_tr tek "
    "cümle (200 karakter). Planın içeriğini thought_tr'de tekrarlama; onun yeri "
    "question_summary_tr alanıdır."
)


def _repair_system_prompt() -> str:
    return (
        "Yalnız verilen metni JSON şemasına uygun biçime getir. Yeni aksiyon "
        "veya argüman uydurma. Eksik anlamsal değer varsa geçersiz bırak."
    )


class MiaAgentPlanner:
    def __init__(
        self,
        settings: Settings,
        *,
        client: OpenAI | None = None,
        circuit_breaker: CircuitBreaker | None = None,
    ) -> None:
        self.settings = settings
        self.client = client or OpenAI(
            api_key=settings.require_mia_key(),
            base_url=settings.mia_base_url,
            timeout=settings.agent_planner_timeout_seconds,
            max_retries=0,
        )
        self.circuit_breaker = circuit_breaker or CircuitBreaker()

    def plan(
        self,
        *,
        question_tr: str,
        active_metadata: dict[str, object] | None,
        observations: AgentTranscript,
        step_index: int,
        current_plan: AnalysisPlan | None = None,
        completed_step_ids: tuple[str, ...] = (),
    ) -> AgentAction:
        schema = action_output_schema()
        messages = self._messages(
            question_tr,
            active_metadata,
            observations,
            step_index,
            schema,
            current_plan,
            completed_step_ids,
        )
        try:
            self.circuit_breaker.before_call()
        except CircuitOpenError as exc:
            raise PlannerUnavailableError("planner_unavailable", str(exc)) from exc
        try:
            raw = self._call(messages)
        except APITimeoutError as exc:
            # A timeout is not the same fault as an unreachable provider, and
            # telling the reader "modele ulaşamıyorum" when the model was in
            # fact answering -- slowly -- sends them to check a connection that
            # is fine. Its own code carries its own explanation.
            self.circuit_breaker.record_failure()
            raise PlannerUnavailableError(
                "planner_timeout", "MIA agent planner request timed out"
            ) from exc
        except Exception as exc:
            self.circuit_breaker.record_failure()
            raise PlannerUnavailableError(
                "planner_unavailable", "MIA agent planner request failed"
            ) from exc
        self.circuit_breaker.record_success()
        try:
            return parse_agent_action(
                raw,
                current_plan=current_plan,
                completed_step_ids=completed_step_ids,
            )
        except AgentActionError as exc:
            if not self.settings.enable_format_repair or not exc.repairable_format:
                raise
        repaired = self._repair_format(raw, schema)
        return parse_agent_action(
            repaired,
            current_plan=current_plan,
            completed_step_ids=completed_step_ids,
        )

    def _messages(
        self,
        question_tr: str,
        active_metadata: dict[str, object] | None,
        observations: AgentTranscript,
        step_index: int,
        schema: dict[str, object],
        current_plan: AnalysisPlan | None = None,
        completed_step_ids: tuple[str, ...] = (),
    ) -> list[dict[str, str]]:
        # The plan has to travel back on every turn. `loop.py` validates each
        # tool action against it by exact ids -- `planned_step_id` must name a
        # step, `satisfies` must equal that step's `satisfies` set -- and the
        # plan observation's summary keeps only counts. Without this field the
        # model was re-deriving ids it had written two turns earlier: measured
        # live on Q1, it wrote a plan with a deliverable called `tbl`, then
        # called `lakehouse` claiming `d1`, and spent a plan revision plus two
        # ~30 s turns recovering from its own forgetfulness.
        context = {
            "asistan": load_persona().prompt_context(),
            "question_tr": question_tr,
            "active_table": active_metadata,
            "actions": ACTIONS_TR,
            "catalogue_policy": {
                "full_catalogue_in_prompt": False,
                "discovery_action": "catalog_search",
                "lakehouse_input": "catalog_search exact candidate series_id",
            },
            "step_index": step_index,
            "current_plan": (
                current_plan.model_dump(mode="json") if current_plan is not None else None
            ),
            "completed_step_ids": list(completed_step_ids),
            "steps_so_far": [
                observation.model_dump(mode="json") for observation in observations
            ],
            "output_schema": schema,
        }
        return [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": json.dumps(context, ensure_ascii=False, sort_keys=True),
            },
        ]

    def _call(self, messages: list[dict[str, str]]) -> str:
        response = self.client.chat.completions.create(
            model=self.settings.mia_model,
            messages=messages,
            temperature=0.0,
            max_tokens=self.settings.agent_planner_max_tokens,
            extra_body={"chat_template_kwargs": {"enable_thinking": False}},
        )
        return response.choices[0].message.content or ""

    def _repair_format(self, raw: str, schema: dict[str, object]) -> str:
        messages = [
            {"role": "system", "content": _repair_system_prompt()},
            {
                "role": "user",
                "content": json.dumps(
                    {"invalid_output": raw, "output_schema": schema},
                    ensure_ascii=False,
                    sort_keys=True,
                ),
            },
        ]
        try:
            return self._call(messages)
        except Exception as exc:
            raise AgentActionError(
                "action_invalid", "Action format repair failed"
            ) from exc
