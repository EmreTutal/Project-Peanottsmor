"""Validate cohort review decisions and atomically promote approved EVDS series."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Sequence

from pydantic import BaseModel, ConfigDict, model_validator

from ..catalog import AcquiredSemanticRevision, promote_acquired_series_semantics
from ..contracts import CumulationType, MeasureType, ResetFrequency
from ..validation.dataset import file_sha256
from .evds_inventory import INVENTORY_PATH
from .evds_semantic_review import EvdsSemanticReviewError


class EvdsSemanticPromotionError(RuntimeError):
    """A review decision is incomplete, stale, or does not match its cohort."""


class EvdsSeriesGroupDecision(BaseModel):
    """One reviewed semantic subgroup within a mixed source cohort."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_ids: tuple[str, ...]
    measure_type: MeasureType
    aggregation_rule: str
    unit: str | None = None
    rationale: str

    @model_validator(mode="after")
    def complete_group(self) -> "EvdsSeriesGroupDecision":
        if not self.series_ids or len(self.series_ids) != len(set(self.series_ids)):
            raise ValueError("series_groups benzersiz, boş olmayan seri listesi ister")
        if not self.rationale.strip() or not self.aggregation_rule.strip():
            raise ValueError("series_groups rationale ve aggregation_rule ister")
        if self.measure_type is MeasureType.UNKNOWN:
            raise ValueError("series_groups unknown ölçü tipi alamaz")
        return self


class EvdsCohortDecision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    cohort_id: str
    decision: Literal["approved", "rejected"]
    measure_type: MeasureType | None = None
    cumulation: CumulationType = CumulationType.NONE
    reset_frequency: ResetFrequency = ResetFrequency.NONE
    requires_prior_period: bool = False
    aggregation_rule: str = ""
    series_groups: tuple[EvdsSeriesGroupDecision, ...] = ()
    reviewer: str
    evidence_url: str
    rationale: str

    @model_validator(mode="after")
    def complete_decision(self) -> "EvdsCohortDecision":
        if not self.reviewer.strip() or not self.rationale.strip():
            raise ValueError("reviewer ve rationale zorunludur")
        if not self.evidence_url.startswith("https://"):
            raise ValueError("evidence_url HTTPS olmalıdır")
        if self.decision == "approved":
            if self.series_groups:
                if self.measure_type is not None or self.aggregation_rule.strip():
                    raise ValueError("mixed cohort için yalnız series_groups kullanılabilir")
                for group in self.series_groups:
                    AcquiredSemanticRevision(
                        measure_type=group.measure_type,
                        cumulation=self.cumulation,
                        reset_frequency=self.reset_frequency,
                        requires_prior_period=self.requires_prior_period,
                        aggregation_rule=group.aggregation_rule,
                        unit=group.unit,
                        reviewer=self.reviewer,
                        evidence_url=self.evidence_url,
                        review_id=self.cohort_id,
                    )
            else:
                if self.measure_type is None or self.measure_type is MeasureType.UNKNOWN:
                    raise ValueError("approved cohort için reviewed measure_type zorunludur")
                if not self.aggregation_rule.strip():
                    raise ValueError("approved cohort için aggregation_rule zorunludur")
                AcquiredSemanticRevision(
                    measure_type=self.measure_type,
                    cumulation=self.cumulation,
                    reset_frequency=self.reset_frequency,
                    requires_prior_period=self.requires_prior_period,
                    aggregation_rule=self.aggregation_rule,
                    reviewer=self.reviewer,
                    evidence_url=self.evidence_url,
                    review_id=self.cohort_id,
                )
        return self


