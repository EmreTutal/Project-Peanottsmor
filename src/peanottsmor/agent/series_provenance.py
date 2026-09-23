"""Where each series the run read came from, and the sentence that says so.

`lakehouse` accepts any registered id; that stays (Goal_Uygulama_Plani.md
T04.4). What changes is that the choice is never invisible: every id the run
read is classified from the same run's catalog searches, deterministically,
and every class except a clean `exact` produces a fixed Turkish sentence for
the answer. The model does not write that sentence and cannot suppress it.

Classes, strongest evidence first:

- `exact`: a search's `exact` winner, found by the user's phrase or a
  reviewed synonym;
- `default`: the same, but the winner was a BDDK variant chosen by the T04.2
  default because the phrase named no bank group or column;
- `alternative`: found only through a query the model wrote;
- `candidate`: picked from the candidates an `ambiguous` search showed, or a
  different variant of a shown BDDK item;
- `unsearched`: never shown by any search.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from ..contracts import ExecutionStatus
from .contracts import AgentObservation, SeriesProvenance, SeriesSelection

__all__ = [
    "SearchRecord",
    "SeriesProvenance",
    "ShownCandidate",
    "classify_series",
    "item_key",
    "search_record",
    "selection_note_tr",
    "selection_sentence_tr",
    "series_selections",
]

_BDDK_ITEM = re.compile(r"^(bddk\.monthly\.[0-9a-f]+)\.")
#: `catalog search`'s `exact_kaynagi`, back to the merge's origin.
_EXACT_ORIGINS = {"esanlam": "synonym", "alternatif": "alternative"}
_DEFAULT_PREFIX = "varsayilan boyut: "
_MAX_REASON_CHARS = 300


@dataclass(frozen=True)
class ShownCandidate:
    """One candidate a search showed the model."""

    series_id: str
    #: True when only the model's alternative queries found it.
    alternative_only: bool = False


@dataclass(frozen=True)
class SearchRecord:
    """What one catalog search concluded, reduced to what provenance needs."""

    verdict: str
    shown: tuple[ShownCandidate, ...] = ()
    #: `user`, `synonym` or `alternative` when the verdict is `exact`.
    exact_origin: str | None = None
    #: The T04.2 default picked the exact winner's variant.
    defaulted: bool = False

    @property
    def exact_id(self) -> str | None:
        return self.shown[0].series_id if self.verdict == "exact" and self.shown else None


def item_key(series_id: str) -> str:
    """BDDK variants of one item share a key; any other series is its own item."""

    match = _BDDK_ITEM.match(series_id)
    return match.group(1) if match else series_id


def classify_series(series_id: str, searches: Sequence[SearchRecord]) -> SeriesProvenance:
    """The strongest class any of the run's searches gives `series_id`."""

    exact = [search for search in searches if search.exact_id == series_id]
    clean = [search for search in exact if search.exact_origin != "alternative"]
    if clean:
        return "exact" if any(not search.defaulted for search in clean) else "default"
    if exact:
        return "alternative"

    shown = [
        candidate
        for search in searches
        for candidate in search.shown
        if candidate.series_id == series_id
    ]
    if shown:
        return "alternative" if all(candidate.alternative_only for candidate in shown) else "candidate"

    key = item_key(series_id)
    if key != series_id and any(
        item_key(candidate.series_id) == key for search in searches for candidate in search.shown
    ):
        return "candidate"
    return "unsearched"


def selection_sentence_tr(
    provenance: SeriesProvenance,
    name_tr: str,
    *,
    other_names_tr: Sequence[str] = (),
    default_tr: str = "",
) -> str | None:
    """The answer's sentence for one series; `None` for a clean `exact`.

    `other_names_tr` are the other candidates shown (at most three are named),
    `default_tr` the applied default ("Sektör, Toplam").
    """

    closing = "Başka bir seriyi kastettiyseniz belirtin."
    if provenance == "exact":
        return None
    if provenance == "default":
        applied = f" ({default_tr})" if default_tr else ""
        return (
            f"{name_tr} kullanıldı; soruda banka grubu ya da kolon belirtilmediği için "
            f"varsayılan{applied} alındı. Başka bir grup ya da kolonu kastettiyseniz belirtin."
        )
    if provenance == "alternative":
        return (
            f"Sorudaki ifade katalogda doğrudan eşleşmedi; {name_tr} alternatif bir "
            f"aramayla bulunup kullanıldı. {closing}"
        )
    if provenance == "candidate":
        others = [name for name in other_names_tr if name != name_tr][:3]
        listed = f" (diğer adaylar: {', '.join(others)})" if others else ""
        return f"Soru birden fazla seriye uyuyordu; {name_tr} kullanıldı{listed}. {closing}"
    return f"{name_tr}, katalog aramasında gösterilmeden doğrudan seçildi. {closing}"


# -- from the run's own observations -------------------------------------------


def _rows(summary: Mapping[str, object]) -> list[Mapping[str, object]]:
    rows = summary.get("results")
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, Mapping) and isinstance(row.get("id"), str)]


