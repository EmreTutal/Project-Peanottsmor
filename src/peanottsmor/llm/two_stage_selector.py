"""Two-stage MIA selector routing from public_tool to specific recipe/workflow."""

from __future__ import annotations

import json
from typing import Annotated, Literal, Union

from openai import OpenAI
from pydantic import BaseModel, ConfigDict, Field, RootModel, ValidationError

from ..config import Settings
from ..contracts import (
    QuestionRequest,
    ToolName,
    UnsupportedSelection,
)
from ..scripts.spec import ScriptSpec
from .circuit_breaker import CircuitBreaker, CircuitOpenError
from .selector import (
    MiaSelector,
    Selector,
    SelectorError,
    SelectorOutcome,
    reject_duplicate_keys,
)

TOOL_DESCRIPTIONS_TR: dict[str, str] = {
    "lakehouse": (
        "TCMB/EVDS ve BDDK resmi zaman serileri. Konut kredisi faizi ve bakiyesi, "
        "tüketici kredisi kompozisyonu, kredi/mevduat oranı, takipteki alacak (NPL) oranı, "
        "il bazında kredi ve mevduat, konut fiyat endeksi (KFE), enflasyondan arındırma "
        "(reel değerleme), ipotekli satış payı ve kayıtlı katalog serileri."
    ),
    "web_url": (
        "Dış web kaynakları, URL'ler ve dosyalar. BDDK aylık bülteni web tabloları, "
        "BIST altın/hisse web verileri, web PDF/Excel/OCR dokümanları ve dış serilerin içeri alınması."
    ),
    "anomaly": (
        "Zaman serilerinde veya aktif tablolarda aykırı değer (outlier), olağandışı hareket "
        "ve ani oran değişim anomalisi tespiti."
    ),
    "change_detection": (
        "Zaman serilerinde yapısal kırılma, rejim değişimi veya değişim noktası (change point) analizi."
    ),
    "causality": (
        "İki seri veya değişken arasında gecikmeli ilişki (lagged association) ve nedensellik analizi."
    ),
}


class ToolSelection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    decision: Literal["select_tool"] = "select_tool"
    tool_name: ToolName


class UnsupportedToolSelection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    decision: Literal["unsupported"] = "unsupported"
    reason_code: Literal[
        "no_matching_script",
        "missing_context",
        "unsupported_data",
    ]


ToolSelectionDecision = Annotated[
    Union[ToolSelection, UnsupportedToolSelection],
    Field(discriminator="decision"),
]


class ToolSelectionEnvelope(RootModel[ToolSelectionDecision]):
    """Root wrapper used to generate and validate stage 1 JSON schema."""


def tool_selection_output_schema(
    *,
    has_active_context: bool | None = None,
    available_tools: tuple[str, ...] | None = None,
) -> dict[str, object]:
    """Return strict output schema for stage 1 tool routing."""
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["tool_selection"],
        "properties": {
            "tool_selection": ToolSelectionEnvelope.model_json_schema(mode="validation"),
        },
    }
    tool_props = schema["properties"]["tool_selection"]
    defs = tool_props.get("$defs", {})
    if available_tools and "ToolSelection" in defs:
        defs["ToolSelection"]["properties"]["tool_name"]["enum"] = list(available_tools)
    if has_active_context and "UnsupportedToolSelection" in defs:
        reason = defs["UnsupportedToolSelection"]["properties"]["reason_code"]
        reason["enum"] = [
            code for code in reason["enum"] if code != "missing_context"
        ]
    return schema


def parse_tool_selection(raw: str) -> ToolSelectionDecision:
    try:
        payload = json.loads(raw, object_pairs_hook=reject_duplicate_keys)
    except json.JSONDecodeError as exc:
        raise SelectorError(
            "selection_invalid",
            "Model tool selection is not valid JSON",
            repairable_format=True,
        ) from exc
    except ValueError as exc:
        raise SelectorError(
            "selection_invalid", "Model tool selection has duplicate JSON keys"
        ) from exc

    if not isinstance(payload, dict):
        raise SelectorError(
            "selection_invalid", "Model tool selection is not a JSON object"
        )

    tool_payload = payload.get("tool_selection", payload.get("selection"))
    if tool_payload is None:
        raise SelectorError(
            "selection_invalid", "Model tool selection does not match the required schema"
        )
    try:
        return ToolSelectionEnvelope.model_validate(tool_payload).root
    except (KeyError, TypeError, ValidationError) as exc:
        raise SelectorError(
            "selection_invalid", "Model tool selection does not match the required schema"
        ) from exc


