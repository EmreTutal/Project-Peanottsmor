"""Score the resolver against a reviewed phrase set (T04.0).

One module does the scoring so the offline regression gate and the full-catalog
measurement script cannot count differently. It reads phrases and labels, calls
`resolve_series` for the verdict and `rank_series` for the ranking, and never
changes either. Both go through the reviewed synonym forms exactly as
`catalog search` does (`query_expansion.resolve_forms`, T04.4), so the gate
measures what the planner sees.

What counts, and why:

* A wrong `exact` is the costly failure: the planner would fetch a plausible,
  sourced, wrong series. Any `exact` on a `multi_series`, `derived` or `none`
  phrase is wrong by definition -- no single series answers it.
* A correct `exact` must also be executable: the series is `ready` and has a
  data binding. A catalog row with metadata alone may count for top-k, since
  it names the right thing, but a run bound to it would have nothing to read.
* Top-k is only defined for `series` and `acceptable_series` phrases. It is a
  full-catalog metric; on a slice the ranking is truncated by construction.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..contracts import SeriesCandidate, SeriesMeta
from .query_expansion import resolve_forms
from .resolve import rank_series, resolve_series

if TYPE_CHECKING:
    from .bank_groups import BankGroupVocabulary
    from .bddk_structure import BddkStructure

PhraseCategory = Literal["series", "acceptable_series", "multi_series", "derived", "none"]
#: Categories that name one series to find; top-k and a correct `exact` apply.
SINGLE_TARGET = frozenset({"series", "acceptable_series"})
TOP_K = (1, 5, 10)


class PhraseCase(BaseModel):
    """One reviewed phrase and what a correct resolution looks like."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    group: str = Field(min_length=1)
    phrase: str = Field(min_length=1)
    category: PhraseCategory
    #: `series`/`acceptable_series`: any one is correct. `multi_series`: all are needed.
    expected: tuple[str, ...] = ()
    #: `derived` only: the series a computation would combine.
    components: tuple[str, ...] = ()
    #: The preferred target among verified-equivalent `acceptable_series`.
    canonical: str | None = None
    note_tr: str = ""

    @model_validator(mode="after")
    def _labels_match_category(self) -> "PhraseCase":
        if self.category == "series" and len(self.expected) != 1:
            raise ValueError(f"{self.id}: series tam bir hedef ister")
        if self.category in ("acceptable_series", "multi_series") and len(self.expected) < 2:
            raise ValueError(f"{self.id}: {self.category} en az iki hedef ister")
        if self.category == "derived" and (self.expected or len(self.components) < 2):
            raise ValueError(f"{self.id}: derived hedef degil en az iki bilesen ister")
        if self.category == "none" and (self.expected or self.components):
            raise ValueError(f"{self.id}: none hedef tasimaz")
        if self.category != "derived" and self.components:
            raise ValueError(f"{self.id}: components yalniz derived icindir")
        if self.canonical is not None and self.canonical not in self.expected:
            raise ValueError(f"{self.id}: canonical hedeflerden biri olmali")
        return self

    @property
    def targets(self) -> tuple[str, ...]:
        return self.expected or self.components


class PhraseSuite(BaseModel):
    """The reviewed phrase set and the failures it is known to have today."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0"]
    suite_id: str
    review_status: Literal["draft", "reviewed"]
    cases: tuple[PhraseCase, ...]
    #: Case ids that resolve to a wrong `exact` today. The gate fails on any
    #: other; a fix removes its id here so it cannot silently come back.
    known_false_exact: tuple[str, ...] = ()
    #: Case ids with a target that resolve to `none` today.
    known_unexpected_none: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _ids_are_unique_and_known(self) -> "PhraseSuite":
        ids = [case.id for case in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("Tekrarlanan case id")
        unknown = (set(self.known_false_exact) | set(self.known_unexpected_none)) - set(ids)
        if unknown:
            raise ValueError(f"Bilinen hata listesinde olmayan case: {sorted(unknown)}")
        return self


class PhraseOutcome(BaseModel):
    """What the resolver did with one phrase, judged against its labels."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    category: PhraseCategory
    verdict: str
    exact_series_id: str | None
    #: 1-based rank of the best-placed target; `None` if no target scored or
    #: the category has no single target.
    target_rank: int | None
    ranked_count: int
    false_exact: bool
    correct_exact: bool
    #: `exact` on a labelled target that is not `ready` or has no data binding.
    exact_not_executable: bool
    unexpected_none: bool


