"""Dataset Freshness Evaluation and Staleness Detection (Phase E2).

Implements the time dimension of the "sourced and wrong" rule:
A dataset whose coverage lags behind the reference date (as_of_date) according to
config/catalog/refresh_policy.v1.json is classified as stale and triggers either an explicit
Turkish caveat warning or a refusal.

Guarantees:
1. Declarative policies in config/catalog/refresh_policy.v1.json.
2. Matching rule: exact dataset_id match > longest prefix match > default.
3. Deterministic as_of_date: no date.today() defaults.
4. Fail-closed on missing or corrupted refresh policy.
"""

from __future__ import annotations

import calendar
import json
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date
from pathlib import Path
from typing import Iterator, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..contracts import Frequency
from .datasets import LakehouseError, load_datasets

REFRESH_POLICY_RELATIVE = Path("config") / "catalog" / "refresh_policy.v1.json"

#: The entry every config must declare, so "this dataset has no policy" has an
#: answer that was written down rather than one compiled into this module.
DEFAULT_POLICY_KEY = "default"

#: What the reader is told when a dataset's coverage cannot be established at
#: all. Silence would be the one unacceptable answer here: "we could not check"
#: and "it is current" must not look the same from the outside. Like every
#: published caveat it names no dataset and carries no digits.
UNKNOWN_FRESHNESS_CAVEAT_TR = (
    "Bu yanıtta kullanılan veri kümelerinden en az birinin güncellik durumu "
    "belirlenemedi; sayılar kapsanan son döneme aittir."
)


class DatasetRefreshPolicy(BaseModel):
    """Declared freshness and staleness threshold policy for a dataset or family."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    expected_frequency: Frequency = Frequency.MONTHLY
    max_staleness_days: int = Field(gt=0)
    staleness_action: Literal["warn", "refuse"] = "warn"
    #: What the reader is told when this dataset is stale. Required: a stale
    #: dataset that produces an empty caveat is a stale number published in
    #: silence, which is the one outcome this module exists to prevent.
    caveat_template_tr: str = Field(min_length=1)


class FreshnessAssessment(BaseModel):
    """Result of evaluating a dataset's freshness against an explicit as_of_date."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    dataset_id: str
    last_period: str
    as_of_date: str
    lag_days: int
    is_stale: bool
    action: Literal["warn", "refuse", "ok", "unknown"]
    caveat_tr: str | None = None


def parse_period_end_date(period_str: str) -> date:
    """Parse period string (YYYY-MM or YYYY-MM-DD) into calendar end date."""
    clean = period_str.strip()
    if len(clean) == 7 and clean[4] == "-":  # YYYY-MM
        y, m = int(clean[:4]), int(clean[5:7])
        last_day = calendar.monthrange(y, m)[1]
        return date(y, m, last_day)
    if len(clean) == 10 and clean[4] == "-" and clean[7] == "-":  # YYYY-MM-DD
        return date.fromisoformat(clean)
    raise LakehouseError(
        "data_precondition_failed",
        f"Geçersiz dönem biçimi ({clean!r}); YYYY-MM veya YYYY-MM-DD bekleniyor",
    )