class TwoStageSelector(Selector):
    """Two-stage MIA router: public tool routing followed by candidate selection."""

    def __init__(
        self,
        settings: Settings,
        *,
        client: OpenAI | None = None,
        circuit_breaker: CircuitBreaker | None = None,
        stage2_selector: MiaSelector | None = None,
    ) -> None:
        self.settings = settings
        self.client = client or OpenAI(
            api_key=settings.require_mia_key(),
            base_url=settings.mia_base_url,
            timeout=30.0,
            max_retries=0,
        )
        self.circuit_breaker = circuit_breaker or CircuitBreaker()
        self.stage2_selector = stage2_selector or MiaSelector(
            settings, client=self.client, circuit_breaker=self.circuit_breaker
        )

    def select(
        self,
        request: QuestionRequest,
        descriptors: tuple[ScriptSpec, ...],
        active_metadata: dict[str, object] | None,
    ) -> SelectorOutcome:
        has_active_context = active_metadata is not None
        available_tools = tuple(
            dict.fromkeys(s.public_tool for s in descriptors if s.public_tool)
        )
        if not available_tools:
            return SelectorOutcome(
                decision=UnsupportedSelection(
                    decision="unsupported", reason_code="no_matching_script"
                ),
                model_calls=0,
            )

        schema = tool_selection_output_schema(
            has_active_context=has_active_context,
            available_tools=available_tools,
        )
        messages = self._stage1_messages(
            request, active_metadata, available_tools, schema
        )

        try:
            self.circuit_breaker.before_call()
        except CircuitOpenError as exc:
            raise SelectorError("selector_unavailable", str(exc)) from exc

        stage1_calls = 1
        stage1_warnings: list[str] = []
        try:
            raw = self._call_stage1(self.settings.selection_mode, messages, schema)
        except SelectorError:
            self.circuit_breaker.record_success()
            raise
        except Exception as exc:
            self.circuit_breaker.record_failure()
            raise SelectorError(
                "selector_unavailable", "MIA stage 1 tool selection request failed"
            ) from exc
        self.circuit_breaker.record_success()

        try:
            decision = parse_tool_selection(raw)
            self._validate_stage1_context_decision(decision, has_active_context)
        except SelectorError as exc:
            if not self.settings.enable_format_repair or not exc.repairable_format:
                raise
            repaired = self._repair_stage1_format(raw, schema)
            decision = parse_tool_selection(repaired)
            self._validate_stage1_context_decision(decision, has_active_context)
            stage1_calls += 1
            stage1_warnings.append("Modelin araç seçim çıktısı bir kez JSON biçimine onarıldı.")

        if isinstance(decision, UnsupportedToolSelection):
            return SelectorOutcome(
                decision=UnsupportedSelection(
                    decision="unsupported", reason_code=decision.reason_code
                ),
                warnings_tr=tuple(stage1_warnings),
                model_calls=stage1_calls,
                stage1_tool=None,
            )

        stage1_tool = decision.tool_name
        stage2_descriptors = tuple(
            s for s in descriptors if s.public_tool == stage1_tool
        )
        if not stage2_descriptors:
            return SelectorOutcome(
                decision=UnsupportedSelection(
                    decision="unsupported", reason_code="no_matching_script"
                ),
                warnings_tr=tuple(stage1_warnings),
                model_calls=stage1_calls,
                stage1_tool=stage1_tool,
            )

        stage2_outcome = self.stage2_selector.select(
            request, stage2_descriptors, active_metadata
        )
        return SelectorOutcome(
            decision=stage2_outcome.decision,
            warnings_tr=(*stage1_warnings, *stage2_outcome.warnings_tr),
            model_calls=stage1_calls + stage2_outcome.model_calls,
            stage1_tool=stage1_tool,
        )

    def _stage1_messages(
        self,
        request: QuestionRequest,
        active_metadata: dict[str, object] | None,
        available_tools: tuple[str, ...],
        schema: dict[str, object],
    ) -> list[dict[str, str]]:
        system = (
            "Sen kullanıcı sorusunu uygun kamu aracına (public tool) yönlendiren bir uzmansın. "
            "Sayı hesaplama. SQL, Python, dosya yolu, artifact kimliği veya recipe adı üretme. "
            "Soru listelenen kamu araçlarından birine aitse 'select_tool' kararı ver ve ilgili tool_name değerini seç. "
            "Aktif tablo gereken durumlar için active_metadata yoksa missing_context dön; "
            "active_metadata varsa missing_context dönme. "
            "Soru hiçbir kamu aracının kapsamına girmiyorsa (tahmin/kehanet, desteklenmeyen veri, genel sohbet vb.) "
            "'unsupported' kararı ver ve uygun reason_code (no_matching_script veya unsupported_data) dön. "
            "Yanıtın yalnız output_schema'ya uyan JSON nesnesi olsun."
        )
        context = {
            "question_tr": request.question_tr,
            "active_metadata": active_metadata,
            "available_tools": [
                {
                    "tool_name": tool,
                    "description_tr": TOOL_DESCRIPTIONS_TR.get(tool, ""),
                }
                for tool in available_tools
            ],
            "output_schema": schema,
        }
        return [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": json.dumps(context, ensure_ascii=False, sort_keys=True),
            },
        ]

    def _call_stage1(
        self,
        mode: str,
        messages: list[dict[str, str]],
        schema: dict[str, object],
    ) -> str:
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
                        "name": "tool_selection",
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
                            "name": "select_tool",
                            "description": "Select a public tool category or reject the question.",
                            "parameters": schema,
                        },
                    }
                ],
                tool_choice={"type": "function", "function": {"name": "select_tool"}},
            )
            calls = response.choices[0].message.tool_calls or []
            if not calls:
                raise SelectorError("selection_invalid", "MIA returned no tool call")
            if len(calls) > 1:
                raise SelectorError(
                    "selection_invalid", "MIA returned more than one tool call"
                )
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
    def _validate_stage1_context_decision(
        decision: ToolSelectionDecision, has_active_context: bool
    ) -> None:
        if (
            has_active_context
            and isinstance(decision, UnsupportedToolSelection)
            and decision.reason_code == "missing_context"
        ):
            raise SelectorError(
                "selection_invalid",
                "Model reported missing_context although active metadata was supplied",
            )

    def _repair_stage1_format(self, raw: str, schema: dict[str, object]) -> str:
        messages = [
            {
                "role": "system",
                "content": (
                    "Yalnız verilen metni JSON şemasına uygun araç seçim biçimine getir. "
                    "Yeni araç veya değer uydurma. Eksik anlamsal değer varsa geçersiz bırak."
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
            return self._call_stage1(self.settings.selection_mode, messages, schema)
        except Exception as exc:
            raise SelectorError(
                "selection_invalid", "Tool selection format repair failed"
            ) from exc
