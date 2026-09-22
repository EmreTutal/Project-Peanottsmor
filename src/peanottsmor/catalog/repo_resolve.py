"""One way to resolve a phrase against a repository's catalog.

Discovery binds a query when the agent searches, and the verifiers resolve the
same query again to rebuild the table they compare against. Both must see the
same vocabulary -- the bank groups and the BDDK item structure -- or a phrase
that bound during the run ("kamu bankalarının konut kredileri") resolves
differently in verification and the check fails for a series that was right.
"""

from __future__ import annotations

from pathlib import Path

from ..contracts import SeriesMeta, SeriesResolution
from .bank_groups import load_bank_groups
from .bddk_structure import load_bddk_structure
from .resolve import resolve_series


def resolve_for_repo(
    phrase: str,
    *,
    catalog: tuple[SeriesMeta, ...],
    repo_root: Path,
    period: tuple[str, str] | None = None,
) -> SeriesResolution:
    """`resolve_series` with the repository's bank groups and item structure."""

    return resolve_series(
        phrase,
        catalog=catalog,
        period=period,
        bank_groups=load_bank_groups(repo_root),
        structure=load_bddk_structure(repo_root),
    )