def search_record(summary: Mapping[str, object]) -> SearchRecord | None:
    """What a `catalog search` digest showed the model; `None` for anything else.

    Read from the digest, not the full result: a candidate the one-KiB budget
    left out was never shown, so choosing it is not choosing a shown one.
    """

    if summary.get("operation") != "search" or not isinstance(summary.get("verdict"), str):
        return None
    origins = summary.get("sorgu_kaynaklari")
    origins = origins if isinstance(origins, list) else []

    def alternative_only(row: Mapping[str, object]) -> bool:
        found = row.get("bulan")
        if not isinstance(found, list) or not found:
            return False
        return all(
            isinstance(index, int)
            and 0 <= index < len(origins)
            and str(origins[index]).startswith("alternatif")
            for index in found
        )

    rows = _rows(summary)
    verdict = str(summary["verdict"])
    exact_origin = None
    if verdict == "exact":
        exact_origin = _EXACT_ORIGINS.get(str(summary.get("exact_kaynagi")), "user")
    return SearchRecord(
        verdict=verdict,
        shown=tuple(ShownCandidate(str(row["id"]), alternative_only(row)) for row in rows),
        exact_origin=exact_origin,
        defaulted=verdict == "exact" and bool(rows) and "varsayilan" in rows[0],
    )


def _searches(
    observations: Sequence[AgentObservation],
) -> list[tuple[SearchRecord, list[Mapping[str, object]]]]:
    found: list[tuple[SearchRecord, list[Mapping[str, object]]]] = []
    for observation in observations:
        if observation.action != "catalog" or observation.status in (
            ExecutionStatus.INVALID,
            ExecutionStatus.ERROR,
        ):
            continue
        record = search_record(observation.summary)
        if record is not None:
            found.append((record, _rows(observation.summary)))
    return found


def _reason(text: object) -> tuple[str | None, bool]:
    """The model's reason as the trace keeps it, and whether it was withheld.

    The reason never reaches the answer; a digit in it is still not shown,
    because the UI must not display a number no tool produced.
    """

    if not isinstance(text, str) or not text.strip():
        return None, False
    reason = " ".join(text.split())[:_MAX_REASON_CHARS]
    if any(character.isdigit() for character in reason):
        return None, True
    return reason, False


def series_selections(
    arguments: Mapping[str, object],
    observations: Sequence[AgentObservation],
    *,
    lookup_names_tr: Callable[[frozenset[str]], Mapping[str, str]],
) -> tuple[SeriesSelection, ...]:
    """Classify every id a `lakehouse` call named, from the run's earlier searches.

    `arguments` are the call's own; `observations` the steps before it.
    Names come from the rows the searches showed; `lookup_names_tr` is asked
    only for ids no search showed, since reading the catalog is not free.
    """

    series_ids = arguments.get("series_ids")
    if not isinstance(series_ids, (list, tuple)):
        return ()
    wanted = tuple(dict.fromkeys(str(value) for value in series_ids))
    searches = _searches(observations)
    records = [record for record, _ in searches]
    reason, withheld = _reason(arguments.get("selection_reason_tr"))
    # A digest shortens long names ("…"); the answer names the series in full.
    names_tr: dict[str, str] = {
        str(row["id"]): str(row["ad"])
        for _, rows in searches
        for row in rows
        if isinstance(row.get("ad"), str) and not str(row["ad"]).endswith("…")
    }
    missing = frozenset(series_id for series_id in wanted if series_id not in names_tr)
    if missing:
        names_tr.update(lookup_names_tr(missing))

    selections: list[SeriesSelection] = []
    for series_id in wanted:
        provenance = classify_series(series_id, records)
        name = names_tr.get(series_id, series_id)
        others: list[str] = []
        default_tr = ""
        key = item_key(series_id)
        for record, rows in searches:
            if not any(item_key(candidate.series_id) == key for candidate in record.shown):
                continue
            others.extend(
                str(row.get("ad") or row["id"]) for row in rows if item_key(str(row["id"])) != key
            )
            if record.exact_id == series_id and record.defaulted:
                # "banka grubu=sektor, kolon=toplam" reads as "banka grubu: sektor, ...".
                default_tr = (
                    str(rows[0].get("varsayilan", ""))
                    .removeprefix(_DEFAULT_PREFIX)
                    .replace("=", ": ")
                )
        selections.append(
            SeriesSelection(
                series_id=series_id,
                provenance=provenance,
                name_tr=name,
                selection_reason_tr=reason,
                reason_withheld=withheld,
                sentence_tr=selection_sentence_tr(
                    provenance,
                    name,
                    other_names_tr=list(dict.fromkeys(others)),
                    default_tr=default_tr,
                ),
            )
        )
    return tuple(selections)


def selection_note_tr(observations: Sequence[AgentObservation]) -> str | None:
    """The answer's selection sentences, once each, in the order series were read."""

    sentences = dict.fromkeys(
        selection.sentence_tr
        for observation in observations
        for selection in observation.series_selections
        if selection.sentence_tr
    )
    return " ".join(sentences) if sentences else None
