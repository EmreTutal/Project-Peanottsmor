"""SSRF-resistant, bounded HTTPS fetcher with an injectable transport."""

from __future__ import annotations

import hashlib
import http.client
import ipaddress
import os
import socket
import ssl
import zlib
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping, Protocol
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

from .errors import WebError
from .tls import (
    TlsTrace,
    TlsTrustPolicy,
    is_certificate_verification_error,
    tls_unverified_error,
)

_CREDENTIAL_QUERY_KEYS = frozenset(
    {
        "access_token",
        "apikey",
        "api_key",
        "auth",
        "authorization",
        "awsaccesskeyid",
        "credential",
        "key",
        "password",
        "sig",
        "signature",
        "token",
    }
)


def _is_credential_query_key(key: str) -> bool:
    normalized = key.strip().casefold().replace("-", "_")
    if normalized in _CREDENTIAL_QUERY_KEYS:
        return True
    return normalized.endswith(("_token", "_signature", "_credential", "_apikey"))


@dataclass(frozen=True)
class FetchLimits:
    max_redirects: int = 2
    timeout_seconds: float = 15.0
    max_transfer_bytes: int = 10 * 1024 * 1024
    max_expanded_bytes: int = 25 * 1024 * 1024

    def __post_init__(self) -> None:
        ceilings = (2, 30.0, 10 * 1024 * 1024, 25 * 1024 * 1024)
        values = (
            self.max_redirects,
            self.timeout_seconds,
            self.max_transfer_bytes,
            self.max_expanded_bytes,
        )
        if any(value <= 0 for value in values):
            raise ValueError("fetch limitleri pozitif olmalı")
        if any(value > ceiling for value, ceiling in zip(values, ceilings, strict=True)):
            raise ValueError("üretim fetch limitleri varsayılan tavanları aşamaz")


@dataclass(frozen=True)
class TransportResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes


class FetchTransport(Protocol):
    def get(
        self,
        url: str,
        *,
        resolved_ip: str,
        timeout_seconds: float,
        max_bytes: int,
    ) -> TransportResponse: ...


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, resolved_ip: str, **kwargs: object) -> None:
        self._resolved_ip = resolved_ip
        super().__init__(host, **kwargs)

    def connect(self) -> None:
        raw = socket.create_connection(
            (self._resolved_ip, self.port), self.timeout, self.source_address
        )
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


class HttpsTransport:
    """Direct HTTPS transport pinned to the address that policy inspected."""

    def __init__(self, *, trust_policy: TlsTrustPolicy | None = None) -> None:
        self.trust_policy = trust_policy or TlsTrustPolicy.from_env()

    def get(
        self,
        url: str,
        *,
        resolved_ip: str,
        timeout_seconds: float,
        max_bytes: int,
    ) -> TransportResponse:
        parsed = urlsplit(url)
        path = parsed.path or "/"
        if parsed.query:
            path += f"?{parsed.query}"
        connection: _PinnedHTTPSConnection | None = None
        try:
            connection = _PinnedHTTPSConnection(
                parsed.hostname or "",
                resolved_ip,
                port=parsed.port or 443,
                timeout=timeout_seconds,
                context=self.trust_policy.ssl_context(),
            )
            connection.request(
                "GET",
                path,
                headers={
                    "Accept": "text/html,text/plain,application/pdf,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,image/*;q=0.8,*/*;q=0.2",
                    "Accept-Encoding": "gzip, deflate",
                    "User-Agent": "PeanottsmorSafeFetcher/1.0",
                    "Host": parsed.netloc,
                },
            )
            response = connection.getresponse()
            declared = response.getheader("Content-Length")
            if declared and declared.isdigit() and int(declared) > max_bytes:
                raise WebError("content_too_large", "Kaynak transfer sınırını aşıyor")
            body = response.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise WebError("content_too_large", "Kaynak transfer sınırını aşıyor")
            return TransportResponse(
                status=response.status,
                headers={key.lower(): value for key, value in response.getheaders()},
                body=body,
            )
        except WebError:
            raise
        except (TimeoutError, socket.timeout) as exc:
            raise WebError("fetch_timeout", "Kaynak zaman sınırında yanıt vermedi") from exc
        except Exception as exc:
            if is_certificate_verification_error(exc):
                raise tls_unverified_error(exc, hostname=parsed.hostname) from exc
            if isinstance(exc, (OSError, http.client.HTTPException, ssl.SSLError)):
                raise WebError(
                    "resource_unavailable", "Kaynağa güvenli bağlantı kurulamadı"
                ) from exc
            raise
        finally:
            if connection is not None:
                connection.close()


