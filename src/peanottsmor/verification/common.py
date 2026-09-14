"""The check every result must pass: is the answer attached to its evidence.

A number without a traceable source is the failure mode this whole project
exists to prevent, so this runs for every recipe rather than being declared per
recipe. It checks the binding, not the arithmetic: which dataset, which series,
which published sources.
"""

from __future__ import annotations

import re

from ..contracts.orchestration import VerificationCheck
from .base import VerificationInput, failed, passed


VERIFIER_ID = "common.evidence_binding"
RULE = (
    "Sonuç, pinlenmiş veri seti hash'ine, en az bir seri kimliğine ve en az bir "
    "yayımlanmış kaynağa bağlı olmalı"
)
FAILURE_CODE = "evidence_binding_incomplete"

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def verify_evidence_binding(data: VerificationInput) -> VerificationCheck:
    evidence = data.evidence
    missing: list[str] = []

    if not str(evidence.get("evidence_id", "")).strip():
        missing.append("evidence_id")

    dataset_hash = evidence.get("dataset_sha256")
    if not isinstance(dataset_hash, str) or not _SHA256.match(dataset_hash):
        # A truncated or absent hash cannot identify the input file, so a later
        # reader could not tell which data produced this table.
        missing.append("dataset_sha256")

    series_ids = evidence.get("series_ids")
    if not isinstance(series_ids, (list, tuple)) or not series_ids:
        missing.append("series_ids")

    if not data.sources:
        missing.append("sources")
    elif any(not str(source).startswith("https://") for source in data.sources):
        missing.append("sources_not_published_urls")

    if missing:
        return failed(
            VERIFIER_ID,
            RULE,
            failure_code=FAILURE_CODE,
            observed=f"eksik: {', '.join(missing)}",
        )
    return passed(
        VERIFIER_ID,
        RULE,
        observed=f"{len(series_ids)} seri, {len(data.sources)} kaynak",
    )
