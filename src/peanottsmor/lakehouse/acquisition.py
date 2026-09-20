"""Lakehouse acquisition pipeline (Faz A).

Connects SourceAdapters into the production pipeline:
`fetch_raw -> normalize -> quality_report -> AcquisitionResult`.

Policy is not enforced here. The adapter is built under the policy
`config/sources` declares for it (`get_source_adapter(..., repo_root=...)`), and
the adapter's own `fetch_raw` is the single gate that checks the host, the
dataset whitelist, the series code pattern, the window and the confirmation. One
gate, one place: a second copy of those rules here would be a second thing to
keep in step, and the copy that is skipped is the one that mattered.

What this module owns is the quality gate. A Silver dataset that is not `pass`
or `ok` never becomes an AcquisitionResult, so nothing downstream has to decide
whether a `suspect` series is good enough to publish from.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from .adapters.protocol import (
    BronzeRef,
    QualityReport,
    SilverRef,
    SourceFetchRequest,
)
from .adapters.registry import get_source_adapter
from .datasets import LakehouseError


class AcquisitionResult(BaseModel):
    """Immutable result of a completed source acquisition pipeline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    bronze_ref: BronzeRef
    silver_ref: SilverRef
    quality_report: QualityReport


def acquire_series(
    repo_root: Path,
    request: SourceFetchRequest,
) -> AcquisitionResult:
    """Execute the bounded acquisition pipeline for a single external source series.

    Fail-closed at every step:

    - Unknown source: `unknown_source_adapter`.
    - Unreadable, missing, ambiguous or incomplete source config:
      `source_config_unreadable` / `source_config_missing` /
      `source_config_ambiguous` / `source_config_invalid`. A config that cannot
      be read is never treated as "no restrictions".
    - Disallowed host, dataset, series code or window: `source_policy_violation`.
    - Unconfirmed request where the policy requires confirmation:
      `approval_required`.
    - Quality report outside {"pass", "ok"}: `acquisition_quality_failed`.
    """
    repo_root = repo_root.resolve()
    adapter = get_source_adapter(request.source_id, repo_root=repo_root)

    # 1. Fetch raw into Bronze (enforces policy, approval and rate limits)
    bronze_ref = adapter.fetch_raw(repo_root, request)

    # 2. Normalize raw payload into Silver
    silver_ref = adapter.normalize(repo_root, bronze_ref)

    # 3. Assess quality of Silver dataset
    report = adapter.quality_report(repo_root, silver_ref)

    # 4. Strict quality gate: fail-closed if suspect or quarantined
    if report.status not in {"pass", "ok"}:
        raise LakehouseError(
            "acquisition_quality_failed",
            f"{request.dataset_id} için kalite kapısı aşılamadı: durum {report.status!r}",
        )

    return AcquisitionResult(
        bronze_ref=bronze_ref,
        silver_ref=silver_ref,
        quality_report=report,
    )