class EvdsDecisionDocument(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    queue_sha256: str
    decisions: tuple[EvdsCohortDecision, ...]

    @model_validator(mode="after")
    def unique_cohorts(self) -> "EvdsDecisionDocument":
        ids = [item.cohort_id for item in self.decisions]
        if len(ids) != len(set(ids)):
            raise ValueError("Bir cohort için birden fazla karar var")
        return self


@dataclass(frozen=True)
class EvdsSemanticPromotionPlan:
    queue_sha256: str
    decision_count: int
    approved_cohorts: int
    rejected_cohorts: int
    revisions: dict[str, AcquiredSemanticRevision]
    digest: str


def _json(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvdsSemanticPromotionError(f"JSON okunamadı: {path.as_posix()}") from exc
    if not isinstance(value, dict):
        raise EvdsSemanticPromotionError(f"JSON nesne olmalı: {path.as_posix()}")
    return value


def _series_by_signature(
    repo_root: Path, allowed_ids: set[str]
) -> dict[tuple[str, ...], list[str]]:
    grouped: dict[tuple[str, ...], list[str]] = {}
    with (repo_root / INVENTORY_PATH).open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            inventory_id = row.get("inventory_id", "").strip()
            if inventory_id not in allowed_ids:
                continue
            signature = (
                row.get("datagroup_code", "").strip(),
                row.get("catalog_frequency", "").strip(),
                row.get("unit", "").strip(),
                row.get("default_aggregation", "").strip(),
            )
            grouped.setdefault(signature, []).append(inventory_id)
    return {key: sorted(item for item in values if item) for key, values in grouped.items()}


def build_evds_semantic_promotion_plan(
    repo_root: Path,
    *,
    queue_path: Path,
    decisions_path: Path,
) -> EvdsSemanticPromotionPlan:
    """Expand reviewed cohort decisions to immutable per-series revisions."""

    repo_root = repo_root.resolve()
    queue_path = queue_path if queue_path.is_absolute() else repo_root / queue_path
    decisions_path = decisions_path if decisions_path.is_absolute() else repo_root / decisions_path
    queue_sha = file_sha256(queue_path)
    queue = _json(queue_path)
    try:
        document = EvdsDecisionDocument.model_validate(_json(decisions_path))
    except ValueError as exc:
        raise EvdsSemanticPromotionError(f"Review karar belgesi geçersiz: {exc}") from exc
    if document.queue_sha256 != queue_sha:
        raise EvdsSemanticPromotionError("Karar belgesi farklı bir review kuyruğuna ait")
    raw_cohorts = queue.get("cohorts")
    if not isinstance(raw_cohorts, list):
        raise EvdsSemanticPromotionError("Review kuyruğunda cohorts listesi yok")
    cohorts = {
        str(item.get("cohort_id")): item
        for item in raw_cohorts
        if isinstance(item, dict) and item.get("cohort_id")
    }
    unknown = sorted({item.cohort_id for item in document.decisions} - set(cohorts))
    if unknown:
        raise EvdsSemanticPromotionError("Kuyrukta olmayan cohort: " + ", ".join(unknown[:5]))

    queue_source = queue.get("source")
    if not isinstance(queue_source, dict):
        raise EvdsSemanticPromotionError("Review kuyruğunun source kaydı yok")
    audit_path = repo_root / str(queue_source.get("audit_path") or "")
    if file_sha256(audit_path) != queue_source.get("audit_sha256"):
        raise EvdsSemanticPromotionError("Review kuyruğunun audit kaynağı değişmiş")
    inventory_path = repo_root / str(queue_source.get("inventory_path") or "")
    if file_sha256(inventory_path) != queue_source.get("inventory_sha256"):
        raise EvdsSemanticPromotionError("Review kuyruğunun envanter kaynağı değişmiş")
    audit = _json(audit_path)
    categories = audit.get("categories")
    raw_candidates = categories.get("native_candidate") if isinstance(categories, dict) else None
    if not isinstance(raw_candidates, list) or not all(
        isinstance(item, str) for item in raw_candidates
    ):
        raise EvdsSemanticPromotionError("Audit native_candidate listesi geçersiz")
    grouped = _series_by_signature(repo_root, set(raw_candidates))
    revisions: dict[str, AcquiredSemanticRevision] = {}
    approved = 0
    rejected = 0
    for decision in document.decisions:
        if decision.decision == "rejected":
            rejected += 1
            continue
        approved += 1
        cohort = cohorts[decision.cohort_id]
        selector = cohort.get("selector")
        if not isinstance(selector, dict):
            raise EvdsSemanticPromotionError(f"{decision.cohort_id}: selector yok")
        signature = (
            str(selector.get("datagroup_code") or ""),
            str(selector.get("catalog_frequency") or ""),
            str(selector.get("unit") or ""),
            str(selector.get("source_default_aggregation") or ""),
        )
        series_ids = grouped.get(signature, [])
        digest = hashlib.sha256("\n".join(series_ids).encode("utf-8")).hexdigest()
        if len(series_ids) != cohort.get("series_count") or digest != cohort.get("series_ids_sha256"):
            raise EvdsSemanticPromotionError(
                f"{decision.cohort_id}: cohort seri listesi envanterle uyuşmuyor"
            )
        if decision.series_groups:
            selected = [series_id for group in decision.series_groups for series_id in group.series_ids]
            if sorted(selected) != series_ids:
                raise EvdsSemanticPromotionError(
                    f"{decision.cohort_id}: series_groups kohortu tam ve benzersiz kapsamıyor"
                )
            assignments = [
                (
                    series_id,
                    AcquiredSemanticRevision(
                        measure_type=group.measure_type,
                        cumulation=decision.cumulation,
                        reset_frequency=decision.reset_frequency,
                        requires_prior_period=decision.requires_prior_period,
                        aggregation_rule=group.aggregation_rule,
                        unit=group.unit,
                        reviewer=decision.reviewer,
                        evidence_url=decision.evidence_url,
                        review_id=decision.cohort_id,
                    ),
                )
                for group in decision.series_groups
                for series_id in group.series_ids
            ]
        else:
            assert decision.measure_type is not None
            revision = AcquiredSemanticRevision(
                measure_type=decision.measure_type,
                cumulation=decision.cumulation,
                reset_frequency=decision.reset_frequency,
                requires_prior_period=decision.requires_prior_period,
                aggregation_rule=decision.aggregation_rule,
                reviewer=decision.reviewer,
                evidence_url=decision.evidence_url,
                review_id=decision.cohort_id,
            )
            assignments = [(series_id, revision) for series_id in series_ids]
        for series_id, revision in assignments:
            if series_id in revisions:
                raise EvdsSemanticPromotionError(f"Seri iki approved cohort'ta: {series_id}")
            revisions[series_id] = revision

    payload = json.dumps(
        {key: value.model_dump(mode="json") for key, value in sorted(revisions.items())},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return EvdsSemanticPromotionPlan(
        queue_sha256=queue_sha,
        decision_count=len(document.decisions),
        approved_cohorts=approved,
        rejected_cohorts=rejected,
        revisions=revisions,
        digest=hashlib.sha256(payload).hexdigest(),
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--queue", type=Path, required=True)
    parser.add_argument("--decisions", type=Path, required=True)
    parser.add_argument("--apply", metavar="EXPECTED_DIGEST")
    args = parser.parse_args(argv)
    try:
        plan = build_evds_semantic_promotion_plan(
            args.repo_root, queue_path=args.queue, decisions_path=args.decisions
        )
        if args.apply and args.apply != plan.digest:
            raise EvdsSemanticPromotionError("Terfi digest'i dry-run planıyla uyuşmuyor")
        promoted = (
            len(promote_acquired_series_semantics(args.repo_root, plan.revisions))
            if args.apply
            else 0
        )
    except (EvdsSemanticReviewError, EvdsSemanticPromotionError, OSError, ValueError) as exc:
        parser.error(str(exc))
    print(
        json.dumps(
            {
                "mode": "apply" if args.apply else "dry_run",
                "decision_count": plan.decision_count,
                "approved_cohorts": plan.approved_cohorts,
                "rejected_cohorts": plan.rejected_cohorts,
                "series_count": len(plan.revisions),
                "promoted_series_count": promoted,
                "digest": plan.digest,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
