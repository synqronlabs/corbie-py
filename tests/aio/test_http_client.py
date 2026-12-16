"""Tests for asynchronous HTTPS submission."""

from __future__ import annotations

import asyncio
import base64
import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit

import pytest

from corbie import DeliveryBy, DeliveryByMode, Envelope, HTTPError, Message, SMTPError
from corbie._internal.http import HttpResponse
from corbie.aio import Client, HTTPClient
from corbie.errors import CorbieError

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Mapping

USERNAME = "crb_tx_ab12cd34ef56"
SECRET = "supersecret"
REF = "0194f3a2-5c1d-7e00-8a11-2b3c4d5e6f70"


@dataclass
class FakeAsyncTransport:
    """An asynchronous transport returning a scripted response."""

    status: int = 202
    reason: str = "Accepted"
    body: bytes = json.dumps({"message_ref": REF}).encode()
    headers: Mapping[str, str] = field(default_factory=dict)
    failure: Exception | None = None
    requests: list[tuple[str, str, Mapping[str, str], bytes | None, float]] = field(
        default_factory=list
    )

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> HttpResponse:
        if self.failure is not None:
            raise self.failure
        self.requests.append((method, url, headers, body, timeout))
        return HttpResponse(
            status=self.status,
            reason=self.reason,
            body=self.body,
            headers=self.headers,
        )


def message() -> Message:
    return (
        Message()
        .from_("sender@example.com")
        .to("a@example.com")
        .bcc("b@example.com")
        .subject("Hello")
        .text("hello body")
    )


def test_async_http_send() -> None:
    async def run() -> None:
        transport = FakeAsyncTransport()
        async with Client(
            base_url="https://smtp.example.com",
            username=USERNAME,
            secret=SECRET,
            transport=transport,
        ) as client:
            result = await client.send(message())
        assert result.message_ref == REF
        assert result.code == 202
        assert result.message == "202 Accepted"
        assert result.recipients == ()
        method, url, headers, body, timeout = transport.requests[0]
        parts = urlsplit(url)
        assert method == "POST"
        assert parts.path == "/v1/messages"
        assert parse_qs(parts.query, keep_blank_values=True) == {
            "from": ["sender@example.com"],
            "to": ["a@example.com", "b@example.com"],
        }
        assert headers["Content-Type"] == "message/rfc822"
        assert headers["Accept"] == "application/json"
        expected = base64.b64encode(f"{USERNAME}:{SECRET}".encode()).decode()
        assert headers["Authorization"] == f"Basic {expected}"
        assert body is not None and b"Subject: Hello" in body
        assert timeout == 660.0

    asyncio.run(run())


def test_async_http_client_is_usable_as_context_manager() -> None:
    async def run() -> None:
        async with HTTPClient(
            base_url="https://smtp.example.com",
            username=USERNAME,
            secret=SECRET,
            transport=FakeAsyncTransport(),
        ) as client:
            assert isinstance(client, Client)

    asyncio.run(run())


def test_async_http_send_raw_with_async_and_sync_chunks() -> None:
    async def chunks() -> AsyncIterator[bytes]:
        yield b"Subject: Split\r\n\r\n"
        yield b"async body"

    transport = FakeAsyncTransport()
    envelope = Envelope(recipients=("recipient@example.com",))

    async def run() -> None:
        async with Client(
            base_url="https://smtp.example.com",
            username=USERNAME,
            secret=SECRET,
            transport=transport,
        ) as client:
            await client.send_raw(envelope, chunks())
            await client.send_raw(envelope, iter([b"Subject: Sync\r\n\r\n", b"sync body"]))

    asyncio.run(run())
    assert transport.requests[0][3] == b"Subject: Split\r\n\r\nasync body"
    assert parse_qs(urlsplit(transport.requests[0][1]).query, keep_blank_values=True) == {
        "from": [""],
        "to": ["recipient@example.com"],
    }


def test_async_http_error_mapping() -> None:
    body = json.dumps(
        {
            "code": "not_permitted",
            "detail": "sender domain is not granted",
            "smtp": {
                "code": 550,
                "enhanced_code": "5.7.1",
                "message": "sender domain is not granted",
            },
        }
    ).encode()
    transport = FakeAsyncTransport(
        status=403, reason="Forbidden", body=body, headers={"Retry-After": "60"}
    )

    async def run() -> None:
        async with Client(
            base_url="https://smtp.example.com",
            username=USERNAME,
            secret=SECRET,
            transport=transport,
        ) as client:
            with pytest.raises(HTTPError) as info:
                await client.send(message())
        error = info.value
        assert error.status_code == 403
        assert error.code == "not_permitted"
        assert error.retry_after == 60.0
        assert error.permanent is True
        assert error.retryable is False
        assert isinstance(error.smtp, SMTPError)
        assert error.smtp.code == 550

    asyncio.run(run())


def test_async_http_rejects_smtp_only_extensions() -> None:
    transport = FakeAsyncTransport()

    async def run() -> None:
        async with Client(
            base_url="https://smtp.example.com",
            username=USERNAME,
            secret=SECRET,
            transport=transport,
        ) as client:
            with pytest.raises(ValueError, match="DELIVERBY"):
                await client.send(message().require_tls())
            with pytest.raises(ValueError, match="DELIVERBY"):
                await client.send(message().deliver_by(DeliveryBy(600, DeliveryByMode.RETURN)))
            with pytest.raises(ValueError, match="DELIVERBY"):
                await client.send_raw(
                    Envelope(recipients=("recipient@example.com",), require_tls=True), b"raw"
                )

    asyncio.run(run())
    assert transport.requests == []


def test_async_http_transport_failure_preserves_cause() -> None:
    failure = OSError("network down")
    transport = FakeAsyncTransport(failure=failure)

    async def run() -> None:
        async with HTTPClient(
            base_url="https://smtp.example.com",
            username=USERNAME,
            secret=SECRET,
            transport=transport,
        ) as client:
            with pytest.raises(CorbieError, match="submit over HTTPS") as info:
                await client.send_raw(Envelope(recipients=("recipient@example.com",)), b"raw")
        assert info.value.__cause__ is failure

    asyncio.run(run())


def test_async_http_validation_and_host_conflict() -> None:
    with pytest.raises(ValueError, match="http or https"):
        Client(
            base_url="ftp://smtp.example.com",
            username=USERNAME,
            secret=SECRET,
        )
    with pytest.raises(ValueError, match="either host or base_url"):
        Client(
            host="smtp.example.com",
            base_url="https://smtp.example.com",
            username=USERNAME,
            secret=SECRET,
        )
    with pytest.raises(ValueError, match="timeout"):
        HTTPClient(
            base_url="https://smtp.example.com",
            username=USERNAME,
            secret=SECRET,
            timeout=0,
        )