@dataclass(frozen=True)
class FetchedResource:
    requested_url: str
    final_url: str
    media_type: str
    content: bytes
    sha256: str
    fetched_at: datetime
    redirect_chain: tuple[str, ...]
    tls: TlsTrace | None = None


_HINT_MEDIA = {
    "html": {"text/html", "application/xhtml+xml"},
    "text": {"text/plain", "text/csv", "application/json", "application/xml", "text/xml"},
    "excel": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-excel",
        "application/ms-excel",
    },
    "pdf": {"application/pdf"},
    "image": {"image/png", "image/jpeg", "image/gif", "image/webp", "image/tiff"},
}


def redact_url_for_storage(url: str) -> str:
    """Drop userinfo and credential-like query values before persistence."""

    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    if parsed.port:
        host = f"{host}:{parsed.port}"
    changed = parsed.username is not None or parsed.password is not None
    redacted_pairs: list[tuple[str, str]] = []
    for key, value in parse_qsl(parsed.query, keep_blank_values=True):
        if _is_credential_query_key(key):
            redacted_pairs.append((key, "[redacted]"))
            changed = True
        else:
            redacted_pairs.append((key, value))
    if not changed:
        return url
    return parsed._replace(
        netloc=host,
        query=urlencode(redacted_pairs, doseq=True),
    ).geturl()


def _normalise_media_type(value: str | None) -> str:
    media_type = (
        (value or "application/octet-stream").split(";", 1)[0].strip().lower()
    )
    # ``application/csv`` is a common non-standard spelling used by otherwise
    # valid public CSV endpoints (including FRED).  Keep one canonical type so
    # sniffing, content hints and the parser registry agree on the document.
    if media_type == "application/csv":
        return "text/csv"
    return media_type


def _sniff_media_type(content: bytes) -> str | None:
    prefix = content[:512].lstrip()
    if content.startswith(b"%PDF-"):
        return "application/pdf"
    if content.startswith(b"PK\x03\x04"):
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if content.startswith((b"II*\x00", b"MM\x00*")):
        return "image/tiff"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    lowered = prefix.lower()
    if lowered.startswith((b"<!doctype html", b"<html", b"<head", b"<body")):
        return "text/html"
    try:
        prefix.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return "text/plain"


def _media_types_compatible(claimed: str, sniffed: str) -> bool:
    if claimed == sniffed or claimed == "application/octet-stream":
        return True
    groups = (
        {"text/html", "application/xhtml+xml"},
        {"text/plain", "text/csv", "application/json", "application/xml", "text/xml"},
        {
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/vnd.ms-excel",
            "application/ms-excel",
        },
    )
    return any(claimed in group and sniffed in group for group in groups)


def _is_public_address(value: str) -> bool:
    address = ipaddress.ip_address(value)
    return address.is_global


def _expanded(body: bytes, encoding: str, limit: int) -> bytes:
    inflater = None
    try:
        if encoding == "gzip":
            inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
            data = inflater.decompress(body, limit + 1)
        elif encoding == "deflate":
            inflater = zlib.decompressobj()
            data = inflater.decompress(body, limit + 1)
        elif encoding in {"", "identity"}:
            data = body
        else:
            raise WebError("unsupported_content_encoding", "İçerik kodlaması desteklenmiyor")
    except zlib.error as exc:
        raise WebError("malformed_document", "Sıkıştırılmış yanıt bozuk") from exc
    if len(data) > limit:
        raise WebError("content_too_large", "Açılmış içerik sınırı aşıyor")
    if inflater is not None and not inflater.eof:
        raise WebError("malformed_document", "Sıkıştırılmış yanıt tamamlanmamış")
    return data


def _upgrade_to_https(url: str) -> str:
    """Ask for the HTTPS address of a plain-HTTP link, never the reverse.

    Search engines return some pages as `http://` (measured live: an official
    Borsa İstanbul page, refused as non-HTTPS every time). Only the scheme
    changes; host, path and every later check stay the same, and a redirect
    back to HTTP is still refused.
    """

    parsed = urlsplit(url)
    if parsed.scheme.lower() == "http" and parsed.hostname and parsed.port in {None, 80}:
        netloc = parsed.netloc.rsplit(":80", 1)[0] if parsed.port == 80 else parsed.netloc
        return parsed._replace(scheme="https", netloc=netloc).geturl()
    return url


