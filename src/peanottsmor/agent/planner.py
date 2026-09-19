"""Ask MIA for exactly one next action, given the question and the transcript so far.

Deliberately not a shared module with `llm/selector.py`: that file is the
recipe-selector bar's and the plan is explicit that it stays unedited. The
calling shape below is copied rather than imported for the same reason --
same model, same `json_prompt` mode (measured against this endpoint in
`config/settings.py:18-21`; `json_schema` and `tools` return empty output),
same `enable_thinking: False` (reasoning tokens are billed against
`max_tokens` and would starve the actual action), same one-shot format-only
repair, same `CircuitBreaker`.
"""

from __future__ import annotations

import json
from typing import Protocol

from openai import OpenAI

from ..config import Settings
from ..llm.circuit_breaker import CircuitBreaker, CircuitOpenError
from .catalogue import ACTIONS_TR
from .contracts import (
    AgentAction,
    AgentActionError,
    AgentTranscript,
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
    ) -> AgentAction: ...


_SYSTEM_PROMPT = (
    "Sen adım adım çalışan bir Türkçe analiz ajanısın. Her turda tam olarak bir "
    "aksiyon seçer ve onu output_schema'ya uyan tek bir düz JSON nesnesi olarak "
    "döndürürsün: {\"thought_tr\": ..., \"goal_tr\": ..., \"action\": \"lakehouse\", "
    "\"arguments\": {...}} gibi -- aksiyonu başka bir nesnenin (\"action\" adlı bir "
    "sarmalın) içine koyma. Sayı hesaplama, SQL, Python veya dosya yolu üretme; yalnız "
    "verilen aksiyonlardan birini, verilen alanlarla kullan. Seri seçerken "
    "yalnız series_catalogue içindeki id'leri kullan. Cevap vermeden (action="
    "answer) önce en az bir veri adımı çalıştırmış olmalısın. Bir adımın "
    "status alanı invalid veya inconclusive dönerse, o adımın error_code ve "
    "summary alanlarına bakıp farklı bir argümanla veya farklı bir aksiyonla "
    "devam et; aynı hatayı aynı argümanlarla tekrarlama. Aktif tablo yoksa "
    "önce lakehouse ile bir tablo oluştur; compute/anomaly/change_detection/"
    "causality aktif tablo ister. Soru hiçbir kayıtlı veri veya araçla "
    "cevaplanamıyorsa action=stop seç ve reason_code ver. thought_tr alanına "
    "bu adımı neden seçtiğini, goal_tr alanına bu adımdan ne beklediğini kısa "
    "birer Türkçe cümleyle yaz."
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
        series_catalogue: tuple[dict[str, object], ...] = (),
    ) -> None:
        self.settings = settings
        self.client = client or OpenAI(
            api_key=settings.require_mia_key(),
            base_url=settings.mia_base_url,
            timeout=30.0,
            max_retries=0,
        )
        self.circuit_breaker = circuit_breaker or CircuitBreaker()
        self.series_catalogue = series_catalogue

    def plan(
        self,
        *,
        question_tr: str,
        active_metadata: dict[str, object] | None,
        observations: AgentTranscript,
        step_index: int,
    ) -> AgentAction:
        schema = action_output_schema()
        messages = self._messages(question_tr, active_metadata, observations, step_index, schema)
        try:
            self.circuit_breaker.before_call()
        except CircuitOpenError as exc:
            raise PlannerUnavailableError("planner_unavailable", str(exc)) from exc
        try:
            raw = self._call(messages)
        except Exception as exc:
            self.circuit_breaker.record_failure()
            raise PlannerUnavailableError(
                "planner_unavailable", "MIA agent planner request failed"
            ) from exc
        self.circuit_breaker.record_success()
        try:
            return parse_agent_action(raw)
        except AgentActionError as exc:
            if not self.settings.enable_format_repair or not exc.repairable_format:
                raise
        repaired = self._repair_format(raw, schema)
        return parse_agent_action(repaired)

    def _messages(
        self,
        question_tr: str,
        active_metadata: dict[str, object] | None,
        observations: AgentTranscript,
        step_index: int,
        schema: dict[str, object],
    ) -> list[dict[str, str]]:
        context = {
            "question_tr": question_tr,
            "active_table": active_metadata,
            "actions": ACTIONS_TR,
            "series_catalogue": list(self.series_catalogue),
            "step_index": step_index,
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
            max_tokens=768,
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
