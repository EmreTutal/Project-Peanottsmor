"""One-shot MIA recipe selector with an optional measured format-only repair."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol

from openai import OpenAI
from pydantic import BaseModel, ValidationError

from ..config import Settings
from ..contracts import (
    QuestionRequest,
    SelectionDecision,
    SelectionEnvelope,
    UnsupportedSelection,
)
from ..scripts.spec import ScriptSpec


class SelectorError(RuntimeError):
    def __init__(
        self, error_code: str, message: str, *, repairable_format: bool = False
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.repairable_format = repairable_format


@dataclass(frozen=True)
class SelectorOutcome:
    decision: SelectionDecision
    warnings_tr: tuple[str, ...] = ()


class Selector(Protocol):
    def select(
        self,
        request: QuestionRequest,
        descriptors: tuple[ScriptSpec, ...],
        active_metadata: dict[str, object] | None,
    ) -> SelectorOutcome: ...


def selection_output_schema(*, has_active_context: bool | None = None) -> dict[str, object]:
    """Return the strict output schema, narrowed by facts the server already knows.

    `missing_context` is not a model judgement when the server has supplied an
    active artifact: it is factually impossible.  Removing that enum member
    prevents guided decoding from manufacturing the contradiction while the
    default keeps the reusable/static schema unchanged.
    """

    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["selection"],
        "properties": {
            "selection": SelectionEnvelope.model_json_schema(mode="validation")
        },
    }
    if has_active_context:
        selection = schema["properties"]["selection"]
        reason = selection["$defs"]["UnsupportedSelection"]["properties"][
            "reason_code"
        ]
        reason["enum"] = [
            code for code in reason["enum"] if code != "missing_context"
        ]
    return schema


def parse_selection(raw: str) -> SelectionDecision:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SelectorError(
            "selection_invalid",
            "Model selection is not valid JSON",
            repairable_format=True,
        ) from exc
    try:
        selection = payload["selection"]
        return SelectionEnvelope.model_validate(selection).root
    except (KeyError, TypeError, ValidationError) as exc:
        raise SelectorError(
            "selection_invalid", "Model selection does not match the required schema"
        ) from exc


class MiaSelector:
    def __init__(self, settings: Settings, *, client: OpenAI | None = None) -> None:
        self.settings = settings
        self.client = client or OpenAI(
            api_key=settings.require_mia_key(),
            base_url=settings.mia_base_url,
            timeout=30.0,
            max_retries=0,
        )

    def select(
        self,
        request: QuestionRequest,
        descriptors: tuple[ScriptSpec, ...],
        active_metadata: dict[str, object] | None,
    ) -> SelectorOutcome:
        has_active_context = active_metadata is not None
        schema = selection_output_schema(has_active_context=has_active_context)
        messages = self._messages(request, descriptors, active_metadata, schema)
        try:
            raw = self._call(self.settings.selection_mode, messages, schema)
        except Exception as exc:
            raise SelectorError("selector_unavailable", "MIA selector request failed") from exc
        try:
            decision = parse_selection(raw)
            self._validate_context_decision(decision, has_active_context)
            return SelectorOutcome(decision)
        except SelectorError as exc:
            if not self.settings.enable_format_repair or not exc.repairable_format:
                raise
        repaired = self._repair_format(raw, schema)
        decision = parse_selection(repaired)
        self._validate_context_decision(decision, has_active_context)
        return SelectorOutcome(
            decision,
            warnings_tr=("Modelin seçim çıktısı bir kez JSON biçimine onarıldı.",),
        )

    def _messages(
        self,
        request: QuestionRequest,
        descriptors: tuple[ScriptSpec, ...],
        active_metadata: dict[str, object] | None,
        schema: dict[str, object],
    ) -> list[dict[str, str]]:
        system = (
            "Sen yalnız kayıtlı recipe seçen bir yönlendiricisin. Sayı hesaplama. "
            "SQL, Python, dosya yolu veya artifact kimliği üretme. Kullanıcı açıkça "
            "referans ay söylediyse base_month doldur; söylemediyse null bırak. "
            "Aktif tablo gereken recipe için active_metadata yoksa missing_context dön; "
            "active_metadata varsa missing_context dönme. Bir recipe kullanıcının istediği "
            "çıktıyı tam olarak üretiyorsa, menüde benzer başka recipe'ler bulunması ret "
            "nedeni değildir; en dar ve tam eşleşen recipe'yi seç. "
            "Yanıtın yalnız output_schema'ya uyan JSON nesnesi olsun."
        )
        context = {
            "question_tr": request.question_tr,
            "active_metadata": active_metadata,
            "recipes": [item.model_dump(mode="json") for item in descriptors],
            "output_schema": schema,
        }
        return [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": json.dumps(context, ensure_ascii=False, sort_keys=True),
            },
        ]

    def _call(
        self,
        mode: str,
        messages: list[dict[str, str]],
        schema: dict[str, object],
    ) -> str:
        # MIA serves Qwen3 with reasoning on by default; the thinking tokens are
        # billed against max_tokens and starve the answer, so selection disables it.
        common = {
            "model": self.settings.mia_model,
            "messages": messages,
            "temperature": 0.0,
            "max_tokens": 512,
            "extra_body": {"chat_template_kwargs": {"enable_thinking": False}},
        }
        if mode == "json_schema":
            response = self.client.chat.completions.create(
                **common,
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "script_selection",
                        "strict": True,
                        "schema": schema,
                    },
                },
            )
            return response.choices[0].message.content or ""
        if mode == "tools":
            response = self.client.chat.completions.create(
                **common,
                tools=[
                    {
                        "type": "function",
                        "function": {
                            "name": "select_script",
                            "description": "Select one registered recipe or reject the question.",
                            "parameters": schema,
                        },
                    }
                ],
                tool_choice={"type": "function", "function": {"name": "select_script"}},
            )
            calls = response.choices[0].message.tool_calls or []
            if not calls:
                raise SelectorError("selection_invalid", "MIA returned no tool call")
            return calls[0].function.arguments
        if mode == "guided_json":
            guided = dict(common)
            guided["extra_body"] = {**common["extra_body"], "guided_json": schema}
            response = self.client.chat.completions.create(**guided)
            return response.choices[0].message.content or ""
        if mode == "json_prompt":
            response = self.client.chat.completions.create(**common)
            return response.choices[0].message.content or ""
        raise SelectorError("selector_unavailable", f"Unknown selection mode: {mode}")

    @staticmethod
    def _validate_context_decision(
        decision: SelectionDecision, has_active_context: bool
    ) -> None:
        """Reject a provider response that contradicts server-owned context."""

        if (
            has_active_context
            and isinstance(decision, UnsupportedSelection)
            and decision.reason_code == "missing_context"
        ):
            raise SelectorError(
                "selection_invalid",
                "Model reported missing_context although active metadata was supplied",
            )

    def _repair_format(self, raw: str, schema: dict[str, object]) -> str:
        messages = [
            {
                "role": "system",
                "content": (
                    "Yalnız verilen metni JSON şemasına uygun biçime getir. Yeni script, "
                    "sürüm veya argüman uydurma. Eksik anlamsal değer varsa geçersiz bırak."
                ),
            },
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
            return self._call(self.settings.selection_mode, messages, schema)
        except Exception as exc:
            raise SelectorError("selection_invalid", "Selection format repair failed") from exc