class SafeFetcher:
    """Fetch public HTTPS resources without cookies, credentials or unsafe redirects."""

    def __init__(
        self,
        *,
        transport: FetchTransport | None = None,
        limits: FetchLimits | None = None,
        test_allowed_urls: frozenset[str] = frozenset(),
        trust_policy: TlsTrustPolicy | None = None,
        enabled: bool | None = None,
    ) -> None:
        self.trust_policy = trust_policy or TlsTrustPolicy.from_env()
        self.transport = transport or HttpsTransport(trust_policy=self.trust_policy)
        self.limits = limits or FetchLimits()
        self.enabled = (
            os.environ.get("WEB_URL_ENABLED", "1") == "1"
            if enabled is None
            else enabled
        )
        if test_allowed_urls and isinstance(self.transport, HttpsTransport):
            raise ValueError("test URL istisnası yalnız enjekte transport ile kullanılabilir")
        self.test_allowed_urls = test_allowed_urls

    def _validate_url(self, url: str) -> tuple[str, str]:
        parsed = urlsplit(url)
        if url in self.test_allowed_urls:
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                raise WebError("url_policy_denied", "Test URL'si geçersiz")
            if parsed.username or parsed.password:
                raise WebError("url_policy_denied", "Kimlik bilgisi kabul edilmez")
            return parsed.hostname, "127.0.0.1"
        if parsed.scheme != "https" or not parsed.hostname:
            raise WebError("url_policy_denied", "Yalnız public HTTPS kaynakları kabul edilir")
        if parsed.username or parsed.password or (parsed.port not in {None, 443}):
            raise WebError("url_policy_denied", "Kimlik bilgisi veya özel port kabul edilmez")
        hostname = parsed.hostname.rstrip(".").lower()
        try:
            addresses = {
                item[4][0]
                for item in socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
            }
        except socket.gaierror as exc:
            raise WebError("resource_unavailable", "Kaynak adı çözümlenemedi") from exc
        if not addresses or any(not _is_public_address(address) for address in addresses):
            raise WebError("url_policy_denied", "Özel veya yerel ağ adresi kabul edilmez")
        return hostname, sorted(addresses)[0]

    def fetch(self, url: str, *, expected_content_hint: str = "auto") -> FetchedResource:
        if not self.enabled:
            raise WebError("web_url_disabled", "Web URL aracı yönetici tarafından kapatıldı")
        if expected_content_hint not in {"auto", *_HINT_MEDIA}:
            raise WebError("arguments_invalid", "Beklenen içerik türü geçersiz")
        current = _upgrade_to_https(url) if url not in self.test_allowed_urls else url
        chain: list[str] = []
        for redirect_count in range(self.limits.max_redirects + 1):
            _, resolved_ip = self._validate_url(current)
            response = self.transport.get(
                current,
                resolved_ip=resolved_ip,
                timeout_seconds=self.limits.timeout_seconds,
                max_bytes=self.limits.max_transfer_bytes,
            )
            headers = {key.lower(): value for key, value in response.headers.items()}
            if len(response.body) > self.limits.max_transfer_bytes:
                raise WebError("content_too_large", "Kaynak transfer sınırını aşıyor")
            if response.status in {301, 302, 303, 307, 308}:
                location = headers.get("location")
                if not location or redirect_count >= self.limits.max_redirects:
                    raise WebError("unsafe_redirect", "Yönlendirme sınırı veya hedefi geçersiz")
                chain.append(redact_url_for_storage(current))
                current = urljoin(current, location)
                continue
            if response.status < 200 or response.status >= 300:
                raise WebError("resource_unavailable", f"Kaynak HTTP {response.status} döndürdü")
            content = _expanded(
                response.body,
                headers.get("content-encoding", "").lower(),
                self.limits.max_expanded_bytes,
            )
            claimed = _normalise_media_type(headers.get("content-type"))
            sniffed = _sniff_media_type(content)
            if claimed != "application/octet-stream" and sniffed is not None:
                if not _media_types_compatible(claimed, sniffed):
                    raise WebError("mime_mismatch", "Bildirilen ve gözlenen dosya türü uyuşmuyor")
            # Plain-text sniffing cannot distinguish a CSV from arbitrary text.
            # Preserve an explicitly declared CSV type after compatibility has
            # been checked so the bounded CSV parser retains column structure.
            media_type = (
                claimed
                if claimed == "text/csv" and sniffed == "text/plain"
                else sniffed or claimed
            )
            if expected_content_hint != "auto" and media_type not in _HINT_MEDIA[expected_content_hint]:
                raise WebError("mime_mismatch", "Kaynak beklenen içerik türünde değil")
            tls_trace = None
            if isinstance(self.transport, HttpsTransport):
                tls_trace = self.transport.trust_policy.trace()
            return FetchedResource(
                requested_url=url,
                final_url=current,
                media_type=media_type,
                content=content,
                sha256=hashlib.sha256(content).hexdigest(),
                fetched_at=datetime.now(timezone.utc),
                redirect_chain=tuple(chain),
                tls=tls_trace,
            )
        raise WebError("unsafe_redirect", "Yönlendirme sınırı aşıldı")
