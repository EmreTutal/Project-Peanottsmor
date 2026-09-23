"""Cross-check reviewed EVDS semantics against the TCMB-metadata rule engine.

Two independent sources describe how an EVDS series may be read: the cohort
review decisions that promoted it (`evds_semantic_promote.py`) and the rule
engine that derives semantics from TCMB's own `default_aggregation` and unit
(`evds_classification.py`). The review stays authoritative -- this module
never changes a catalog row. Where the two disagree in a way that would
change a computation, the series goes into a re-review queue, grouped so one
reviewer decision can settle a whole datagroup at once.

Only computation-relevant differences count: a different unit, a different
conversion method, or a measure type the frequency policy treats differently.
`ratio` versus `rate` is not a conflict when the policy allows both the same
methods; a yearly series has no coarser target, so its method is not compared.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from ..catalog.loader import load_catalog
from ..contracts import CatalogStatus, CumulationType, Frequency, MeasureType, SeriesMeta
from ..policy.frequency import FrequencyPolicy, load_frequency_policy
from ..validation.dataset import file_sha256
from .evds_classification import OUTPUT_PATH as CLASSIFICATION_PATH
from .evds_classification import fold_unit

CROSSCHECK_PATH = Path("data") / "manifests" / "evds_semantic_review" / "crosscheck_v1.json"
#: Reviewer verdicts on crosscheck cohorts, keyed by `cohort_id`. Source-
#: controlled like `decisions_v1.json`; a cohort id is the digest of its
#: series, so a changed cohort shows up unresolved again.
CROSSCHECK_DECISIONS_PATH = (
    Path("data") / "manifests" / "evds_semantic_review" / "crosscheck_decisions_v1.json"
)


def _methods(policy: FrequencyPolicy, measure_type: str, cumulation: str) -> tuple[str, ...]:
    try:
        allowed = policy.allowed_methods(MeasureType(measure_type), CumulationType(cumulation or "none"))
    except ValueError:
        return ()
    return tuple(sorted(str(method) for method in allowed))


def crosscheck_evds_semantics(
    catalog: Iterable[SeriesMeta],
    classification: Iterable[Mapping[str, str]],
    policy: FrequencyPolicy,
    *,
    decisions: Mapping[str, Mapping[str, str]] | None = None,
) -> dict[str, object]:
    """Ready EVDS series whose reviewed semantics the rule engine disputes.

    A cohort with a recorded reviewer decision carries it and counts as
    resolved; every other conflicting series is `unresolved_series`.
    """

    aliases = policy.document.legacy_aggregation_rule_aliases
    rules = {
        row["inventory_id"]: row
        for row in classification
        if row.get("inventory_id") and row.get("review_status") == "reviewed"
    }
    checked = 0
    cohorts: dict[tuple[object, ...], list[str]] = {}
    for meta in sorted(catalog, key=lambda item: item.series_id):
        row = rules.get(meta.series_id)
        if meta.source != "evds" or meta.status is not CatalogStatus.READY or row is None:
            continue
        checked += 1
        ours = (meta.measure_type.value, meta.cumulation.value, meta.aggregation_rule, meta.unit)
        theirs = (
            row.get("measure_type", ""),
            row.get("cumulation", "") or "none",
            row.get("aggregation_rule", ""),
            row.get("unit", ""),
        )
        reasons: list[str] = []
        if _methods(policy, ours[0], ours[1]) != _methods(policy, theirs[0], theirs[1]):
            reasons.append("measure_type")
        if meta.frequency is not Frequency.YEARLY and aliases.get(ours[2]) != aliases.get(theirs[2]):
            reasons.append("method")
        if fold_unit(ours[3]) != fold_unit(theirs[3]):
            reasons.append("unit")
        if reasons:
            key = (meta.datagroup_code or "", tuple(reasons), ours, theirs, row.get("semantic_rule_id", ""))
            cohorts.setdefault(key, []).append(meta.series_id)

    queue = []
    for (datagroup, reasons, ours, theirs, rule_id), series_ids in sorted(cohorts.items()):
        digest = hashlib.sha256("\n".join(series_ids).encode("utf-8")).hexdigest()
        cohort_id = f"evds_crosscheck_{digest[:16]}"
        entry: dict[str, object] = {
            "cohort_id": cohort_id,
            "datagroup_code": datagroup,
            "reasons": list(reasons),
            "reviewed": dict(zip(("measure_type", "cumulation", "aggregation_rule", "unit"), ours)),
            "rule_engine": dict(zip(("measure_type", "cumulation", "aggregation_rule", "unit"), theirs)),
            "semantic_rule_id": rule_id,
            "series_count": len(series_ids),
            "series_ids": series_ids,
        }
        decision = (decisions or {}).get(cohort_id)
        if decision is not None:
            entry["decision"] = decision["decision"]
            entry["rationale_tr"] = decision.get("rationale_tr", "")
        queue.append(entry)
    return {
        "series_checked": checked,
        "conflict_series": sum(len(item["series_ids"]) for item in queue),
        "unresolved_series": sum(
            len(item["series_ids"]) for item in queue if "decision" not in item
        ),
        "cohorts": queue,
    }


def build_evds_semantic_crosscheck(repo_root: Path) -> dict[str, object]:
    """Cross-check the active catalog and record the inputs it was read from."""

    repo_root = repo_root.resolve()
    path = repo_root / CLASSIFICATION_PATH
    if not path.is_file():
        raise FileNotFoundError(
            f"{CLASSIFICATION_PATH.as_posix()} yok; önce evds_classification çalıştırılmalı"
        )
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    catalog = load_catalog(repo_root)
    decisions_path = repo_root / CROSSCHECK_DECISIONS_PATH
    decisions = (
        json.loads(decisions_path.read_text(encoding="utf-8"))["decisions"]
        if decisions_path.is_file()
        else {}
    )
    report = crosscheck_evds_semantics(
        catalog, rows, load_frequency_policy(repo_root), decisions=decisions
    )
    revisions = sorted({item.catalog_revision for item in catalog if item.source == "evds"})
    return {
        "schema_version": "1.0",
        "classification": {"path": CLASSIFICATION_PATH.as_posix(), "sha256": file_sha256(path)},
        "catalog_revisions": revisions,
        **report,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--write", action="store_true", help=f"{CROSSCHECK_PATH.as_posix()} dosyasına yaz")
    args = parser.parse_args(argv)
    report = build_evds_semantic_crosscheck(args.repo_root)
    if args.write:
        target = args.repo_root.resolve() / CROSSCHECK_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    reasons: dict[str, int] = {}
    for cohort in report["cohorts"]:
        for reason in cohort["reasons"]:
            reasons[reason] = reasons.get(reason, 0) + cohort["series_count"]
    print(json.dumps({
        "written": bool(args.write),
        "series_checked": report["series_checked"],
        "conflict_series": report["conflict_series"],
        "unresolved_series": report["unresolved_series"],
        "cohorts": len(report["cohorts"]),
        "series_by_reason": reasons,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
