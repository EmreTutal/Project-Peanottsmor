"""Classify EVDS inventory rows with source semantics.

TCMB publishes `default_aggregation` per series -- the authoritative
statement of how TCMB itself collapses that series to a coarser period. This
module derives `measure_type`/`cumulation`/`aggregation_rule` from that field
plus the series' own published `unit`, never from a heuristic that could be
wrong for an individual series.

There is no boundary probe equivalent to BDDK's `GelismisRaporGetir`
income-statement reset check (`bddk_classification.py`); inventing one --
e.g. "a value that drops in January must be YTD-cumulative" -- would be
exactly the mistake that module's own docstring warns against. A series
whose name contains an explicit cumulative-publication term is flagged
`needs_review`, never auto-approved for decumulation: no EVDS metadata field
proves a January reset the way BDDK's monthly boundary probe does.

The final gate is `config/policy/frequency.v1.json`'s `allowed_methods`: a
rule file cannot out-vote the policy file, so a decision this module reaches
is checked against it before being marked `reviewed`.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Sequence

from ..contracts import CumulationType, Frequency, MeasureType
from ..policy.frequency import FrequencyMethod, load_frequency_policy
from .common import default_repo_root, repo_root_type

RULES_PATH = Path("config") / "catalog" / "evds_semantic_rules.v1.json"
INVENTORY_PATH = Path("data") / "catalog" / "evds_source_inventory.csv"
OUTPUT_PATH = Path("data") / "catalog" / "evds_source_classification.csv"
MANIFEST_PATH = Path("data") / "catalog" / "evds_source_classification_manifest.json"

CLASSIFICATION_COLUMNS = (
    "classification_revision",
    "semantic_rule_id",
    "classification_confidence",
    "classification_evidence",
    "aggregation_rule",
    "policy_check",
)

_METHOD_ALIASES: dict[str, FrequencyMethod] = {
    "last_observation": FrequencyMethod.CALENDAR_PERIOD_END,
    "mean": FrequencyMethod.CALENDAR_PERIOD_MEAN,
    "sum": FrequencyMethod.CALENDAR_PERIOD_SUM,
}


class ClassificationError(RuntimeError):
    """Classification inputs failed validation."""


@dataclass(frozen=True)
class SemanticDecision:
    measure_type: str
    cumulation: str
    reset_frequency: str
    requires_prior_period: str
    review_status: str
    rule_id: str
    confidence: str
    evidence: str
    aggregation_rule: str
    policy_check: str
    notes: str


@dataclass(frozen=True)
class ClassificationSnapshot:
    snapshot_id: str
    output_path: Path
    manifest_path: Path
    row_count: int
    review_status_counts: dict[str, int]
    measure_type_counts: dict[str, int]
    policy_check_counts: dict[str, int]


def load_rules(path: Path) -> dict[str, object]:
    try:
        rules = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ClassificationError(f"EVDS semantic rule file could not be read: {path}") from exc
    required = {
        "classification_revision",
        "authoritative_metadata_url",
        "aggregation_to_method",
        "unit_classes",
        "index_pattern",
        "cumulative_name_terms",
        "archive_category_prefix",
        "frequency_map",
    }
    missing = sorted(required - set(rules)) if isinstance(rules, dict) else sorted(required)
    if missing:
        raise ClassificationError(f"EVDS semantic rule fields missing: {', '.join(missing)}")
    return rules


def fold_unit(value: str) -> str:
    """Turkish-aware case-fold, matching the keys in `unit_classes`.

    Plain `.casefold()` maps Turkish "İ" to "i̇" (i + combining dot above,
    two codepoints) instead of "i", which would silently miss every
    dotted-I unit string in the rule file's exact-match table. Folding the
    two Turkish letters explicitly first, the same way
    `bddk_monthly_backfill.py::_slug` does, keeps the table lookups exact.

    Normalises to NFC, not NFKD: the source inventory and this module's own
    rule file both store "ü"/"ş"/"ğ" precomposed (confirmed against
    `data/catalog/evds_source_inventory.csv`'s actual bytes), and NFKD would
    decompose them into base letter + combining accent -- two codepoints
    that no longer `==` the rule file's precomposed keys, silently missing
    every accented unit.
    """

    folded = value.replace("İ", "i").replace("I", "ı")
    return unicodedata.normalize("NFC", folded).casefold().strip()


def _unit_measure_type(
    unit_folded: str, default_aggregation: str, rules: Mapping[str, object]
) -> tuple[str | None, str, str]:
    """`(measure_type, semantic_rule_id, confidence)` from the unit alone, or
    `(None, ...)` when the unit does not resolve to one -- never a guess."""

    index_pattern = str(rules["index_pattern"])
    if re.fullmatch(index_pattern, unit_folded):
        return "index", "evds.index_rebased", "authoritative"

    unit_classes = rules["unit_classes"]
    assert isinstance(unit_classes, dict)
    entry = unit_classes.get(unit_folded)
    if entry is None:
        return None, "evds.unit_unclassified", "none"
    if "measure_type" in entry:
        return str(entry["measure_type"]), "evds.unit_fixed_class", "authoritative"
    by_aggregation = entry.get("measure_type_by_aggregation")
    if isinstance(by_aggregation, dict) and default_aggregation in by_aggregation:
        return str(by_aggregation[default_aggregation]), "evds.unit_by_aggregation", "authoritative"
    return None, "evds.unit_aggregation_unsupported", "none"


def classify_row(row: Mapping[str, str], rules: Mapping[str, object]) -> SemanticDecision:
    inventory_id = row.get("inventory_id", "?")
    notes = (row.get("notes") or "").strip()
    revision = str(rules["classification_revision"])

    frequency_map = rules["frequency_map"]
    assert isinstance(frequency_map, dict)
    native_frequency = (row.get("native_frequency") or "").strip()
    if native_frequency not in frequency_map:
        return SemanticDecision(
            measure_type="unknown",
            cumulation="unknown",
            reset_frequency="unknown",
            requires_prior_period="unknown",
            review_status="needs_review",
            rule_id="evds.unsupported_frequency",
            confidence="none",
            evidence=f"native_frequency={native_frequency!r} has no lossless Frequency mapping",
            aggregation_rule="as_is",
            policy_check="not_applicable",
            notes=notes,
        )

    aggregation_to_method = rules["aggregation_to_method"]
    assert isinstance(aggregation_to_method, dict)
    default_aggregation = (row.get("default_aggregation") or "").strip()
    method_name = aggregation_to_method.get(default_aggregation, "__unrecognized__")
    if default_aggregation not in aggregation_to_method:
        return SemanticDecision(
            measure_type="unknown",
            cumulation="unknown",
            reset_frequency="unknown",
            requires_prior_period="unknown",
            review_status="needs_review",
            rule_id="evds.unrecognized_aggregation",
            confidence="none",
            evidence=f"default_aggregation={default_aggregation!r} not in aggregation_to_method",
            aggregation_rule="as_is",
            policy_check="not_applicable",
            notes=notes,
        )
    if method_name is None:
        return SemanticDecision(
            measure_type="unknown",
            cumulation="unknown",
            reset_frequency="unknown",
            requires_prior_period="unknown",
            review_status="needs_review",
            rule_id="evds.unsupported_aggregation",
            confidence="none",
            evidence=f"default_aggregation={default_aggregation!r} has no reviewed method (min/max)",
            aggregation_rule="as_is",
            policy_check="not_applicable",
            notes=notes,
        )

    unit_raw = (row.get("unit") or "").strip()
    if not unit_raw:
        return SemanticDecision(
            measure_type="unknown",
            cumulation="unknown",
            reset_frequency="unknown",
            requires_prior_period="unknown",
            review_status="needs_review",
            rule_id="evds.unit_unpublished",
            confidence="none",
            evidence="unit is empty in the TCMB inventory",
            aggregation_rule="as_is",
            policy_check="not_applicable",
            notes=notes,
        )
    unit_folded = fold_unit(unit_raw)
    measure_type_value, unit_rule_id, confidence = _unit_measure_type(
        unit_folded, default_aggregation, rules
    )
    if measure_type_value is None:
        return SemanticDecision(
            measure_type="unknown",
            cumulation="unknown",
            reset_frequency="unknown",
            requires_prior_period="unknown",
            review_status="needs_review",
            rule_id=unit_rule_id,
            confidence="none",
            evidence=f"unit={unit_raw!r} (folded {unit_folded!r}) default_aggregation={default_aggregation!r}",
            aggregation_rule="as_is",
            policy_check="not_applicable",
            notes=notes,
        )

    cumulative_terms = rules["cumulative_name_terms"]
    assert isinstance(cumulative_terms, list)
    series_name = (row.get("series_name") or "")
    name_folded = series_name.casefold()
    cumulative_hit = next(
        (term for term in cumulative_terms if str(term).casefold() in name_folded), None
    )
    if cumulative_hit is not None:
        # Never auto-approved: no EVDS metadata field proves a January reset
        # the way BDDK's monthly boundary probe does. This only records the
        # candidate for human review.
        return SemanticDecision(
            measure_type=measure_type_value,
            cumulation="year_to_date",
            reset_frequency="yearly",
            requires_prior_period="true",
            review_status="needs_review",
            rule_id="evds.cumulative_name_match",
            confidence="derived",
            evidence=f"series_name contains {cumulative_hit!r}; unit={unit_raw!r}",
            aggregation_rule="as_is",
            policy_check="not_applicable",
            notes=notes,
        )

    measure_type = MeasureType(measure_type_value)
    cumulation = CumulationType.NONE
    method = _METHOD_ALIASES[method_name]

    archive_prefix = str(rules["archive_category_prefix"])
    category_path = (row.get("category_path") or "")
    is_archive = category_path.startswith(archive_prefix)

    return SemanticDecision(
        measure_type=measure_type.value,
        cumulation=cumulation.value,
        reset_frequency="none",
        requires_prior_period="false",
        review_status="pending_policy_check",  # resolved by apply_classification
        rule_id=unit_rule_id,
        confidence=confidence,
        evidence=f"TCMB default_aggregation={default_aggregation}; unit={unit_raw!r}; method={method.value}",
        aggregation_rule=method_name,
        policy_check="pending",
        notes=(f"{notes}; arşiv kategorisi" if is_archive else notes).strip("; "),
    )


def apply_classification(
    rows: Sequence[Mapping[str, str]], rules: Mapping[str, object], policy
) -> list[dict[str, str]]:
    archive_prefix = str(rules["archive_category_prefix"])
    output: list[dict[str, str]] = []
    for source in rows:
        row = dict(source)
        decision = classify_row(row, rules)
        review_status = decision.review_status
        policy_check = decision.policy_check
        if review_status == "pending_policy_check":
            measure_type = MeasureType(decision.measure_type)
            cumulation = CumulationType(decision.cumulation)
            method = _METHOD_ALIASES[decision.aggregation_rule]
            allowed = policy.allowed_methods(measure_type, cumulation)
            is_archive = row.get("category_path", "").startswith(archive_prefix)
            if method not in allowed:
                review_status = "needs_review"
                policy_check = "refused"
            elif is_archive:
                review_status = "needs_review"
                policy_check = "passed"
            else:
                review_status = "reviewed"
                policy_check = "passed"
        row.update(
            {
                "measure_type": decision.measure_type,
                "cumulation": decision.cumulation,
                "reset_frequency": decision.reset_frequency,
                "requires_prior_period": decision.requires_prior_period,
                "review_status": review_status,
                "notes": decision.notes,
                "classification_revision": str(rules["classification_revision"]),
                "semantic_rule_id": decision.rule_id,
                "classification_confidence": decision.confidence,
                "classification_evidence": decision.evidence,
                "aggregation_rule": decision.aggregation_rule,
                "policy_check": policy_check,
            }
        )
        output.append(row)
    return output


def _csv_bytes(rows: Sequence[Mapping[str, str]]) -> bytes:
    if not rows:
        raise ClassificationError("EVDS classification input is empty")
    fieldnames = list(rows[0])
    for column in CLASSIFICATION_COLUMNS:
        if column not in fieldnames:
            fieldnames.append(column)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def _replace(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(content)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def classify_evds_inventory(
    repo_root: Path,
    *,
    generated_at: datetime | None = None,
) -> ClassificationSnapshot:
    repo_root = repo_root.resolve()
    inventory_path = repo_root / INVENTORY_PATH
    rules_path = repo_root / RULES_PATH
    inventory_bytes = inventory_path.read_bytes()
    rules_bytes = rules_path.read_bytes()
    with io.StringIO(inventory_bytes.decode("utf-8")) as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise ClassificationError(f"EVDS inventory is empty: {inventory_path}")
    rules = load_rules(rules_path)
    policy = load_frequency_policy(repo_root)

    classified = apply_classification(rows, rules, policy)

    output_bytes = _csv_bytes(classified)
    digest = hashlib.sha256(inventory_bytes + b"\0" + rules_bytes + b"\0" + output_bytes).hexdigest()
    snapshot_id = f"evds_classification_{digest[:16]}"

    review_counts = {
        status: sum(row["review_status"] == status for row in classified)
        for status in sorted({row["review_status"] for row in classified})
    }
    measure_type_counts = {
        value: sum(row["measure_type"] == value for row in classified)
        for value in sorted({row["measure_type"] for row in classified})
    }
    policy_check_counts = {
        value: sum(row["policy_check"] == value for row in classified)
        for value in sorted({row["policy_check"] for row in classified})
    }

    manifest = {
        "schema_version": "1.0",
        "snapshot_id": snapshot_id,
        "classification_revision": rules["classification_revision"],
        "generated_at_utc": (generated_at or datetime.now(timezone.utc)).isoformat(),
        "source_inventory": {
            "path": INVENTORY_PATH.as_posix(),
            "sha256": hashlib.sha256(inventory_bytes).hexdigest(),
        },
        "rules": {"path": RULES_PATH.as_posix(), "sha256": hashlib.sha256(rules_bytes).hexdigest()},
        "output": {"path": OUTPUT_PATH.as_posix(), "sha256": hashlib.sha256(output_bytes).hexdigest()},
        "row_count": len(classified),
        "review_status_counts": review_counts,
        "measure_type_counts": measure_type_counts,
        "policy_check_counts": policy_check_counts,
    }
    output_path = repo_root / OUTPUT_PATH
    manifest_path = repo_root / MANIFEST_PATH
    _replace(output_path, output_bytes)
    _replace(
        manifest_path,
        (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    )
    return ClassificationSnapshot(
        snapshot_id,
        output_path,
        manifest_path,
        len(classified),
        review_counts,
        measure_type_counts,
        policy_check_counts,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Classify EVDS inventory semantics from TCMB's own metadata")
    parser.add_argument(
        "--repo-root", type=repo_root_type, default=default_repo_root(__file__)
    )
    args = parser.parse_args(argv)
    try:
        snapshot = classify_evds_inventory(args.repo_root)
    except ClassificationError as exc:
        parser.error(str(exc))
    print(
        json.dumps(
            {
                "snapshot_id": snapshot.snapshot_id,
                "row_count": snapshot.row_count,
                "review_status_counts": snapshot.review_status_counts,
                "measure_type_counts": snapshot.measure_type_counts,
                "policy_check_counts": snapshot.policy_check_counts,
                "output_path": snapshot.output_path.as_posix(),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
