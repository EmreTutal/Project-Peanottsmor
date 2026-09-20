"""EVDS SourceAdapter implementation (C1).

Bridges EVDS raw ingestion, Bronze manifest, and Silver normalization.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from ...contracts import Frequency
from ...ingestion.evds import DEFAULT_BASE_URL, fetch_series_raw
from ...normalization.materialize import SILVER_ROOT, materialize_evds_silver
from ..datasets import LakehouseError
from .protocol import (
    BronzeRef,
    QualityReport,
    SilverRef,
    SourceAdapter,
    SourceDescriptor,
    SourceFetchRequest,
    SourcePolicy,
)


class EvdsSourceAdapter(SourceAdapter):
    """SourceAdapter for TCMB EVDS3."""

    def __init__(
        self,
        descriptor: SourceDescriptor | None = None,
        policy: SourcePolicy | None = None,
    ) -> None:
        self._descriptor = descriptor or SourceDescriptor(
            source_id="evds",
            display_name="EVDS",
            description="TCMB Elektronik Veri Dağıtım Sistemi",
            supported_frequencies=(Frequency.DAILY, Frequency.WEEKLY, Frequency.MONTHLY),
            requires_auth=True,
            default_base_url=DEFAULT_BASE_URL,
        )
        self._policy = policy or SourcePolicy(
            allowed_hosts=("evds3.tcmb.gov.tr",),
            auth_type="header",
            max_range_months=120,
            rate_limit_per_minute=60,
            require_confirmation=True,
        )
        self._fetch_times: list[float] = []

    @property
    def descriptor(self) -> SourceDescriptor:
        return self._descriptor

    @property
    def policy(self) -> SourcePolicy:
        return self._policy

    def _validate_host(self, url: str) -> None:
        parsed = urlparse(url)
        host = parsed.netloc or parsed.path.split("/")[0]
        if host not in self._policy.allowed_hosts:
            raise LakehouseError(
                "source_policy_violation",
                f"EVDS host {host!r} izin verilen sunucular listesinde yok: {self._policy.allowed_hosts}",
            )

    def fetch_raw(self, repo_root: Path, request: SourceFetchRequest) -> BronzeRef:
        repo_root = repo_root.resolve()
        base_url = request.extra_params.get("base_url") or self.descriptor.default_base_url
        self._validate_host(base_url)
        if request.source_id != self.descriptor.source_id:
            raise LakehouseError("source_policy_violation", "EVDS adaptörüne farklı source_id verildi")
        if self._policy.allowed_datasets and request.dataset_id not in self._policy.allowed_datasets:
            raise LakehouseError(
                "source_policy_violation",
                f"EVDS veri kümesi {request.dataset_id!r} izin verilenler listesinde yok",
            )
        if self._policy.series_code_pattern:
            pat = re.compile(self._policy.series_code_pattern)
            for code in request.series_codes:
                if not pat.match(code):
                    raise LakehouseError(
                        "source_policy_violation",
                        f"EVDS seri kodu {code!r} izin verilen desene ({self._policy.series_code_pattern}) uymuyor",
                    )
        try:
            start = datetime.strptime(request.start_date, "%d-%m-%Y")
            end = datetime.strptime(request.end_date, "%d-%m-%Y")
        except ValueError as exc:
            raise LakehouseError("arguments_invalid", "EVDS tarih biçimi GG-AA-YYYY olmalıdır") from exc
        months = (end.year - start.year) * 12 + end.month - start.month + 1
        if months < 1 or months > self._policy.max_range_months:
            raise LakehouseError("source_policy_violation", "EVDS istek dönemi politika sınırını aşıyor")
        if self._policy.require_confirmation and not request.confirmed:
            raise LakehouseError("approval_required", "EVDS ağ çağrısı kullanıcı onayı gerektiriyor")
        now = time.monotonic()
        self._fetch_times = [stamp for stamp in self._fetch_times if now - stamp < 60]
        if len(self._fetch_times) >= self._policy.rate_limit_per_minute:
            raise LakehouseError("source_rate_limited", "EVDS kaynak hız sınırı aşıldı")
        self._fetch_times.append(now)

        api_key = request.extra_params.get("api_key")
        stored = fetch_series_raw(
            repo_root=repo_root,
            dataset_id=request.dataset_id,
            series=request.series_codes,
            start_date=request.start_date,
            end_date=request.end_date,
            api_key=api_key,
            base_url=base_url,
        )

        manifest = json.loads(stored.manifest_path.read_text(encoding="utf-8"))
        files = manifest.get("files", [])
        raw_file = files[0] if files else {}
        return BronzeRef(
            ingest_id=stored.ingest_id,
            dataset_id=request.dataset_id,
            raw_sha256=raw_file.get("sha256", ""),
            raw_path=stored.raw_path.relative_to(repo_root).as_posix(),
            manifest_path=stored.manifest_path.relative_to(repo_root).as_posix(),
            size_bytes=raw_file.get("size_bytes", 0),
            fetched_at=manifest.get("fetched_at", ""),
            request_url=(manifest.get("request") or {}).get("url", ""),
            series_id=request.series_id or request.dataset_id,
            series_code=request.series_codes[0] if len(request.series_codes) == 1 else None,
            unit=request.unit,
            frequency=request.frequency,
        )

    def normalize(self, repo_root: Path, bronze_ref: BronzeRef) -> SilverRef:
        repo_root = repo_root.resolve()
        series_id = bronze_ref.series_id or bronze_ref.dataset_id
        if bronze_ref.series_code is None:
            raise LakehouseError(
                "data_precondition_failed",
                "EVDS Bronze referansı tekil series_code taşımıyor",
            )
        silver = materialize_evds_silver(
            repo_root=repo_root,
            ingest_id=bronze_ref.ingest_id,
            series_id=series_id,
            series_code=bronze_ref.series_code,
            unit=bronze_ref.unit,
            frequency=bronze_ref.frequency,
        )
        quality_file = silver.directory / "quality.json"
        quality_status = "unknown"
        if quality_file.is_file():
            try:
                q = json.loads(quality_file.read_text(encoding="utf-8"))
                quality_status = q.get("status", "unknown")
            except Exception:
                pass

        return SilverRef(
            dataset_id=bronze_ref.dataset_id,
            directory_relative_path=silver.directory.relative_to(repo_root).as_posix(),
            observations_sha256=silver.observations_sha256,
            row_count=silver.row_count,
            frequency=bronze_ref.frequency,
            quality_status=quality_status,
            bronze_ingest_id=bronze_ref.ingest_id,
        )

    def quality_report(self, repo_root: Path, silver_ref: SilverRef) -> QualityReport:
        repo_root = repo_root.resolve()
        quality_path = repo_root / silver_ref.directory_relative_path / "quality.json"
        if not quality_path.is_file():
            raise LakehouseError(
                "silver_quality_missing",
                f"{silver_ref.dataset_id} için kalite raporu bulunamadı: {quality_path.as_posix()}",
            )
        data = json.loads(quality_path.read_text(encoding="utf-8"))
        return QualityReport(
            dataset_id=silver_ref.dataset_id,
            status=str(data.get("status", "quarantined")),
            total_observations=int(data.get("row_count", 0)),
            missing_count=int(data.get("missing_value_count", 0)),
            duplicate_count=int(data.get("duplicate_period_count", 0)),
            suspect_count=int(data.get("suspect_count", 0)),
            checks=tuple(data.get("checks", [])),
        )
