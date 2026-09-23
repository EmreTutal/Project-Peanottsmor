"""Doğrulanmış cümleleri akıcı Türkçe anlatıya çeviren, sayı ekleyemeyen katman.

`answer_composition.py` doğru materyali üretir ama onu tek tek doğrulanmış
cümleler hâlinde alt alta dizer: güvenli, fakat şablon gibi okunur. Bu modül
aynı materyali modele yeniden *yazdırır* -- yeni bir olgu üretmesine izin
vermeden.

Vizyonun kuralı ("Modelin serbest metni doğrulanmamış sayı taşıyamaz") burada
kırılmaz, çünkü anlatı bir muhafızdan geçer: aday metindeki sayısal
belirteçlerin kümesi, doğrulanmış metindekiyle birebir aynı olmak zorundadır.
Model bir sayı uydurursa, bir sayıyı değiştirirse ya da doğrulanmış bir sayıyı
düşürürse metin tümden reddedilir ve deterministik kompozisyon aynen kullanılır.
Anlatım katmanı bu yüzden yalnız *üslup* ekleyebilir, hiçbir zaman içerik.
"""

from __future__ import annotations

import json
import time
import re
from typing import Protocol

from openai import OpenAI

from ..config import Settings
from ..llm.call_stats import LlmCallStats, stats_from_response
from ..llm.circuit_breaker import CircuitBreaker, CircuitOpenError

#: "2019", "12,5", "1.234,56" ve "%3" içindeki 3 -- ayraçlarıyla birlikte, tek
#: parça olarak. Karşılaştırma birebir olduğundan modelin sayıları harfi harfine
#: kopyalaması gerekir; "yaklaşık 12" gibi bir yuvarlama da reddedilir.
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")

_SYSTEM_PROMPT = (
    "Sen bir finansal analiz raporunun son paragrafını yazan Türkçe editörsün. "
    "Sana yalnızca doğrulanmış bulgu cümleleri verilir. Görevin bunları tek bir "
    "akıcı, bağlantılı Türkçe metne dönüştürmek.\n"
    "KURALLAR: Verilen cümlelerdeki her sayıyı birebir, aynı biçimde kullan. "
    "Yeni sayı, tarih, oran, yüzde veya olgu EKLEME; hesap YAPMA; yorum, tahmin "
    "veya tavsiye yazma. Verilen sayıların hiçbirini atlama. Yalnız cümleleri "
    "birleştir, sırala ve soruyla ilişkilendir. En çok üç cümle yaz ve düz metin "
    "döndür -- madde işareti, başlık veya JSON kullanma."
)


class AnswerNarrator(Protocol):
    def narrate(self, *, question_tr: str, verified_text: str) -> str: ...


def _numbers(text: str) -> list[str]:
    return sorted(_NUMBER_RE.findall(text))


def safe_narration(verified_text: str, candidate: str) -> str | None:
    """Aday anlatıyı kabul edilebilirse döndürür, değilse `None`.

    Tek ölçüt içeriktir: sayısal belirteç kümesi birebir aynı olmalı. Bir
    eklenti (uydurulmuş oran), bir değişiklik (yuvarlama) ya da bir eksilme
    (düşürülmüş bulgu) aynı şekilde reddedilir -- hepsi doğrulanmış materyalin
    dışına çıkmaktır.
    """

    text = candidate.strip()
    if not text:
        return None
    # Modelin şemayı ya da istemi geri kusması; anlatı değil, sızıntıdır.
    if text.lstrip().startswith(("{", "[")):
        return None
    # Serbest metin doğrulanmış materyalin birkaç katına çıkıyorsa artık yeniden
    # yazma değil, üretimdir.
    if len(text) > 3 * len(verified_text) + 200:
        return None
    if _numbers(text) != _numbers(verified_text):
        return None
    return text


def narrate_or_fallback(
    narrator: AnswerNarrator | None,
    *,
    question_tr: str,
    verified_text: str,
) -> str:
    """Anlatı katmanı yoksa, patlarsa ya da muhafızdan geçemezse deterministik
    metin aynen döner. Bu fonksiyon hiçbir koşulda hata yükseltmez: bir üslup
    iyileştirmesi, doğrulanmış bir cevabın teslimini engelleyemez."""

    if narrator is None or not verified_text.strip():
        return verified_text
    try:
        candidate = narrator.narrate(question_tr=question_tr, verified_text=verified_text)
    except Exception:
        return verified_text
    return safe_narration(verified_text, candidate) or verified_text


class MiaAnswerNarrator:
    """`MiaAgentPlanner` ile aynı uç noktayı kullanır; farkı, tek bir metin
    turu olması ve çıktısının `safe_narration` dışında hiçbir yere gitmemesi."""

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
            timeout=settings.agent_narrator_timeout_seconds,
            max_retries=0,
        )
        self.circuit_breaker = circuit_breaker or CircuitBreaker()
        #: What the most recent narration call cost (TICKET-PERF-002).
        self.last_call: LlmCallStats | None = None

    def narrate(self, *, question_tr: str, verified_text: str) -> str:
        try:
            self.circuit_breaker.before_call()
        except CircuitOpenError:
            return ""
        payload = {
            "soru": question_tr,
            "dogrulanmis_bulgular": [
                line for line in verified_text.splitlines() if line.strip()
            ],
        }
        cap = self.settings.agent_narrator_max_tokens
        started = time.perf_counter()
        try:
            response = self.client.chat.completions.create(
                model=self.settings.mia_model,
                messages=[
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": json.dumps(payload, ensure_ascii=False, sort_keys=True),
                    },
                ],
                temperature=0.2,
                max_tokens=cap,
                extra_body={"chat_template_kwargs": {"enable_thinking": False}},
            )
        except Exception:
            self.circuit_breaker.record_failure()
            self.last_call = LlmCallStats(
                kind="narrator",
                duration_ms=round((time.perf_counter() - started) * 1000.0, 3),
                prompt_tokens=None,
                completion_tokens=None,
                cached_tokens=None,
                finish_reason="error",
                response_chars=0,
                max_tokens=cap,
            )
            return ""
        self.circuit_breaker.record_success()
        content = response.choices[0].message.content or ""
        self.last_call = stats_from_response(
            response,
            kind="narrator",
            duration_ms=(time.perf_counter() - started) * 1000.0,
            max_tokens=cap,
            content=content,
        )
        return content


def narrator_from_settings(settings: Settings) -> AnswerNarrator | None:
    """Anahtar yoksa ya da anlatım kapalıysa `None` -- çağıran taraf bunu
    deterministik cevap olarak görür, bir hata olarak değil."""

    if not settings.answer_narration_enabled or not settings.mia_api_key:
        return None
    return MiaAnswerNarrator(settings)
