"""Raw EVDS3 ingestion with the API key only in the request header."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Callable, Sequence
from urllib.parse import quote
from urllib.request import Request

from .common import StoredResponse, utc_now, write_raw_and_manifest
from .http import HttpResponse, send


DEFAULT_BASE_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis"
SERIES_RE = re.compile(r"^[A-Z0-9._]+$")


def build_series_url(
    *,
    base_url: str,
    series: Sequence[str],
    start_date: str,
    end_date: str,
    response_type: str = "json",
) -> str:
    if not series:
        raise ValueError("En az bir EVDS seri kodu gerekir")
    for code in series:
        if not SERIES_RE.fullmatch(code):
            raise ValueError(f"Geçersiz EVDS seri kodu: {code!r}")
    _parse_evds_date(start_date)
    _parse_evds_date(end_date)
    if _parse_evds_date(start_date) > _parse_evds_date(end_date):
        raise ValueError("Başlangıç tarihi bitiş tarihinden sonra olamaz")
    if response_type not in {"json", "csv", "xml"}:
        raise ValueError("EVDS yanıt tipi json, csv veya xml olmalıdır")
    joined = "-".join(series)
    return (
        f"{base_url.rstrip('/')}/series={quote(joined, safe='.-_')}"
        f"&startDate={quote(start_date)}&endDate={quote(end_date)}"
        f"&type={response_type}"
    )


def fetch_series_raw(
    *,
    repo_root: Path,
    dataset_id: str,
    series: Sequence[str],
    start_date: str,
    end_date: str,
    api_key: str | None = None,
    base_url: str | None = None,
    timeout_seconds: float = 60,
    http_send: Callable[..., HttpResponse] = send,
    ingest_id: str | None = None,
) -> StoredResponse:
    resolved_key = api_key or os.environ.get("EVDS_API_KEY")
    if not resolved_key:
        raise RuntimeError(
            "EVDS_API_KEY tanımlı değil. EVDS profilinden anahtarı alıp ortam "
            "değişkeni olarak verin; anahtarı dosyaya veya komut satırına yazmayın."
        )
    resolved_base = base_url or os.environ.get("EVDS_BASE_URL", DEFAULT_BASE_URL)
    url = build_series_url(
        base_url=resolved_base,
        series=series,
        start_date=start_date,
        end_date=end_date,
    )
    request = Request(
        url,
        method="GET",
        headers={
            "key": resolved_key,
            "Accept": "application/json",
            "User-Agent": "Project-Peanottsmor/0.1 (+traceable-ingestion)",
        },
    )
    started_at = utc_now()
    response = http_send(request, timeout_seconds=timeout_seconds)
    _validate_json_response(response.content)

    return write_raw_and_manifest(
        repo_root=repo_root,
        source="evds",
        family=None,
        dataset_id=dataset_id,
        content=response.content,
        extension=".json",
        request_record={
            "method": "GET",
            "url": url,
            "parameters": {
                "series": list(series),
                "start_date": start_date,
                "end_date": end_date,
                "type": "json",
            },
            "credential_transport": "key request header",
            "credentials_included_in_manifest": False,
        },
        response_record={
            "http_status": response.status,
            "content_type": response.content_type,
            "final_url": response.final_url,
        },
        started_at=started_at,
        ingest_id=ingest_id,
    )


def _parse_evds_date(value: str) -> datetime:
    try:
        return datetime.strptime(value, "%d-%m-%Y")
    except ValueError as exc:
        raise ValueError(f"EVDS tarihi gg-aa-yyyy olmalıdır: {value!r}") from exc


def _validate_json_response(content: bytes) -> None:
    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("EVDS yanıtı geçerli JSON değil") from exc
    if isinstance(payload, dict) and payload.get("error"):
        raise ValueError(f"EVDS hatası: {payload['error']}")

