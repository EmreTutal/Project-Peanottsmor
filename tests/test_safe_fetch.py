from __future__ import annotations

from dataclasses import dataclass
import gzip
import hashlib
import inspect
import socket
import ssl

import pytest

from peanottsmor.web.errors import WebError
from peanottsmor.web.fetch import (
    FetchLimits,
    HttpsTransport,
    SafeFetcher,
    TransportResponse,
    redact_url_for_storage,
)
from peanottsmor.web.tls import TlsTrustPolicy, tls_unverified_error


@dataclass
class FakeTransport:
    responses: dict[str, TransportResponse]
    calls: int = 0

    def get(self, url: str, **kwargs: object) -> TransportResponse:
        del kwargs
        self.calls += 1
        return self.responses[url]


def response(
    body: bytes,
    *,
    content_type: str = "text/plain",
    status: int = 200,
    location: str | None = None,
) -> TransportResponse:
    headers = {"content-type": content_type}
    if location:
        headers["location"] = location
    return TransportResponse(status=status, headers=headers, body=body)


def test_private_address_is_rejected_before_transport() -> None:
    transport = FakeTransport({})
    fetcher = SafeFetcher(transport=transport)
    with pytest.raises(WebError, match="Özel") as caught:
        fetcher.fetch("https://127.0.0.1/secret")
    assert caught.value.error_code == "url_policy_denied"
    assert transport.calls == 0


def test_web_url_kill_switch_stops_before_transport() -> None:
    transport = FakeTransport({})
    fetcher = SafeFetcher(transport=transport, enabled=False)
    with pytest.raises(WebError) as caught:
        fetcher.fetch("https://example.com/report")
    assert caught.value.error_code == "web_url_disabled"
    assert transport.calls == 0


def test_storage_redaction_covers_userinfo_and_provider_prefixed_keys() -> None:
    redacted = redact_url_for_storage(
        "https://user:secret@example.com/file?X-Amz-Signature=abc&access_token=def&part=1"
    )
    assert "user" not in redacted
    assert "secret" not in redacted
    assert "abc" not in redacted
    assert "def" not in redacted
    assert "part=1" in redacted


def test_redirect_target_is_revalidated() -> None:
    transport = FakeTransport(
        {
            "https://fixture.test/start": response(
                b"", status=302, location="https://127.0.0.1/internal"
            )
        }
    )
    fetcher = SafeFetcher(
        transport=transport, test_allowed_urls=frozenset({"https://fixture.test/start"})
    )
    with pytest.raises(WebError) as caught:
        fetcher.fetch("https://fixture.test/start")
    assert caught.value.error_code == "url_policy_denied"
    assert transport.calls == 1


def test_mime_mismatch_and_expanded_limit_are_visible() -> None:
    mismatch = SafeFetcher(
        transport=FakeTransport(
            {
                "https://fixture.test/report": response(
                    b"<html>not a pdf</html>", content_type="application/pdf"
                )
            }
        ),
        test_allowed_urls=frozenset({"https://fixture.test/report"}),
    )
    with pytest.raises(WebError) as caught:
        mismatch.fetch("https://fixture.test/report")
    assert caught.value.error_code == "mime_mismatch"

    large = SafeFetcher(
        transport=FakeTransport(
            {"https://fixture.test/large": response(b"x" * 101)}
        ),
        limits=FetchLimits(max_transfer_bytes=100, max_expanded_bytes=100),
        test_allowed_urls=frozenset({"https://fixture.test/large"}),
    )
    with pytest.raises(WebError) as caught:
        large.fetch("https://fixture.test/large")
    assert caught.value.error_code == "content_too_large"


def test_application_csv_alias_is_normalised_for_text_parsing() -> None:
    url = "https://fixture.test/monthly.csv"
    fetcher = SafeFetcher(
        transport=FakeTransport(
            {
                url: response(
                    b"observation_date,value\n2024-01-01,1.0\n",
                    content_type="application/csv",
                )
            }
        ),
        test_allowed_urls=frozenset({url}),
    )

    fetched = fetcher.fetch(url, expected_content_hint="text")

    assert fetched.media_type == "text/csv"


