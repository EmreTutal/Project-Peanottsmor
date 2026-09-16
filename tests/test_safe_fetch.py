from __future__ import annotations

from dataclasses import dataclass
import gzip
import socket

import pytest

from peanottsmor.web.errors import WebError
from peanottsmor.web.fetch import FetchLimits, SafeFetcher, TransportResponse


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