def load_refresh_policies(repo_root: Path) -> dict[str, DatasetRefreshPolicy]:
    """Every declared refresh policy, or a typed refusal naming what is wrong.

    Strict for the same reason the source configs are: a policy entry that is
    skipped because it is malformed is a dataset that silently stops being
    checked for staleness, and staleness is exactly the failure that shows no
    symptom at the point of use.
    """

    policy_path = repo_root / REFRESH_POLICY_RELATIVE
    if not policy_path.is_file():
        raise LakehouseError(
            "source_config_missing",
            f"Tazelik politikasi dosyasi bulunamadi: {policy_path.as_posix()}",
        )
    try:
        data = json.loads(policy_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LakehouseError(
            "source_config_invalid",
            f"Tazelik politikasi okunamadi: {exc}",
        ) from exc

    raw_policies = data.get("policies") if isinstance(data, dict) else None
    if not isinstance(raw_policies, dict) or not raw_policies:
        raise LakehouseError(
            "source_config_invalid",
            "Tazelik politikasi bos olmayan bir policies haritasi icermelidir",
        )

    result: dict[str, DatasetRefreshPolicy] = {}
    for key, spec in raw_policies.items():
        if not isinstance(spec, dict):
            raise LakehouseError(
                "source_config_invalid",
                f"{key!r} tazelik politikasi bir JSON nesnesi degil",
            )
        try:
            result[key] = DatasetRefreshPolicy.model_validate(spec)
        except ValidationError as exc:
            raise LakehouseError(
                "source_config_invalid",
                f"{key!r} tazelik politikasi okunamadi: {exc.error_count()} alan hatasi",
            ) from exc

    if DEFAULT_POLICY_KEY not in result:
        raise LakehouseError(
            "source_config_invalid",
            "Tazelik politikasi bir default girdisi bildirmelidir; eksik politikanin "
            "cevabi kodda degil yapilandirmada durur",
        )
    return result


def match_refresh_policy(
    policies: dict[str, DatasetRefreshPolicy],
    dataset_id: str,
) -> DatasetRefreshPolicy:
    """Exact id, then the longest family prefix, then the declared default.

    A prefix only matches on a separator boundary: `evds` claims
    `evds_monthly`, never `evdsomethingelse`. The longest match wins and cannot
    tie, because the prefix of a given length is unique -- so the choice is
    settled by the config rather than by dictionary order.
    """

    if dataset_id in policies:
        return policies[dataset_id]

    matched = [
        key
        for key in policies
        if key != DEFAULT_POLICY_KEY
        and any(dataset_id.startswith(f"{key}{sep}") for sep in ("_", "."))
    ]
    if matched:
        return policies[max(matched, key=len)]

    return policies[DEFAULT_POLICY_KEY]


def _unknown(dataset_id: str, as_of: date, last_period: str) -> FreshnessAssessment:
    """The verdict for a dataset whose coverage could not be established."""

    return FreshnessAssessment(
        dataset_id=dataset_id,
        last_period=last_period,
        as_of_date=as_of.isoformat(),
        lag_days=0,
        is_stale=False,
        action="unknown",
        caveat_tr=UNKNOWN_FRESHNESS_CAVEAT_TR,
    )


def assess_freshness(
    repo_root: Path,
    dataset_id: str,
    *,
    as_of_date: date | str,
    last_period: str | None = None,
    policies: dict[str, DatasetRefreshPolicy] | None = None,
) -> FreshnessAssessment:
    """Assess whether dataset is fresh or stale as of the specified deterministic reference date."""
    repo_root = repo_root.resolve()
    as_of = date.fromisoformat(as_of_date) if isinstance(as_of_date, str) else as_of_date

    # Determine last_period if not supplied. Where the dataset lives is read
    # from the registry, never guessed from its id: the Silver directory is
    # keyed by the ingest that produced it, so a path built out of the dataset
    # id finds nothing and reports every dataset as unassessable.
    if last_period is None:
        # A dataset whose coverage cannot be established is reported as unknown
        # rather than refused. Freshness is a label on someone else's answer;
        # making it able to fail that answer would turn a missing quality report
        # into an outage, and the reader is better served by being told that the
        # check could not be made.
        snapshot = load_datasets(repo_root).get(dataset_id)
        if snapshot is None:
            return _unknown(dataset_id, as_of, "")
        quality_file = (repo_root / snapshot.relative_path).parent / "quality.json"
        if quality_file.is_file():
            try:
                q_data = json.loads(quality_file.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                q_data = {}
            last_period = q_data.get("last_period_end")

        if not last_period:
            return _unknown(dataset_id, as_of, "")

    try:
        last_date = parse_period_end_date(last_period)
    except LakehouseError:
        return _unknown(dataset_id, as_of, last_period)
    lag_days = max(0, (as_of - last_date).days)

    active_policies = policies if policies is not None else load_refresh_policies(repo_root)
    policy = match_refresh_policy(active_policies, dataset_id)

    is_stale = lag_days > policy.max_staleness_days
    action: Literal["warn", "refuse", "ok"] = (
        policy.staleness_action if is_stale else "ok"
    )

    caveat_tr = None
    if is_stale:
        caveat_tr = policy.caveat_template_tr.format(
            dataset_id=dataset_id,
            last_period=last_period,
            lag_days=lag_days,
        )
        # This text is published beside the answer, under two rules the rest of
        # the product already follows: a reader is never shown an internal
        # identifier, and a number they are shown must be one verification
        # accounted for. So the sentence says the data is behind; how far
        # behind, and which dataset, stay on the assessment record.
        if any(character.isdigit() for character in caveat_tr):
            raise LakehouseError(
                "source_config_invalid",
                f"{dataset_id} tazelik uyarisi rakam iceriyor; yayimlanan uyari "
                "dogrulanmamis sayi tasiyamaz",
            )
        if action == "refuse":
            raise LakehouseError(
                "dataset_stale_refused",
                f"{dataset_id} bayatladığı için kullanımı reddedildi: {caveat_tr}",
            )

    return FreshnessAssessment(
        dataset_id=dataset_id,
        last_period=last_period,
        as_of_date=as_of.isoformat(),
        lag_days=lag_days,
        is_stale=is_stale,
        action=action,
        caveat_tr=caveat_tr,
    )


#: The reference date a run judges staleness against, and the stale verdicts it
#: has produced. Both are set once for the duration of one run.
#:
#: A context variable rather than an argument threaded through seventeen call
#: sites, for the same reason the external-series recipe injects its transport
#: that way: `bind_series` sits several recipe layers below the edge that knows
#: which run this is. What must not be implicit is the *value*, so the date is
#: chosen once at the edge and written into the checkpoint, which is what a
#: replay reads it back from. This variable only carries it inward.
#: The collector holds a list that is created once per run and then mutated in
#: place. Each graph node runs in its own copy of the context, so rebinding the
#: variable inside a node would be invisible to the next one; the copies share
#: the same list object, so appending to it is not.
_run_as_of: ContextVar[date | None] = ContextVar("freshness_run_as_of", default=None)
_run_assessments: ContextVar[list[FreshnessAssessment] | None] = ContextVar(
    "freshness_run_assessments", default=None
)


@contextmanager
def freshness_context(as_of: date | str) -> Iterator[None]:
    """Judge staleness against `as_of` for the duration of one run."""

    resolved = date.fromisoformat(as_of) if isinstance(as_of, str) else as_of
    as_of_token = _run_as_of.set(resolved)
    assessments_token = _run_assessments.set([])
    try:
        yield
    finally:
        _run_as_of.reset(as_of_token)
        _run_assessments.reset(assessments_token)


def current_as_of() -> date | None:
    """The reference date of the running run, if one is running."""

    return _run_as_of.get()


def record_assessment(assessment: FreshnessAssessment) -> None:
    """Remember a verdict so the answer can carry it without each recipe asking."""

    collected = _run_assessments.get()
    if collected is not None:
        collected.append(assessment)


def observed_stale_caveats() -> tuple[str, ...]:
    """The distinct caveats every stale dataset this run read has produced."""

    collected = _run_assessments.get() or []
    return tuple(
        dict.fromkeys(
            assessment.caveat_tr
            for assessment in collected
            if assessment.action != "ok" and assessment.caveat_tr
        )
    )