def test_test_host_exception_requires_an_injected_transport() -> None:
    with pytest.raises(ValueError):
        SafeFetcher(test_allowed_urls=frozenset({"http://127.0.0.1:8765/test"}))


def test_compressed_content_is_bounded_after_expansion() -> None:
    url = "https://fixture.test/compressed"
    transport = FakeTransport(
        {
            url: TransportResponse(
                status=200,
                headers={"content-type": "text/plain", "content-encoding": "gzip"},
                body=gzip.compress(b"x" * 101),
            )
        }
    )
    fetcher = SafeFetcher(
        transport=transport,
        limits=FetchLimits(max_expanded_bytes=100),
        test_allowed_urls=frozenset({url}),
    )
    with pytest.raises(WebError) as caught:
        fetcher.fetch(url)
    assert caught.value.error_code == "content_too_large"


def test_any_private_dns_answer_rejects_the_host(monkeypatch: pytest.MonkeyPatch) -> None:
    def mixed_answers(*args: object, **kwargs: object) -> list[tuple[object, ...]]:
        del args, kwargs
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
        ]

    monkeypatch.setattr(socket, "getaddrinfo", mixed_answers)
    transport = FakeTransport({})
    with pytest.raises(WebError) as caught:
        SafeFetcher(transport=transport).fetch("https://rebind.test/report")
    assert caught.value.error_code == "url_policy_denied"
    assert transport.calls == 0


def test_redirect_chain_redacts_signed_query_parameters() -> None:
    start = "https://fixture.test/start?token=SECRETTOKEN"
    middle = "https://fixture.test/mid?Signature=SUPERSECRET&AWSAccessKeyId=AKIAFAKE"
    final = "https://fixture.test/final"
    transport = FakeTransport(
        {
            start: response(b"", status=302, location=middle),
            middle: response(b"", status=302, location=final),
            final: response(b"ok"),
        }
    )
    fetched = SafeFetcher(
        transport=transport,
        test_allowed_urls=frozenset({start, middle, final}),
    ).fetch(start)
    assert fetched.redirect_chain
    joined = " ".join(fetched.redirect_chain)
    assert "SECRETTOKEN" not in joined
    assert "SUPERSECRET" not in joined
    assert "AKIAFAKE" not in joined
    assert redact_url_for_storage(start) == fetched.redirect_chain[0]
    assert "token=%5Bredacted%5D" in fetched.redirect_chain[0] or "token=[redacted]" in fetched.redirect_chain[0]


def test_https_transport_uses_policy_ssl_context(monkeypatch: pytest.MonkeyPatch) -> None:
    policy = TlsTrustPolicy()
    marker = ssl.create_default_context()
    monkeypatch.setattr(TlsTrustPolicy, "ssl_context", lambda self: marker)
    captured: dict[str, object] = {}

    class FakeConnection:
        def __init__(self, host: str, resolved_ip: str, **kwargs: object) -> None:
            del host, resolved_ip
            captured["context"] = kwargs.get("context")
            raise OSError("stop after capturing context")

        def close(self) -> None:
            return None

    monkeypatch.setattr("peanottsmor.web.fetch._PinnedHTTPSConnection", FakeConnection)
    transport = HttpsTransport(trust_policy=policy)
    with pytest.raises(WebError) as caught:
        transport.get(
            "https://example.test/x",
            resolved_ip="8.8.8.8",
            timeout_seconds=1,
            max_bytes=16,
        )
    assert captured["context"] is marker
    assert caught.value.error_code == "resource_unavailable"


def test_transport_timeout_maps_to_fetch_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class SlowConnection:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs

        def request(self, *args: object, **kwargs: object) -> None:
            del args, kwargs
            raise TimeoutError("timed out")

        def close(self) -> None:
            return None

    monkeypatch.setattr("peanottsmor.web.fetch._PinnedHTTPSConnection", SlowConnection)
    transport = HttpsTransport(trust_policy=TlsTrustPolicy())
    with pytest.raises(WebError) as caught:
        transport.get(
            "https://example.test/report",
            resolved_ip="8.8.8.8",
            timeout_seconds=1,
            max_bytes=16,
        )
    assert caught.value.error_code == "fetch_timeout"


