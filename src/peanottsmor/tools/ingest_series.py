"""Public boundary for acquiring one explicitly described series into the session."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..contracts import ApprovalRequest, DecisionKind, ExecutionStatus, ToolResult
from ..lakehouse import (
    ExternalSeriesPromotion,
    evaluate_approval,
    promote_external_monthly_series,
)
from ..web.fetch import SafeFetcher, redact_url_for_storage
from ..web.monthly_series import (
    MonthlySeriesExtractionRequest,
    MonthlySeriesFetch,
    fetch_monthly_series,
)
from ..web.parsers import OcrEngine
from .boundary import ToolOutcome, call_tool

TOOL_NAME = "ingest_series"


class IngestSeriesRequest(MonthlySeriesExtractionRequest):
    """Flat, bounded arguments supplied by the caller for one source series."""


@dataclass(frozen=True)
class IngestSeriesCall:
    """Public envelope plus in-process references needed by orchestration."""

    result: ToolResult
    approval_request: ApprovalRequest | None = None
    fetched: MonthlySeriesFetch | None = None
    promotion: ExternalSeriesPromotion | None = None


def run_ingest_series(
    request: IngestSeriesRequest,
    *,
    repo_root: Path,
    fetcher: SafeFetcher,
    approved: bool = False,
    ocr_engine: OcrEngine | None = None,
) -> IngestSeriesCall:
    """Fetch, extract and admit one series after control-plane approval.

    ``approved`` is deliberately not a request field.  A planner can describe
    the source, but it cannot grant its own permission to perform a live fetch.
    """

    held: dict[str, object] = {}

    def handler() -> ToolOutcome:
        safe_url = redact_url_for_storage(request.url)
        approval = evaluate_approval(
            DecisionKind.EXTERNAL_FETCH,
            impact_details={
                "target_url": safe_url,
                "series_name": request.series_name,
                "writes_catalog": False,
                "writes_session": True,
            },
            custom_title="Harici Veri Edinme Onayı",
            custom_summary=(
                f"{safe_url} adresinden {request.series_name!r} serisi alınacak, "
                "kalite kapısından geçerse yalnız bu oturumun geçici alanına "
                "kaydedilecek; çekirdek lakehouse değişmez ve veri oturumla "
                "birlikte silinir. Reddederseniz ağ çağrısı ve veri yazımı yapılmayacak."
            ),
        )
        if approval is not None and not approved:
            held["approval"] = approval
            return ToolOutcome(
                status=ExecutionStatus.WAITING,
                error_code="approval_required",
                summary={
                    "decision_kind": approval.decision_kind.value,
                    "target_url": safe_url,
                },
                warnings_tr=(approval.summary_tr,),
            )

        fetched = fetch_monthly_series(
            request,
            fetcher=fetcher,
            ocr_engine=ocr_engine,
        )
        held["fetched"] = fetched
        promotion = promote_external_monthly_series(repo_root, fetched)
        held["promotion"] = promotion
        observations = fetched.series.observations
        return ToolOutcome(
            summary={
                "series_id": promotion.series_id,
                "dataset_id": promotion.dataset_id,
                "row_count": len(observations),
                "missing_count": sum(item.value is None for item in observations),
                "start_period": observations[0].period,
                "end_period": observations[-1].period,
                "unit": fetched.series.unit,
                "measure_type": fetched.series.measure_type.value,
                "catalog_revision": promotion.series_meta.catalog_revision,
            },
            sources=(fetched.series.source_url,),
        )

    result = call_tool(TOOL_NAME, handler)
    return IngestSeriesCall(
        result=result,
        approval_request=(
            held.get("approval")
            if isinstance(held.get("approval"), ApprovalRequest)
            else None
        ),
        fetched=(
            held.get("fetched")
            if isinstance(held.get("fetched"), MonthlySeriesFetch)
            else None
        ),
        promotion=(
            held.get("promotion")
            if isinstance(held.get("promotion"), ExternalSeriesPromotion)
            else None
        ),
    )
