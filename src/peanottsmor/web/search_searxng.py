"""Admin-configured SearXNG JSON search adapter.

The search endpoint comes only from operator settings (``SEARXNG_BASE_URL``),
never from a user query or result URL. This transport is **not** SafeFetcher:
localhost and private addresses are allowed because the instance is
admin-controlled. Public SearXNG instances must not be used.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import socket
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from urllib.parse import urlencode, urlsplit, urlunsplit

from pydantic import ValidationError

from ..contracts import SearchCandidate, SourceClass, WebSearchArgs, derive_candidate_id
from .errors import WebError
from .source_policy import classify_url

BACKEND_ID = "searxng"
MAX_SEARCH_CANDIDATES = 5
MAX_SEARCH_BODY_BYTES = 1_048_576
DEFAULT_TIMEOUT_SECONDS = 5.0
_RETRYABLE_STATUS = frozenset({502, 503, 504})
_RETRYABLE_EXC = (TimeoutError, ConnectionError, OSError, http.client.HTTPException, socket.timeout)


@dataclass(frozen=True)
class SearchTransportResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes


class SearchTransport(Protocol):
    def get(
        self,
        url: str,
        *,
        params: Mapping[str, str],
        timeout: float,
    ) -> SearchTransportResponse: ...


def query_log_fields(query: str) -> dict[str, object]:
    """Fields safe to log: digest and length, never the plaintext query."""

    return {
        "query_sha256": hashlib.sha256(query.encode("utf-8")).hexdigest(),
        "query_len": len(query),
    }


def validate_searxng_base_url(value: str) -> str:
    """Return a normalised admin base URL or raise ``search_backend_unavailable``.

    Requires http(s) with a host. Rejects userinfo. Does **not** apply
    SafeFetcher public-IP rules: loopback and private hosts are valid for an
    operator-managed instance.
    """

    stripped = (value or "").strip()
    if not stripped:
        raise WebError(
            "search_backend_unavailable",
            "Canlı arama uç noktası yapılandırılmadı",
        )
    parsed = urlsplit(stripped)
    if parsed.scheme not in {"http", "https"}:
        raise WebError(
            "search_backend_unavailable",
            "Canlı arama uç noktası http veya https olmalı",
        )
    if parsed.username is not None or parsed.password is not None or "@" in (parsed.netloc or ""):
        raise WebError(
            "search_backend_unavailable",
            "Canlı arama uç noktası kullanıcı bilgisi içeremez",
        )
    if not parsed.hostname:
        raise WebError(
            "search_backend_unavailable",
            "Canlı arama uç noktasında bir host olmalı",
        )
    path = parsed.path.rstrip("/")
    return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


def searxng_search_endpoint(base_url: str) -> str:
    return validate_searxng_base_url(base_url).rstrip("/") + "/search"


class StdlibSearchTransport:
    """stdlib HTTP GET for the admin SearXNG endpoint. Tests inject a fake."""

    def get(
        self,
        url: str,
        *,
        params: Mapping[str, str],
        timeout: float,
    ) -> SearchTransportResponse:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise WebError("search_backend_unavailable", "Arama uç noktası geçersiz")
        query = urlencode(list(params.items()))
        path = parsed.path or "/"
        if parsed.query:
            query = f"{parsed.query}&{query}" if query else parsed.query
        request_path = f"{path}?{query}" if query else path
        if parsed.scheme == "https":
            connection: http.client.HTTPConnection = http.client.HTTPSConnection(
                parsed.hostname,
                parsed.port or 443,
                timeout=timeout,
            )
        else:
            connection = http.client.HTTPConnection(
                parsed.hostname,
                parsed.port or 80,
                timeout=timeout,
            )
        try:
            connection.request(
                "GET",
                request_path,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "PeanottsmorSearch/1.0",
                },
            )
            response = connection.getresponse()
            body = response.read(MAX_SEARCH_BODY_BYTES + 1)
            if len(body) > MAX_SEARCH_BODY_BYTES:
                raise WebError("search_backend_unavailable", "Arama yanıtı çok büyük")
            headers = {key.lower(): value for key, value in response.getheaders()}
            return SearchTransportResponse(
                status=response.status,
                headers=headers,
                body=body,
            )
        except socket.timeout as exc:
            raise TimeoutError(str(exc)) from exc
        finally:
            connection.close()


class SearxngSearchBackend:
    """``SearchBackend`` over SearXNG ``/search?format=json``. Max 5, no pagination."""

    backend_id = BACKEND_ID

    def __init__(
        self,
        base_url: str,
        *,
        run_id: str,
        transport: SearchTransport | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._endpoint = searxng_search_endpoint(base_url)
        self._run_id = run_id
        self._transport = transport if transport is not None else StdlibSearchTransport()
        self._timeout = timeout_seconds
        self._candidates: dict[str, SearchCandidate] = {}
        self.last_query_log: dict[str, object] | None = None

    def search(self, args: WebSearchArgs) -> tuple[SearchCandidate, ...]:
        self.last_query_log = query_log_fields(args.query)
        response = self._get_with_retry(args.query)
        rows = _parse_results_payload(response)
        candidates: list[SearchCandidate] = []
        for provider_rank, row in enumerate(rows, start=1):
            candidate = _candidate_from_row(
                row,
                run_id=self._run_id,
                rank=provider_rank,
            )
            if candidate is None:
                continue
            self._candidates[candidate.candidate_id] = candidate
            candidates.append(candidate)
            if len(candidates) >= MAX_SEARCH_CANDIDATES:
                break
        return tuple(candidates)

    def resolve(self, candidate_id: str) -> SearchCandidate:
        try:
            return self._candidates[candidate_id]
        except KeyError as exc:
            raise WebError("candidate_not_found", "Arama adayı bulunamadı") from exc

    def _get_with_retry(self, query: str) -> SearchTransportResponse:
        params = {"q": query, "format": "json"}
        last_exc: BaseException | None = None
        for attempt in range(2):
            try:
                response = self._transport.get(
                    self._endpoint,
                    params=params,
                    timeout=self._timeout,
                )
            except WebError:
                raise
            except _RETRYABLE_EXC as exc:
                last_exc = exc
                if attempt == 0:
                    continue
                raise WebError(
                    "resource_unavailable",
                    "Arama servisine ulaşılamadı",
                ) from exc
            if response.status in _RETRYABLE_STATUS:
                if attempt == 0:
                    continue
                raise WebError("resource_unavailable", "Arama servisine ulaşılamadı")
            return response
        raise WebError("resource_unavailable", "Arama servisine ulaşılamadı") from last_exc


def _parse_results_payload(response: SearchTransportResponse) -> tuple[Mapping[str, object], ...]:
    if response.status in _RETRYABLE_STATUS:
        raise WebError("resource_unavailable", "Arama servisine ulaşılamadı")
    if response.status >= 400:
        raise WebError("search_backend_unavailable", "Arama servisi isteği reddetti")
    if response.status != 200:
        raise WebError("search_backend_unavailable", "Arama servisi beklenmeyen durum döndü")
    if not response.body or not response.body.strip():
        raise WebError("search_backend_unavailable", "Arama servisi boş yanıt döndü")
    try:
        payload = json.loads(response.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WebError("search_backend_unavailable", "Arama yanıtı çözülemedi") from exc
    if not isinstance(payload, dict):
        raise WebError("search_backend_unavailable", "Arama yanıtı çözülemedi")
    raw_results = payload.get("results", [])
    if raw_results is None:
        return ()
    if not isinstance(raw_results, list):
        raise WebError("search_backend_unavailable", "Arama yanıtı çözülemedi")
    rows: list[Mapping[str, object]] = []
    for item in raw_results:
        if isinstance(item, dict):
            rows.append(item)
    return tuple(rows)


def _candidate_from_row(
    row: Mapping[str, object],
    *,
    run_id: str,
    rank: int,
) -> SearchCandidate | None:
    raw_url = row.get("url")
    if not isinstance(raw_url, str) or not raw_url.strip():
        return None
    title = _title_from_row(row, raw_url)
    classified = classify_url(raw_url)
    source_class: SourceClass = (
        classified
        if classified in ("reviewed_official", "official_unreviewed", "open_web")
        else "open_web"
    )
    try:
        provisional = SearchCandidate(
            candidate_id="0" * 64,
            run_id=run_id,
            rank=rank,
            url=raw_url,
            title=title,
            published_at=_parse_published_at(row.get("publishedDate")),
            backend_id=BACKEND_ID,
            source_class=source_class,
        )
    except ValidationError:
        return None
    canonical = str(provisional.url)
    candidate_id = derive_candidate_id(run_id, BACKEND_ID, canonical)
    return provisional.model_copy(update={"candidate_id": candidate_id})


def _title_from_row(row: Mapping[str, object], raw_url: str) -> str:
    raw_title = row.get("title")
    if isinstance(raw_title, str) and raw_title.strip():
        return raw_title.strip()[:500]
    host = urlsplit(raw_url).hostname or "untitled"
    return host[:500]


def _parse_published_at(value: object) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None