def test_ssl_cert_verification_maps_to_tls_unverified(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class BoomConnection:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs

        def request(self, *args: object, **kwargs: object) -> None:
            del args, kwargs
            raise ssl.SSLCertVerificationError("unable to get local issuer certificate")

        def close(self) -> None:
            return None

    monkeypatch.setattr("peanottsmor.web.fetch._PinnedHTTPSConnection", BoomConnection)
    transport = HttpsTransport(trust_policy=TlsTrustPolicy())
    with pytest.raises(WebError) as caught:
        transport.get(
            "https://example.test/report",
            resolved_ip="8.8.8.8",
            timeout_seconds=1,
            max_bytes=16,
        )
    assert caught.value.error_code == "tls_unverified"
    assert "BEGIN CERTIFICATE" not in str(caught.value)
    assert caught.value.diagnostics is not None
    assert caught.value.diagnostics.hostname == "example.test"


def test_tls_unverified_from_fake_transport() -> None:
    class TlsFailingTransport:
        def get(self, url: str, **kwargs: object) -> TransportResponse:
            del kwargs
            raise WebError("tls_unverified", "TLS sertifikası doğrulanamadı") from ssl.SSLCertVerificationError(
                "unable to get local issuer certificate"
            )

    fetcher = SafeFetcher(
        transport=TlsFailingTransport(),
        test_allowed_urls=frozenset({"https://fixture.test/report"}),
    )
    with pytest.raises(WebError) as caught:
        fetcher.fetch("https://fixture.test/report")
    assert caught.value.error_code == "tls_unverified"


def test_tls_policy_keeps_hostname_verification_on() -> None:
    context = TlsTrustPolicy().ssl_context()
    assert context.check_hostname is True
    assert context.verify_mode == ssl.CERT_REQUIRED


def test_fetch_and_tls_modules_never_disable_verification() -> None:
    from peanottsmor.web import fetch, tls

    assert "verify=False" not in inspect.getsource(fetch)
    assert "verify=False" not in inspect.getsource(tls)
    assert "verify=False" not in inspect.getsource(SafeFetcher)
    assert "verify=False" not in inspect.getsource(TlsTrustPolicy)


def test_optional_ca_bundle_hash_is_of_file_bytes(tmp_path) -> None:
    bundle = tmp_path / "reviewed.pem"
    bundle.write_bytes(b"not-a-cert-but-hashed-as-file-bytes")
    policy = TlsTrustPolicy.from_bundle_path(str(bundle))
    assert policy.bundle_sha256 == hashlib.sha256(
        b"not-a-cert-but-hashed-as-file-bytes"
    ).hexdigest()
    assert policy.ca_bundle_path == str(bundle)


def test_ms_excel_content_type_is_compatible_with_xlsx_bytes() -> None:
    fetcher = SafeFetcher(
        transport=FakeTransport(
            {
                "https://fixture.test/xls": response(
                    b"PK\x03\x04" + b"\x00" * 32,
                    content_type="application/ms-excel",
                )
            }
        ),
        test_allowed_urls=frozenset({"https://fixture.test/xls"}),
    )
    fetched = fetcher.fetch("https://fixture.test/xls", expected_content_hint="excel")
    assert fetched.media_type == (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


def test_fetch_limits_allow_thirty_second_reviewed_timeout() -> None:
    assert FetchLimits(timeout_seconds=30.0).timeout_seconds == 30.0
    with pytest.raises(ValueError, match="tavan"):
        FetchLimits(timeout_seconds=30.1)


def test_tls_unverified_message_never_contains_pem() -> None:
    pem = "-----BEGIN CERTIFICATE-----\nMIIFake\n-----END CERTIFICATE-----"
    error = tls_unverified_error(
        ssl.SSLCertVerificationError(pem), hostname="bddk.example"
    )
    assert error.error_code == "tls_unverified"
    assert "BEGIN CERTIFICATE" not in str(error)
    assert "MIIFake" not in str(error)
    assert error.diagnostics.hostname == "bddk.example"
    assert error.diagnostics.reason == "CERTIFICATE_VERIFY_FAILED"