class PhraseMetrics(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    cases: int
    single_target_cases: int
    top_k_hits: dict[str, int]
    correct_exact: int
    exact_not_executable: int
    false_exact: int
    unexpected_none: int
    none_cases: int
    none_correct: int


def evaluate_case(
    case: PhraseCase,
    *,
    catalog: tuple[SeriesMeta, ...],
    bank_groups: "BankGroupVocabulary | None",
    executable: Callable[[str], bool],
    structure: "BddkStructure | None" = None,
) -> PhraseOutcome:
    """Resolve and rank one phrase and judge the result against its labels.

    `structure` reaches the verdict only; the ranking stays at series level.
    """

    merged = resolve_forms(
        case.phrase,
        resolve=partial(
            resolve_series, catalog=catalog, bank_groups=bank_groups, structure=structure
        ),
    )
    resolution = merged.resolution
    exact_id = (
        resolution.candidates[0].series_id
        if resolution.verdict == "exact" and resolution.candidates
        else None
    )
    single = case.category in SINGLE_TARGET

    target_rank: int | None = None
    ranked_count = 0
    if single:
        dropped = {index for index, _ in merged.dropped}
        ranked = _interleave(
            [
                rank_series(form.text, catalog=catalog, bank_groups=bank_groups)
                for index, form in enumerate(merged.forms)
                if index not in dropped
            ]
        )
        ranked_count = len(ranked)
        positions = [
            index for index, candidate in enumerate(ranked, start=1)
            if candidate.series_id in case.expected
        ]
        target_rank = min(positions, default=None)

    on_target = exact_id is not None and single and exact_id in case.expected
    runnable = on_target and executable(exact_id or "")
    return PhraseOutcome(
        case_id=case.id,
        category=case.category,
        verdict=resolution.verdict,
        exact_series_id=exact_id,
        target_rank=target_rank,
        ranked_count=ranked_count,
        false_exact=exact_id is not None and not on_target,
        correct_exact=runnable,
        exact_not_executable=on_target and not runnable,
        unexpected_none=(
            resolution.verdict == "none" and case.category not in ("none", "derived")
        ),
    )


def _interleave(rankings: list[list[SeriesCandidate]]) -> list[SeriesCandidate]:
    """The forms' rankings, best-first across forms, each id once.

    Scores of different phrases are not comparable, so rank `n` of every form
    comes before rank `n + 1` of any -- the rule `merge_resolutions` uses for
    ambiguous candidates. A single form ranks exactly as `rank_series`.
    """

    merged: list[SeriesCandidate] = []
    seen: set[str] = set()
    for rank in range(max((len(ranking) for ranking in rankings), default=0)):
        for ranking in rankings:
            if rank < len(ranking) and ranking[rank].series_id not in seen:
                seen.add(ranking[rank].series_id)
                merged.append(ranking[rank])
    return merged


def summarize(outcomes: tuple[PhraseOutcome, ...]) -> PhraseMetrics:
    """Counts over the outcomes; top-k only over single-target phrases."""

    single = [outcome for outcome in outcomes if outcome.category in SINGLE_TARGET]
    none_cases = [outcome for outcome in outcomes if outcome.category == "none"]
    return PhraseMetrics(
        cases=len(outcomes),
        single_target_cases=len(single),
        top_k_hits={
            f"top_{k}": sum(
                1 for outcome in single
                if outcome.target_rank is not None and outcome.target_rank <= k
            )
            for k in TOP_K
        },
        correct_exact=sum(outcome.correct_exact for outcome in outcomes),
        exact_not_executable=sum(outcome.exact_not_executable for outcome in outcomes),
        false_exact=sum(outcome.false_exact for outcome in outcomes),
        unexpected_none=sum(outcome.unexpected_none for outcome in outcomes),
        none_cases=len(none_cases),
        none_correct=sum(1 for outcome in none_cases if outcome.verdict == "none"),
    )


def evaluate_suite(
    suite: PhraseSuite,
    *,
    catalog: tuple[SeriesMeta, ...],
    bank_groups: "BankGroupVocabulary | None",
    executable: Callable[[str], bool],
    structure: "BddkStructure | None" = None,
) -> tuple[tuple[PhraseOutcome, ...], PhraseMetrics]:
    """Every case's outcome, and the metrics over them."""

    outcomes = tuple(
        evaluate_case(
            case,
            catalog=catalog,
            bank_groups=bank_groups,
            executable=executable,
            structure=structure,
        )
        for case in suite.cases
    )
    return outcomes, summarize(outcomes)
