"""Bir ret cevabına "nereye baktım" cümlelerini ekleyen deterministik katman.

`refusal.py` bir durma kodunu sabit bir açıklamaya çevirir: "Sorunuzun
gerektirdiği veriyi kayıtlı kaynaklarda bulamadım…". Doğru, ama hangi
kaynakların gerçekten tarandığını söylemez; okuyan için "hiç aramadı mı,
aradı da mı bulamadı?" sorusu açık kalır. Bu modül aynı run'ın kendi
gözlemlerine bakar ve yalnız *gerçekten çalışmış* aramaları anlatır:

- `catalog` search: eşleşme yoksa bunu, yakın adaylar döndüyse adlarını;
- `web_search`: arama kapalıysa, sonuçsuzsa ya da aday bulup veriye
  dönüştüremediyse hangisi olduğunu;
- `web_url`: verilen bağlantıdan veri çıkarılamadıysa bunu.

Hiçbir cümle modelden gelmez ve hiçbir cümle çalışmamış bir aramayı
anlatmaz: planner aramadan durduysa bu katman sessiz kalır.
"""

from __future__ import annotations

from ..contracts import ExecutionStatus
from .contracts import AgentObservation

#: Yakın aday listesi kısa tutulur: amaç seçenek göstermek, katalog dökmek değil.
_MAX_NEAR_CANDIDATES = 3

_SOURCE_LABELS_TR = {"bddk": "BDDK", "evds": "TCMB EVDS", "tcmb": "TCMB"}
_FREQUENCY_LABELS_TR = {
    "daily": "günlük",
    "weekly": "haftalık",
    "monthly": "aylık",
    "quarterly": "çeyreklik",
    "yearly": "yıllık",
}


def _candidate_label(candidate: dict[str, object]) -> str | None:
    name = candidate.get("ad")
    if not isinstance(name, str) or not name.strip():
        return None
    details = []
    source = candidate.get("kaynak")
    if isinstance(source, str) and source:
        details.append(_SOURCE_LABELS_TR.get(source.casefold(), source.upper()))
    frequency = candidate.get("frekans")
    if isinstance(frequency, str) and frequency in _FREQUENCY_LABELS_TR:
        details.append(_FREQUENCY_LABELS_TR[frequency])
    label = f"{name.strip()} ({', '.join(details)})" if details else name.strip()
    # Same-named candidates carry the description that tells them apart
    # (`tools/catalog.py`); without it the reader is asked to pick between
    # two identical labels.
    description = candidate.get("tanim")
    if isinstance(description, str) and description.strip():
        label = f"{label} – {description.strip()}"
    return label


def _catalog_sentence(observations: list[AgentObservation]) -> str | None:
    searches = [
        obs
        for obs in observations
        if obs.action == "catalog" and obs.summary.get("operation") == "search"
    ]
    ran = [obs for obs in searches if obs.status is not ExecutionStatus.INVALID]
    if not ran:
        return None
    # The search found data the run then read: the stop happened after, so
    # naming its results as "the nearest series" says nothing matched.
    if any(
        obs.action == "lakehouse" and obs.status is ExecutionStatus.OK for obs in observations
    ):
        return None
    # The run already tried to read one of the candidates and was refused for
    # another reason (a panel with no province, a missing month): asking the
    # reader "which one did you mean" blames a choice that was made.
    shown = {
        str(candidate.get("id"))
        for obs in ran
        for candidate in obs.summary.get("results") or []
        if isinstance(candidate, dict) and candidate.get("id")
    }
    tried = {
        str(series_id)
        for obs in observations
        if obs.action == "lakehouse"
        for series_id in obs.summary.get("istenen_seriler") or ()
    }
    if shown & tried:
        return None

    labels: list[str] = []
    seen: set[str] = set()
    ambiguous = False
    definitions_differ = False
    semantic_only = True
    for obs in ran:
        if obs.summary.get("verdict") == "ambiguous":
            ambiguous = True
            semantic_only = semantic_only and obs.summary.get("yalniz_anlamsal") is True
            definitions_differ = definitions_differ or obs.summary.get("tanim_farki") is True
        candidates = obs.summary.get("results")
        if not isinstance(candidates, list):
            continue
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            key = str(candidate.get("id") or candidate.get("ad"))
            label = _candidate_label(candidate)
            if label is None or key in seen:
                continue
            seen.add(key)
            labels.append(label)

    if not labels:
        return "Veri kataloğunda aradım, ancak sorunuzla eşleşen kayıtlı bir seri çıkmadı."
    near = "; ".join(labels[:_MAX_NEAR_CANDIDATES])
    if ambiguous and semantic_only:
        # Nearest in meaning, not a match: offering them as choices reads as
        # "one of these is what you asked for".
        return (
            "Veri kataloğunda kelime olarak eşleşen bir seri çıkmadı; anlamca en "
            f"yakın kayıtlar şunlardı, ama sorunuzla eşleşme değiller: {near}."
        )
    if ambiguous:
        differ = (
            " Bu adaylar farklı şeyleri ölçüyor (birim, ölçü tipi, frekans ya da "
            "kaynak farklı), bu yüzden seçimi size bırakıyorum."
            if definitions_differ
            else ""
        )
        return (
            f"Veri kataloğunda birden fazla aday çıktı: {near}.{differ} Hangisini "
            "kastettiğinizi belirtirseniz oradan devam edebilirim."
        )
    return (
        f"Veri kataloğunda aradım; en yakın kayıtlı seriler şunlar: {near}. "
        "Bunlardan biri işinizi görüyorsa adıyla sorabilirsiniz."
    )


def _web_search_sentence(observations: list[AgentObservation]) -> str | None:
    searches = [obs for obs in observations if obs.action == "web_search"]
    if not searches:
        return None
    if any(obs.status is ExecutionStatus.OK for obs in searches):
        return (
            "Web aramasında aday kaynaklar çıktı, ama hiçbiri doğrulanabilir bir "
            "veriye dönüşmedi."
        )
    if any(obs.error_code == "search_no_results" for obs in searches):
        return "Web aramasında da eşleşen bir kaynak çıkmadı."
    if any(obs.error_code == "search_backend_unavailable" for obs in searches):
        return "Web araması şu an kullanılamadığı için dış kaynaklara bakamadım."
    return None


def _web_url_sentence(observations: list[AgentObservation]) -> str | None:
    reads = [obs for obs in observations if obs.action == "web_url"]
    if not reads or any(obs.status is ExecutionStatus.OK for obs in reads):
        return None
    return "Verdiğiniz bağlantıdaki içerikten kullanılabilir bir veri çıkaramadım."


def search_trail_tr(observations: list[AgentObservation]) -> str | None:
    """Bu run'da gerçekten yapılan aramaların kısa anlatımı; hiç arama
    yapılmadıysa `None`."""

    sentences = [
        sentence
        for sentence in (
            _catalog_sentence(observations),
            _web_search_sentence(observations),
            _web_url_sentence(observations),
        )
        if sentence
    ]
    return " ".join(sentences) if sentences else None
