"""Sohbet cevapları: selam, kimlik, kapsam dışı soru -- analiz olmayan her şey.

Şimdiye kadar "kimsin?" ya da "Messi kaç gol attı?" planner'a gidip
`stop(unsupported_question)` ile bitiyordu; ekranda da bir ret metni, bir durum
kodu ve ⚠️ işaretli bir adım listesi görünüyordu. Yani bir cevap değil, bir
arıza raporu. Bu modül o yolu ikiye ayırır:

- **Deterministik ön filtre.** Mesajın *tamamı* bir selam, hal hatır ya da
  teşekkür kalıbıysa (hitap kelimeleri hariç) planner hiç çağrılmaz; cevap
  `config/assistant/persona.v1.json` içindeki varyantlardan biri olur. Kalıp
  dışında tek bir kelime bile varsa mesaj analiz yoluna gider -- "merhaba,
  konut faizini göster" bir selam değildir.
- **`reply` aksiyonu.** Ön filtreye takılmayan sohbet soruları planner'ın ilk
  turunda `reply` ile cevaplanır; ek bir LLM çağrısı yoktur. Modelin yazdığı
  metin `safe_reply` muhafızından geçer: rakam taşıyan, JSON'a benzeyen ya da
  sınırı aşan bir metin reddedilir ve aynı niyetin şablon cevabı kullanılır.
  Sohbet cevabı böylece üslup taşıyabilir, doğrulanmamış bir sayı taşıyamaz.
"""

from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

#: Planner'ın `reply` aksiyonunda seçebileceği niyetler.
ReplyIntent = Literal["identity", "capabilities", "smalltalk", "off_topic"]

DEFAULT_PERSONA_RELATIVE = Path("config") / "assistant" / "persona.v1.json"
#: The persona is product configuration, not lakehouse state: it is read from
#: the source tree's own root, never from a run's (possibly temporary) data
#: root -- the same rule `web/source_policy.py` follows for its policy file.
_REPO_ROOT = Path(__file__).resolve().parents[3]

#: Sohbet metninde rakam olmaz: kimlik ya da kapsam cevabının doğrulanmış bir
#: sayıya ihtiyacı yoktur, kapsam dışı bir soruda ise rakam tam olarak
#: modelin uydurabileceği şeydir.
_DIGIT_RE = re.compile(r"\d")
_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_ASCII_FOLD = str.maketrans("şğıöüçâîû", "sgioucaiu")


class PrefilterIntent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    phrases: tuple[str, ...] = Field(min_length=1)
    replies_tr: tuple[str, ...] = Field(min_length=1)


class Prefilter(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    address_words: tuple[str, ...] = ()
    intents: dict[str, PrefilterIntent]


class Persona(BaseModel):
    """`config/assistant/persona.v1.json`'ın tipli hâli."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    record_kind: Literal["assistant_persona"]
    schema_version: str
    name: str = Field(min_length=1)
    self_description_tr: str = Field(min_length=1)
    scope_tr: str = Field(min_length=1)
    reply_max_chars: int = Field(ge=80)
    fallback_replies_tr: dict[ReplyIntent, tuple[str, ...]]
    prefilter: Prefilter

    def prompt_context(self) -> dict[str, str]:
        """Planner'a giden kimlik bilgisi: modelin kendini tanıtırken
        dayanacağı, config'te duran tek kaynak."""

        return {
            "ad": self.name,
            "kimlik": self.self_description_tr,
            "kapsam": self.scope_tr,
        }


@lru_cache(maxsize=4)
def _load_persona_cached(path: Path) -> Persona:
    return Persona.model_validate(json.loads(path.read_text(encoding="utf-8")))


def load_persona(repo_root: Path = _REPO_ROOT) -> Persona:
    return _load_persona_cached((repo_root / DEFAULT_PERSONA_RELATIVE).resolve())


def normalize_tr(text: str) -> str:
    """Kalıp eşleştirmesi için: Türkçe büyük/küçük harf, noktalama ve
    aksanlar düzleştirilir ("Teşekkürler!!" ile "tesekkurler" aynı olur)."""

    lowered = text.replace("İ", "i").replace("I", "ı").casefold()
    lowered = _PUNCT_RE.sub(" ", lowered).translate(_ASCII_FOLD)
    return " ".join(lowered.split())


def pick_variant(variants: tuple[str, ...], seed: str) -> str:
    """Aynı `seed` her zaman aynı varyantı seçer: testler deterministik
    kalır, ama farklı çalışmalar aynı cümleyi tekrar etmez."""

    index = int(hashlib.sha256(seed.encode("utf-8")).hexdigest(), 16) % len(variants)
    return variants[index]


def prefilter_reply(question_tr: str, persona: Persona, *, seed: str) -> tuple[str, str] | None:
    """Mesajın tamamı bir sohbet kalıbıysa `(niyet, cevap)`, değilse `None`.

    Tutucu olmak bilerek seçildi: kalıbın dışında kalan tek bir kelime bile
    mesajı analiz yoluna gönderir. Yanlışlıkla analize giden bir selam en
    fazla bir planner turuna mal olur; yanlışlıkla selam sayılan bir veri
    sorusu ise hiç cevaplanmaz.
    """

    normalized = normalize_tr(question_tr)
    if not normalized:
        return None
    address = {normalize_tr(word) for word in persona.prefilter.address_words}
    core = " ".join(word for word in normalized.split() if word not in address)
    if not core:
        return None
    for intent, spec in persona.prefilter.intents.items():
        if core in {normalize_tr(phrase) for phrase in spec.phrases}:
            return intent, pick_variant(spec.replies_tr, seed)
    return None


def safe_reply(candidate: str, persona: Persona) -> str | None:
    """Modelin sohbet metnini kabul edilebilirse döndürür, değilse `None`."""

    text = candidate.strip()
    if not text:
        return None
    if text.startswith(("{", "[")):
        return None
    if len(text) > persona.reply_max_chars:
        return None
    if _DIGIT_RE.search(text):
        return None
    return text


def reply_or_fallback(
    candidate: str, intent: ReplyIntent, persona: Persona, *, seed: str
) -> str:
    """Muhafızdan geçen model metni ya da aynı niyetin şablon cevabı."""

    accepted = safe_reply(candidate, persona)
    if accepted is not None:
        return accepted
    return pick_variant(persona.fallback_replies_tr[intent], seed)
