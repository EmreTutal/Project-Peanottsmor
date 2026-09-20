"""Which source a phrase the catalog does not hold may be fetched from.

The catalog answers "is this series registered". When it is not, something has
to decide where the series could come from, and that decision is the one place
an adaptive agent is most tempted to guess. So it does not guess: the mapping
from a phrase to a source, a dataset and a series code is declared in
`config/catalog/source_routing.v1.json` and nothing else may invent one. A
phrase no route claims is refused, which is a smaller failure than a number
fetched from a source nobody chose.

Loading is strict, for the reason `catalog/loader.py` is strict. A routing file
that cannot be read is not "no routes": silently returning none turns a broken
config into `source_not_mapped`, which blames the question for a defect in our
repository.

Ambiguity is settled the way `resolve_series` settles it. Two routes that match
*equally well* are a question for the user; a route that merely also matched, far
below the best one, is not. Counting matches instead of comparing them would ask
the user to choose every time a generic word grazed a second route.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from ..contracts import Frequency, MeasureType
from .loader import CatalogError
from .resolve import fold

ROUTING_CONFIG_RELATIVE = Path("config") / "catalog" / "source_routing.v1.json"

#: How far below the best score a candidate may sit and still count as "equally
#: good". Mirrors the catalog's own rule: ties are asked about, near-misses are
#: not.
_TIE_EPSILON = 1e-9


class SourceRoute(BaseModel):
    """Deterministic routing mapping for acquiring an uncatalogued series."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    route_id: str
    tokens: tuple[str, ...]
    source_id: str
    dataset_id: str
    series_codes: tuple[str, ...]
    target_series_id: str
    series_name: str
    target_frequency: Frequency = Frequency.MONTHLY
    unit: str = "unit"
    stock_or_flow: MeasureType = MeasureType.FLOW
    aliases: tuple[str, ...] = ()
    #: The window this route is fetched over, in whole ISO months. Declared per
    #: route rather than hardcoded in the orchestrator, because how far back a
    #: series is worth pulling is a property of the series.
    fetch_start_month: str
    fetch_end_month: str
    #: Whether a person has confirmed that `series_codes` really is the series
    #: `series_name` claims. Required, with no default: a route nobody checked
    #: is the shape of "sourced and wrong" -- an authoritative fetch of the
    #: wrong series, published under a name that reads correctly.
    verified: bool


class ScoredRoute(BaseModel):
    """One candidate route and how strongly the phrase matched it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    route: SourceRoute
    score: float


def load_source_routes(repo_root: Path) -> list[SourceRoute]:
    """Every declared route, or a typed refusal naming what is wrong."""

    config_path = repo_root / ROUTING_CONFIG_RELATIVE
    if not config_path.is_file():
        raise CatalogError(
            f"Kaynak yönlendirme kaydi bulunamadi: {ROUTING_CONFIG_RELATIVE.as_posix()}"
        )
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CatalogError(f"Kaynak yönlendirme kaydi okunamadi: {exc}") from exc
    if not isinstance(data, dict):
        raise CatalogError("Kaynak yönlendirme kaydi bir JSON nesnesi degil")

    raw_routes = data.get("routes")
    if not isinstance(raw_routes, list):
        raise CatalogError("Kaynak yönlendirme kaydinda routes listesi yok")

    routes: list[SourceRoute] = []
    seen: set[str] = set()
    for index, item in enumerate(raw_routes):
        if not isinstance(item, dict):
            raise CatalogError(f"{index}. yönlendirme bir JSON nesnesi degil")
        window = item.get("fetch_window") or {}
        payload = {
            key: value for key, value in item.items() if not key.startswith("_")
        }
        payload.pop("fetch_window", None)
        payload["fetch_start_month"] = str(window.get("start_month", "")).strip()
        payload["fetch_end_month"] = str(window.get("end_month", "")).strip()
        try:
            route = SourceRoute.model_validate(payload)
        except ValidationError as exc:
            route_id = item.get("route_id", f"#{index}")
            raise CatalogError(
                f"{route_id} yönlendirmesi okunamadi: {exc.error_count()} alan hatasi"
            ) from exc
        if route.route_id in seen:
            raise CatalogError(f"Yinelenen yönlendirme kimligi: {route.route_id}")
        seen.add(route.route_id)
        routes.append(route)

    return routes


def score_source_routes(repo_root: Path, phrase: str) -> list[ScoredRoute]:
    """Candidate routes for a miss, best first, each with its match strength.

    Matching reads only the declared tokens and aliases, folded the same way the
    catalog folds a phrase, so the same question always routes the same way and
    the routing can be replayed from the config file alone.
    """

    folded_phrase = fold(phrase)
    phrase_tokens = set(folded_phrase.split())
    if not phrase_tokens:
        return []

    scored: list[ScoredRoute] = []
    for route in load_source_routes(repo_root):
        score = 0.0
        for token in route.tokens:
            token_folded = fold(token)
            token_parts = set(token_folded.split())
            if token_parts and token_parts <= phrase_tokens:
                score += 2.0 * len(token_parts)
            elif token_folded and token_folded in folded_phrase:
                score += 1.0
        for alias in route.aliases:
            alias_folded = fold(alias)
            alias_parts = set(alias_folded.split())
            if alias_parts and alias_parts <= phrase_tokens:
                score += 3.0 * len(alias_parts)
            elif alias_folded and alias_folded in folded_phrase:
                score += 1.5
        if score > 0.0:
            scored.append(ScoredRoute(route=route, score=score))

    scored.sort(key=lambda item: (-item.score, item.route.route_id))
    return scored


def best_source_routes(repo_root: Path, phrase: str) -> list[SourceRoute]:
    """The verified routes that matched the phrase equally best, or none.

    One route back means the routing is settled. More than one means the phrase
    matched them *equally*, which is the only case worth asking the user about.
    Unverified routes are not candidates at all; `unverified_matches` reports
    them so a run can say the route exists but has not been checked.
    """

    scored = [item for item in score_source_routes(repo_root, phrase) if item.route.verified]
    if not scored:
        return []
    best = scored[0].score
    return [item.route for item in scored if best - item.score <= _TIE_EPSILON]


def unverified_matches(repo_root: Path, phrase: str) -> list[SourceRoute]:
    """Routes the phrase matched that nobody has confirmed the codes for."""

    return [
        item.route
        for item in score_source_routes(repo_root, phrase)
        if not item.route.verified
    ]


def find_source_routes(repo_root: Path, phrase: str) -> list[SourceRoute]:
    """Every matching route, best first. Prefer `best_source_routes` for routing."""

    return [item.route for item in score_source_routes(repo_root, phrase)]
