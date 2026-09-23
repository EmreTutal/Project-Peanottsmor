"""The `catalog` tool: bounded discovery over the registered series catalog.

`Goal_Uygulama_Plani.md` P02 item 1: `catalog.search(query, limit)` and
`catalog.describe(ids)` wrap the existing discovery/resolve functions, and the
undiscovered catalog is never put into the prompt every turn. `search` goes
through `lakehouse/discovery.py::discover_series` -- the same resolver the
`lakehouse` tool binds queries with -- so a candidate the model is shown is
one `lakehouse` can actually fetch. `describe` returns a named few in full.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal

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
#: The user's phrase plus at most this many model wordings: three phrases.
MAX_ALTERNATIVES = 2

#: How the summary names where a query form came from (`sorgu_kaynaklari`).
FORM_ORIGINS_TR = {
    "user": "kullanici",
    "synonym": "esanlam",
    "alternative": "alternatif",
    "alternative_synonym": "alternatif_esanlam",
}


class CatalogToolRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    operation: Literal["search", "describe"]
    query: str | None = Field(default=None, min_length=2, max_length=300)
    #: T04.4: the model's own wordings of the same concept (a synonym, the
    #: catalog's term). Resolved beside `query`; the merge is by rule, never
    #: by comparing scores across phrases.
    alternatives: tuple[Annotated[str, Field(min_length=2, max_length=300)], ...] = Field(
        default=(), max_length=MAX_ALTERNATIVES
    )
    limit: int = Field(default=DEFAULT_SEARCH_RESULTS, ge=1, le=MAX_SEARCH_RESULTS)
    series_ids: tuple[str, ...] = Field(default=(), max_length=MAX_DESCRIBE_IDS)
    #: Optional deterministic narrowing for `search`; never a ranking hint.
    start_month: str | None = Field(default=None, pattern=MONTH_PATTERN)
    end_month: str | None = Field(default=None, pattern=MONTH_PATTERN)
    source: str | None = Field(default=None, min_length=1, max_length=30)
    frequency: Frequency | None = None
    datagroup: str | None = Field(default=None, min_length=1, max_length=100)
    status: CatalogStatus | None = None

    @model_validator(mode="after")
    def _validate_operation_fields(self) -> "CatalogToolRequest":
        if self.operation == "search" and not self.query:
            raise ValueError("search requires query")
        if self.operation == "describe" and not self.series_ids:
            raise ValueError("describe requires series_ids")
        if self.operation != "search" and self.alternatives:
            raise ValueError("alternatives yalniz search icindir")
        if (self.start_month is None) != (self.end_month is None):
            raise ValueError("start_month ve end_month birlikte verilmelidir")
        if self.start_month is not None and self.start_month > self.end_month:
            raise ValueError("start_month end_month'dan sonra olamaz")
        return self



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


def _candidate_row(
    item: DiscoveryCandidate, *, several_forms: bool = False, name_clash: bool = False
) -> dict[str, object]:
    """The same keys `catalog_lookup._projection` uses, so both operations read alike.

    A BDDK item row also says which bank groups and columns the item has and
    which default was applied (T04.2); its `id` is the variant shown, so a
    different group or column is a different id the model can ask for. The
    name already carries table and item, and the digest must fit one KiB, so
    an item present for every group says `hepsi` instead of listing them.
    When the search resolved several forms, `bulan` lists the indices (into
    the summary's `sorgular`) of the forms that found the row (T04.4).
    When another candidate carries the same name, `tanim` gives the
    description that tells them apart: EVDS publishes "Taşıt Kredisi (TL,
    Stok, %)" both as a bank interest rate and as a participation-bank profit
    rate, and the data group code alone does not say which is which.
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
    # Only what departs from the common case is written: nearly every row is
    # `ready`, a BDDK row has no data group, and those bytes on every row cost
    # a whole candidate of the one-KiB digest. No `durum` means `ready`.
    if item.status is not CatalogStatus.READY:
        row["durum"] = item.status.value
    if item.datagroup_code is not None:
        row["veri_grubu"] = item.datagroup_code
    if item.item_tr is not None:
        row["gruplar"] = "hepsi" if item.all_groups else list(item.groups)
        row["kolonlar"] = list(item.columns)
    if item.default_tr is not None:
        row["varsayilan"] = item.default_tr
    if name_clash and item.description_tr:
        row["tanim"] = item.description_tr
    if several_forms:
        row["bulan"] = list(item.found_by)
    return row


def _name_key(name: str) -> str:
    return "".join(name.casefold().split())


def _search_summary(
    discovery: DiscoveryResult,
    rows: tuple[dict[str, object], ...],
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
    if discovery.semantic_only:
        summary["yalniz_anlamsal"] = True
    # T04.4. Each key appears only when it says something, so a plain
    # one-phrase search reads exactly as before.
    if len(discovery.forms) > 1:
        summary["sorgular"] = [form.text for form in discovery.forms]
        summary["sorgu_kaynaklari"] = [FORM_ORIGINS_TR[form.origin] for form in discovery.forms]
        unused = {
            str(index): form.dropped_tr
            for index, form in enumerate(discovery.forms)
            if form.dropped_tr is not None
        }
        if unused:
            summary["kullanilmayan_sorgular"] = unused
    if discovery.exact_origin not in (None, "user"):
        summary["exact_kaynagi"] = FORM_ORIGINS_TR[discovery.exact_origin]
    if discovery.measure_hints:
        summary["olcu_ipucu"] = list(discovery.measure_hints)
    if discovery.definition_differs:
        summary["tanim_farki"] = True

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
        discovery = discover_series(
            repo_root,
            request.query or "",
            period=period,
            source=request.source,
            frequency=request.frequency,
            datagroup=request.datagroup,
            status_filter=(request.status,) if request.status is not None else None,
            top_k=request.limit,
            catalog=catalog,
            alternatives=request.alternatives,
            semantic=semantic,
        )
        several_forms = len(discovery.forms) > 1
        name_counts = Counter(_name_key(item.name_tr) for item in discovery.candidates)
        rows = tuple(
            _candidate_row(
                item,
                several_forms=several_forms,
                name_clash=name_counts[_name_key(item.name_tr)] > 1,
            )
            for item in discovery.candidates
        )
        held["rows"] = rows
        held["discovery"] = discovery
        status = (
            ExecutionStatus.OK if discovery.verdict == "exact" else ExecutionStatus.INCONCLUSIVE
        )
        summary = _search_summary(discovery, rows)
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

