"""The `catalog` tool: bounded discovery over the registered series catalog.

`Goal_Uygulama_Plani.md` P02 item 1: `catalog.search(query, limit)` and
`catalog.describe(ids)` wrap the existing discovery/resolve functions, and the
undiscovered catalog is never put into the prompt every turn. `search` goes
through `lakehouse/discovery.py::discover_series` -- the same resolver the
`lakehouse` tool binds queries with -- so a candidate the model is shown is
one `lakehouse` can actually fetch. `describe` returns a named few in full.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..contracts import CatalogStatus, ExecutionStatus, Frequency, SeriesMeta, ToolResult
from ..lakehouse.discovery import DiscoveryCandidate, DiscoveryResult, discover_series
from .boundary import SUMMARY_BYTE_LIMIT, ToolOutcome, call_tool, summary_bytes
from .catalog_lookup import describe_catalog

if TYPE_CHECKING:
    from ..catalog.embedding import SemanticSearch

TOOL_NAME = "catalog"
MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"

#: A search returning more than this has no legitimate single-turn use and
#: only grows what the model has to read before picking one.
MAX_SEARCH_RESULTS = 10
DEFAULT_SEARCH_RESULTS = 3
#: `describe` is for a few already-named ids, not a second way to list everything.
MAX_DESCRIBE_IDS = 10
#: Phrasings one `search` may carry (`query` plus `queries`, deduplicated).
MAX_SEARCH_QUERIES = 4


class CatalogToolRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    operation: Literal["search", "describe"]
    query: str | None = Field(default=None, min_length=2, max_length=300)
    #: T04.4 (a): several phrasings of one need -- the plain form, a synonym,
    #: the catalog's own wording -- searched in one call and merged. It widens
    #: recall without a second turn; it never lowers the bar for `exact`.
    queries: tuple[str, ...] = Field(default=(), max_length=MAX_SEARCH_QUERIES)
    limit: int = Field(default=DEFAULT_SEARCH_RESULTS, ge=1, le=MAX_SEARCH_RESULTS)
    series_ids: tuple[str, ...] = Field(default=(), max_length=MAX_DESCRIBE_IDS)
    #: Optional deterministic narrowing for `search`; never a ranking hint.
    start_month: str | None = Field(default=None, pattern=MONTH_PATTERN)
    end_month: str | None = Field(default=None, pattern=MONTH_PATTERN)
    source: str | None = Field(default=None, min_length=1, max_length=30)
    frequency: Frequency | None = None

    @model_validator(mode="after")
    def _validate_operation_fields(self) -> "CatalogToolRequest":
        if self.operation == "search" and not self.query and not self.queries:
            raise ValueError("search requires query")
        if any(len(item.strip()) < 2 or len(item) > 300 for item in self.queries):
            raise ValueError("queries items must be 2-300 characters")
        if len(self.phrases) > MAX_SEARCH_QUERIES:
            raise ValueError(f"search at most {MAX_SEARCH_QUERIES} phrasings")
        if self.operation == "describe" and not self.series_ids:
            raise ValueError("describe requires series_ids")
        if (self.start_month is None) != (self.end_month is None):
            raise ValueError("start_month ve end_month birlikte verilmelidir")
        if self.start_month is not None and self.start_month > self.end_month:
            raise ValueError("start_month end_month'dan sonra olamaz")
        return self


    @property
    def phrases(self) -> tuple[str, ...]:
        """`query` then `queries`, each once, in the order given."""

        seen: dict[str, None] = {}
        for item in ((self.query,) if self.query else ()) + self.queries:
            seen.setdefault(item.strip(), None)
        return tuple(seen)


@dataclass(frozen=True)
class CatalogCall:
    result: ToolResult
    rows: tuple[dict[str, object], ...] = ()
    discovery: DiscoveryResult | None = None


#: A resolver reason longer than this is a list of every tied series name --
#: the candidates themselves already carry those names.
_REASON_MAX_CHARS = 200
_SHORT_REASONS_TR = {
    "ambiguous": "Birden fazla kayıtlı seri eşit derecede uyuyor; ayrımı netleştiren bir sorgu gerekir.",
    "blocked": "Eşleşen seri şu an kullanılabilir durumda değil.",
    "none": "Sorguya uyan kayıtlı bir seri bulunamadı.",
}


_MAX_CANDIDATE_NAME = 64


def _short_name(name: str) -> str:
    return name if len(name) <= _MAX_CANDIDATE_NAME else name[: _MAX_CANDIDATE_NAME - 1] + "…"


def _candidate_row(item: DiscoveryCandidate) -> dict[str, object]:
    """The same keys `catalog_lookup._projection` uses, so both operations read alike.

    A BDDK item row also says which bank groups and columns the item has and
    which default was applied (T04.2); its `id` is the variant shown, so a
    different group or column is a different id the model can ask for. The
    name already carries table and item, and the digest must fit one KiB, so
    an item present for every group says `hepsi` instead of listing them.
    """

    row: dict[str, object] = {
        "id": item.series_id,
        # Long EVDS hierarchy paths let only two candidates fit the digest;
        # the id is exact and `describe` returns the full name.
        "ad": _short_name(item.name_tr),
        "birim": item.unit,
        "kaynak": item.source,
        "frekans": item.frequency.value,
        "olcu_tipi": item.measure_type.value,
        "kapsam": f"{item.coverage_start or '?'}..{item.coverage_end or '?'}",
        "skor": item.score,
    }
    if item.item_tr is not None:
        row["gruplar"] = "hepsi" if item.all_groups else list(item.groups)
        row["kolonlar"] = list(item.columns)
    if item.default_tr is not None:
        row["varsayilan"] = item.default_tr
    return row


def _search_summary(
    discovery: DiscoveryResult,
    rows: tuple[dict[str, object], ...],
    extra: dict[str, object] | None = None,
) -> dict[str, object]:
    """The model-facing digest, built to fit `SUMMARY_BYTE_LIMIT`.

    The boundary drops an oversized summary whole, and measured live an
    ambiguous search over the BDDK monthly backfill produced 1.9-2.5 KB: five
    long Turkish names plus a reason listing every tied series. The agent then
    saw no candidate at all. So candidates are added best-first only while the
    digest still fits, and any left out are counted in
    `omitted_candidate_count` -- never trimmed silently.
    """

    reason = discovery.reason_tr
    if reason and len(reason) > _REASON_MAX_CHARS:
        reason = _SHORT_REASONS_TR.get(discovery.verdict, reason[:_REASON_MAX_CHARS])
    summary: dict[str, object] = {
        "operation": "search",
        "verdict": discovery.verdict,
        "result_count": len(rows),
        "results": [],
        "requires_confirmation": discovery.requires_confirmation,
    }
    if reason:
        summary["reason_tr"] = reason
    # Anything else the digest carries is added before candidates are
    # fitted, so the byte budget accounts for it (a late addition once
    # pushed a multi-phrase search over the limit and dropped it whole).
    summary.update(extra or {})

    shown: list[dict[str, object]] = []
    for row in rows:
        trial = {
            **summary,
            "results": [*shown, row],
            "omitted_candidate_count": len(rows) - len(shown) - 1,
        }
        if summary_bytes(trial) > SUMMARY_BYTE_LIMIT:
            break
        shown.append(row)
    summary["results"] = shown
    omitted = len(rows) - len(shown)
    if omitted:
        summary["omitted_candidate_count"] = omitted
    return summary


def run_catalog(
    request: CatalogToolRequest,
    *,
    catalog: tuple[SeriesMeta, ...],
    repo_root: Path,
    semantic: "SemanticSearch | None" = None,
) -> CatalogCall:
    """Search or describe the current catalogue; no table or external request is produced.

    `semantic` (T04.3) adds embedding-ranked candidates to a search the words
    alone could not settle; it never turns a verdict `exact`.
    """

    held: dict[str, object] = {}

    def handler() -> ToolOutcome:
        if request.operation == "describe":
            rows = describe_catalog(request.series_ids, catalog=catalog)
            held["rows"] = rows
            return ToolOutcome(
                summary={
                    "operation": "describe",
                    "result_count": len(rows),
                    "results": list(rows),
                },
                status=ExecutionStatus.OK,
                sources=tuple(catalog_source(str(row["id"])) for row in rows if row.get("id")),
            )

        period = (
            (request.start_month, request.end_month)
            if request.start_month is not None and request.end_month is not None
            else None
        )
        per_phrase = [
            (
                phrase,
                discover_series(
                    repo_root,
                    phrase,
                    period=period,
                    source=request.source,
                    frequency=request.frequency,
                    status_filter=(CatalogStatus.READY,),
                    top_k=request.limit,
                    semantic=semantic,
                ),
            )
            for phrase in request.phrases
        ]
        discovery = merge_discoveries(per_phrase, limit=request.limit)
        rows = tuple(_candidate_row(item) for item in discovery.candidates)
        held["rows"] = rows
        held["discovery"] = discovery
        status = (
            ExecutionStatus.OK if discovery.verdict == "exact" else ExecutionStatus.INCONCLUSIVE
        )
        extra = (
            {
                "sorgular": [
                    {"sorgu": phrase[:60], "verdict": result.verdict}
                    for phrase, result in per_phrase
                ]
            }
            if len(per_phrase) > 1
            else None
        )
        summary = _search_summary(discovery, rows, extra)
        # The catalog entry a resolved search bound to is this step's evidence
        # (traceability: which registered series the answer rests on).
        sources = (
            (catalog_source(str(rows[0]["id"])),) if discovery.verdict == "exact" and rows else ()
        )
        return ToolOutcome(summary=summary, status=status, sources=sources)

    result = call_tool(TOOL_NAME, handler)
    discovery = held.get("discovery")
    return CatalogCall(
        result=result,
        rows=held.get("rows", ()) if result.status is not ExecutionStatus.ERROR else (),
        discovery=discovery if isinstance(discovery, DiscoveryResult) else None,
    )


#: How a catalog entry is cited as a source: not a URL, a registered series.
CATALOG_SOURCE_PREFIX = "katalog:"


def catalog_source(series_id: str) -> str:
    return f"{CATALOG_SOURCE_PREFIX}{series_id}"


_VERDICT_RANK = {"exact": 0, "ambiguous": 1, "blocked": 2, "none": 3}


def merge_discoveries(
    per_phrase: list[tuple[str, DiscoveryResult]], *, limit: int
) -> DiscoveryResult:
    """One result for several phrasings of the same need.

    The verdict is the best any phrasing reached, but `exact` survives only
    when every exact phrasing names the same series: two phrasings resolving
    exactly to different series is itself an ambiguity. Candidates are the
    union, the exact winner first, then by score, each id once.
    """

    if len(per_phrase) == 1:
        return per_phrase[0][1]
    exact_ids = {
        result.candidates[0].series_id
        for _phrase, result in per_phrase
        if result.verdict == "exact" and result.candidates
    }
    best = min(per_phrase, key=lambda item: _VERDICT_RANK[item[1].verdict])[1]
    verdict = best.verdict
    reason = best.reason_tr
    if len(exact_ids) > 1:
        verdict = "ambiguous"
        reason = "Farklı ifadeler farklı serilere tam eşleşti; ayrım gerekir."
    candidates: dict[str, DiscoveryCandidate] = {}
    ordered = sorted(
        (candidate for _phrase, result in per_phrase for candidate in result.candidates),
        key=lambda item: (item.series_id not in exact_ids, -item.score, item.series_id),
    )
    for candidate in ordered:
        candidates.setdefault(candidate.series_id, candidate)
    return DiscoveryResult(
        query_sha256=best.query_sha256,
        verdict=verdict,
        candidates=tuple(candidates.values())[:limit],
        requires_confirmation=any(result.requires_confirmation for _p, result in per_phrase),
        reason_tr=reason if verdict != "exact" else "",
    )
