"""BDDK SourceAdapter implementation (C1).

Bridges BDDK raw ingestion, Bronze manifest, and Silver normalization.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from ...contracts import Frequency
from ...ingestion.bddk import (
    DEFAULT_REPORT_URL,
    FINTURK_REPORT_URL,
    WEEKLY_LANDING_PAGE_URL,
    WEEKLY_REPORT_URL,
    fetch_finturk_raw,
    fetch_monthly_raw,
    fetch_weekly_raw,
)
from ...normalization.materialize import (
    materialize_bddk_silver,
    materialize_bddk_weekly_silver,
    materialize_finturk_silver,
)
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


def _parse_year_month(period_str: str) -> tuple[int, int]:
    clean = period_str.strip().replace("/", "-")
    parts = clean.split("-")
    if len(parts) >= 2:
        try:
            year, month = int(parts[0]), int(parts[1])
            datetime(year, month, 1)
            return year, month
        except ValueError as exc:
            raise LakehouseError(
                "arguments_invalid", f"Geçersiz BDDK dönem biçimi: {period_str!r} (beklenen: YYYY-MM)"
            ) from exc
    raise LakehouseError("arguments_invalid", f"Geçersiz BDDK dönem biçimi: {period_str!r} (beklenen: YYYY-MM)")


class BddkSourceAdapter(SourceAdapter):
    """SourceAdapter for BDDK monthly, weekly and FinTürk bulletin reports."""

    def __init__(
        self,
        descriptor: SourceDescriptor | None = None,
        policy: SourcePolicy | None = None,
    ) -> None:
        self._descriptor = descriptor or SourceDescriptor(
            source_id="bddk",
            display_name="BDDK",
            description="Bankacılık Düzenleme ve Denetleme Kurumu",
            supported_frequencies=(Frequency.MONTHLY, Frequency.WEEKLY, Frequency.QUARTERLY),
            requires_auth=False,
            default_base_url=DEFAULT_REPORT_URL,
        )
        self._policy = policy or SourcePolicy(
            allowed_hosts=("www.bddk.org.tr", "bddk.org.tr"),
            auth_type="none",
            max_range_months=120,
            rate_limit_per_minute=30,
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
                f"BDDK host {host!r} izin verilen sunucular listesinde yok: {self._policy.allowed_hosts}",
            )

    def fetch_raw(self, repo_root: Path, request: SourceFetchRequest) -> BronzeRef:
        repo_root = repo_root.resolve()
        if request.source_id != self.descriptor.source_id:
            raise LakehouseError("source_policy_violation", "BDDK adaptörüne farklı source_id verildi")
        family = request.extra_params.get("family", "monthly").lower()
        if family not in {"monthly", "weekly", "finturk"}:
            raise LakehouseError("arguments_invalid", f"Bilinmeyen BDDK rapor ailesi: {family!r}")
        preliminary_url = request.extra_params.get("report_url") or {
            "monthly": DEFAULT_REPORT_URL,
            "weekly": WEEKLY_REPORT_URL,
            "finturk": FINTURK_REPORT_URL,
        }[family]
        self._validate_host(preliminary_url)
        if family == "weekly":
            self._validate_host(request.extra_params.get("landing_url") or WEEKLY_LANDING_PAGE_URL)
        self._validate_request_policy(request)
        party = request.extra_params.get("party", "10001")
        request_currency = request.extra_params.get("currency", "TL")
        item_column = request.extra_params.get("item_column") or (
            request.series_codes[0] if request.series_codes else "1534"
        )
        value_column = request.extra_params.get("value_column", "TOPLAM")

        if family == "monthly":
            self._require_frequency(request, Frequency.MONTHLY)
            report_url = request.extra_params.get("report_url") or DEFAULT_REPORT_URL
            self._validate_host(report_url)
            start_year, start_month = _parse_year_month(request.start_date)
            end_year, end_month = _parse_year_month(request.end_date)
            self._validate_month_window(start_year, start_month, end_year, end_month)
            stored = fetch_monthly_raw(
                repo_root=repo_root,
                dataset_id=request.dataset_id,
                start_year=start_year,
                start_month=start_month,
                end_year=end_year,
                end_month=end_month,
                item_column=item_column,
                party=party,
                currency=request_currency,
                report_url=report_url,
            )
            dimensions = {
                "family": family,
                "party": party,
                "currency": value_column,
                "request_currency": request_currency,
            }
            series_code = item_column
            frequency = Frequency.MONTHLY
        elif family == "weekly":
            self._require_frequency(request, Frequency.WEEKLY)
            report_url = request.extra_params.get("report_url") or WEEKLY_REPORT_URL
            landing_url = request.extra_params.get("landing_url") or WEEKLY_LANDING_PAGE_URL
            self._validate_host(report_url)
            self._validate_host(landing_url)
            self._validate_date_window(request.start_date, request.end_date)
            stored = fetch_weekly_raw(
                repo_root=repo_root,
                dataset_id=request.dataset_id,
                start_date=request.start_date,
                end_date=request.end_date,
                item_column=item_column,
                party=party,
                currency=request_currency,
                landing_url=landing_url,
                report_url=report_url,
            )
            dimensions = {
                "family": family,
                "party": party,
                "currency": value_column,
                "request_currency": request_currency,
                "item_column": item_column,
            }
            series_code = item_column
            frequency = Frequency.WEEKLY
        else:
            self._require_frequency(request, Frequency.QUARTERLY)
            table_id = request.extra_params.get("table_id") or item_column
            report_url = request.extra_params.get("report_url") or FINTURK_REPORT_URL
            self._validate_host(report_url)
            period_year, period_month = _parse_year_month(request.end_date)
            if request.start_date != request.end_date:
                raise LakehouseError("arguments_invalid", "FinTürk isteği tek bir YYYY-MM yayın dönemi olmalıdır")
            stored = fetch_finturk_raw(
                repo_root=repo_root,
                dataset_id=request.dataset_id,
                table_id=table_id,
                period=f"{period_year:04d}-{period_month:02d}",
                party=party,
                city=request.extra_params.get("city", "HEPSİ"),
                report_url=report_url,
            )
            dimensions = {
                "family": family,
                "party": party,
                "table_id": table_id,
                "value_column": value_column,
                "aggregate_entities": request.extra_params.get("aggregate_entities", "HEPSİ,TOPLAM,TÜRKİYE"),
            }
            series_code = table_id
            frequency = Frequency.QUARTERLY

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
            series_code=series_code,
            unit=request.unit,
            frequency=frequency,
            dimensions=dimensions,
        )

    def normalize(self, repo_root: Path, bronze_ref: BronzeRef) -> SilverRef:
        repo_root = repo_root.resolve()
        series_id = bronze_ref.series_id or bronze_ref.dataset_id
        family = bronze_ref.dimensions.get("family") or self._bronze_family(repo_root, bronze_ref.ingest_id)
        if family == "monthly":
            silver = materialize_bddk_silver(
                repo_root=repo_root,
                ingest_id=bronze_ref.ingest_id,
                series_id=series_id,
                unit=bronze_ref.unit,
                party=bronze_ref.dimensions.get("party", "sektor"),
                currency=bronze_ref.dimensions.get("currency", "TOPLAM"),
            )
        elif family == "weekly":
            silver = materialize_bddk_weekly_silver(
                repo_root=repo_root,
                ingest_id=bronze_ref.ingest_id,
                series_id=series_id,
                unit=bronze_ref.unit,
                item_column=bronze_ref.dimensions.get("item_column", bronze_ref.series_code or ""),
                party=bronze_ref.dimensions.get("party", "sektor"),
                currency=bronze_ref.dimensions.get("currency", "TOPLAM"),
            )
        elif family == "finturk":
            aggregate_entities = tuple(
                item.strip()
                for item in bronze_ref.dimensions.get("aggregate_entities", "HEPSİ,TOPLAM,TÜRKİYE").split(",")
                if item.strip()
            )
            silver = materialize_finturk_silver(
                repo_root=repo_root,
                ingest_id=bronze_ref.ingest_id,
                series_id=series_id,
                unit=bronze_ref.unit,
                table_id=bronze_ref.dimensions.get("table_id", bronze_ref.series_code or ""),
                value_column=bronze_ref.dimensions.get("value_column", "TOPLAM"),
                party=bronze_ref.dimensions.get("party", "10001"),
                aggregate_entities=aggregate_entities,
            )
        else:
            raise LakehouseError("data_precondition_failed", f"BDDK Bronze rapor ailesi bilinmiyor: {family!r}")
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
            frequency=Frequency(str(silver.manifest["native_frequency"])),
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

    def _validate_request_policy(self, request: SourceFetchRequest) -> None:
        if self._policy.require_confirmation and not request.confirmed:
            raise LakehouseError("approval_required", "BDDK ağ çağrısı kullanıcı onayı gerektiriyor")
        now = time.monotonic()
        self._fetch_times = [stamp for stamp in self._fetch_times if now - stamp < 60]
        if len(self._fetch_times) >= self._policy.rate_limit_per_minute:
            raise LakehouseError("source_rate_limited", "BDDK kaynak hız sınırı aşıldı")
        self._fetch_times.append(now)

    def _validate_month_window(self, start_year: int, start_month: int, end_year: int, end_month: int) -> None:
        months = (end_year - start_year) * 12 + end_month - start_month + 1
        if months < 1 or months > self._policy.max_range_months:
            raise LakehouseError("source_policy_violation", "BDDK istek dönemi politika sınırını aşıyor")

    def _validate_date_window(self, start_date: str, end_date: str) -> None:
        try:
            start = datetime.strptime(start_date, "%Y-%m-%d")
            end = datetime.strptime(end_date, "%Y-%m-%d")
        except ValueError as exc:
            raise LakehouseError("arguments_invalid", "BDDK haftalık tarih biçimi YYYY-MM-DD olmalıdır") from exc
        if start > end:
            raise LakehouseError("arguments_invalid", "BDDK haftalık başlangıç tarihi bitişten sonra olamaz")
        self._validate_month_window(start.year, start.month, end.year, end.month)

    @staticmethod
    def _require_frequency(request: SourceFetchRequest, expected: Frequency) -> None:
        if request.frequency is not expected:
            raise LakehouseError(
                "arguments_invalid",
                f"{request.extra_params.get('family', 'monthly')} için doğal frekans {expected.value} olmalıdır",
            )

    @staticmethod
    def _bronze_family(repo_root: Path, ingest_id: str) -> str:
        manifest_path = repo_root / "data" / "manifests" / "ingestion" / f"{ingest_id}.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise LakehouseError("data_precondition_failed", f"BDDK Bronze manifesti okunamadı: {ingest_id}") from exc
        family = manifest.get("family")
        return family if isinstance(family, str) else ""
