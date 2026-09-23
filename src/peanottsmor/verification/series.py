"""Does the series behind this number actually fit the question it answered?

`common.evidence_binding` already asks whether *some* series id is attached. It
cannot ask whether that series was the right one, and the difference is where
the expensive mistakes live: `evds.consumer_loans_and_cards.total` is a real,
authoritative, correctly-hashed series that includes credit card balances, so a
consumer-loans answer built on it passes evidence binding and is still wrong.

So this check goes back to the reviewed registry and asks three things of every
series a published result leans on: it is registered, its status is `ready`, and
its coverage contains the months the table actually spans. Nothing about the
arithmetic — only about whether this series was allowed to be here.

The catalog is read from the registry rather than passed in by the recipe, for
the same reason no verifier imports a recipe's helpers: a check that took the
recipe's word for which series were usable would agree with it by construction.
"""

from __future__ import annotations

from pathlib import Path
import re

from ..contracts import CatalogStatus, SeriesMeta
from ..contracts.orchestration import VerificationCheck
from .base import VerificationInput, Verifier, failed, month_key, not_testable, passed

VERIFIER_ID = "common.series_binding"
RULE = (
    "Yayimlanan sonucun dayandigi her seri kayitli, durumu ready ve tablonun "
    "kapsadigi aylari iceriyor olmali"
)
FAILURE_CODE = "series_binding_rejected"

#: ``comparison_only`` series may back a published comparison, not a standalone
#: claim. The one recipe that was allowed to make that comparison was the
#: hard-coded BIST gold analysis, removed with the rest of the per-question
#: finance recipes; no registered recipe declares such a comparison today, so
#: the allow-list is empty and every ``comparison_only`` series is refused. A
#: recipe earns an entry here by making the comparison its published subject.
COMPARISON_ONLY_ALLOWED_SCRIPT_IDS: frozenset[str] = frozenset()

#: `.../src/peanottsmor/verification/series.py` -> repository root.
_REPO_ROOT = Path(__file__).resolve().parents[3]
#: The loaders below cache per root and per session layer themselves; these
#: stay uncached so an active session's series are seen (`catalog/session.py`).
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def default_catalog() -> tuple[SeriesMeta, ...]:
    from ..catalog import load_catalog

    return load_catalog(_REPO_ROOT)


def _table_months(data: VerificationInput) -> tuple[str, str] | None:
    try:
        months = sorted(month_key(row) for row in data.table_rows)
    except ValueError:
        return None
    return (months[0], months[-1]) if months else None


def build_series_binding(catalog: tuple[SeriesMeta, ...]) -> Verifier:
    """Bind the check to one catalog. Tests supply their own."""

    known = {series.series_id: series for series in catalog}

    def verify(data: VerificationInput) -> VerificationCheck:
        raw = data.evidence.get("series_ids")
        if not isinstance(raw, (list, tuple)) or not raw:
            # Nothing to check is not the same as nothing being wrong: the
            # result claims no series at all, so this cannot vouch for it.
            return not_testable(
                VERIFIER_ID,
                RULE,
                failure_code=FAILURE_CODE,
                observed="kanitta series_ids yok",
            )

        span = _table_months(data)
        runtime_raw = data.evidence.get("runtime_series")
        runtime = {
            str(item.get("series_id")): item
            for item in runtime_raw
            if isinstance(item, dict) and item.get("series_id")
        } if isinstance(runtime_raw, (list, tuple)) else {}
        problems: list[str] = []
        for series_id in (str(item) for item in raw):
            series = known.get(series_id)
            if series is None:
                carried = runtime.get(series_id)
                if carried is None:
                    problems.append(f"{series_id}: kayitli degil")
                    continue
                source_url = str(carried.get("source_url", ""))
                source_sha256 = str(carried.get("source_sha256", ""))
                if carried.get("confirmed") is not True:
                    problems.append(f"{series_id}: kullanici onayi yok")
                elif carried.get("status") != "ready":
                    problems.append(f"{series_id}: durum ready degil")
                elif not source_url.startswith("https://"):
                    problems.append(f"{series_id}: kaynak HTTPS degil")
                elif not _SHA256.fullmatch(source_sha256):
                    problems.append(f"{series_id}: kaynak hash'i gecersiz")
                elif span is not None:
                    coverage_start = str(carried.get("coverage_start", ""))
                    coverage_end = str(carried.get("coverage_end", ""))
                    if coverage_start > span[0] or coverage_end < span[1]:
                        problems.append(
                            f"{series_id}: kapsam {coverage_start}..{coverage_end}, "
                            f"tablo {span[0]}..{span[1]}"
                        )
                continue
            comparison_allowed = (
                series.status is CatalogStatus.COMPARISON_ONLY
                and data.script_ref.script_id in COMPARISON_ONLY_ALLOWED_SCRIPT_IDS
            )
            if not series.status.usable and not comparison_allowed:
                note = f" ({series.notes[0]})" if series.notes else ""
                problems.append(f"{series_id}: durum {series.status.value}{note}")
                continue
            if span is None:
                continue
            start, end = span
            if series.coverage_start is None or series.coverage_end is None:
                problems.append(f"{series_id}: kapsam kayitli degil")
            elif series.coverage_start > start or series.coverage_end < end:
                problems.append(
                    f"{series_id}: kapsam {series.coverage_start}..{series.coverage_end}, "
                    f"tablo {start}..{end}"
                )

        if problems:
            return failed(
                VERIFIER_ID,
                RULE,
                failure_code=FAILURE_CODE,
                observed="; ".join(problems),
            )
        span_text = f"{span[0]}..{span[1]}" if span else "ay araligi okunamadi"
        return passed(VERIFIER_ID, RULE, observed=f"{len(raw)} seri, {span_text}")

    return verify


def verify_series_binding(data: VerificationInput) -> VerificationCheck:
    """The registered verifier, bound to the repository's own catalog."""

    if data.repo_root is not None and data.repo_root.resolve() != _REPO_ROOT:
        from ..catalog import load_catalog

        return build_series_binding(load_catalog(data.repo_root))(data)
    return build_series_binding(default_catalog())(data)
