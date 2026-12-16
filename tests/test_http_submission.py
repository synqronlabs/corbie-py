"""Tests for HTTPS submission, ported from the Go SDK."""

from __future__ import annotations

import base64
import json
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit

import pytest

from corbie import (
    Client,
    DeliveryBy,
    DeliveryByMode,
    Envelope,
    HTTPClient,
    HTTPError,
    Message,
    SubmissionError,
)
from corbie._internal.http import HttpResponse
from corbie.errors import CorbieError

if TYPE_CHECKING:
    from collections.abc import Mapping

USERNAME = "crb_tx_ab12cd34ef56"
SECRET = "supersecret"
REF = "0194f3a2-5c1d-7e00-8a11-2b3c4d5e6f70"


@dataclass
class FakeTransport:
    """A synchronous transport returning a scripted response."""

    status: int = 202
    reason: str = "Accepted"
    body: bytes = json.dumps({"message_ref": REF}).encode()
    headers: Mapping[str, str] = field(default_factory=dict)
    failure: Exception | None = None
    requests: list[tuple[str, str, Mapping[str, str], bytes | None, float]] = field(
        default_factory=list
    )

    def request(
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


def make_client(transport: FakeTransport, **overrides: object) -> HTTPClient:
    options: dict[str, object] = {
        "base_url": "https://smtp.example.com",
        "username": USERNAME,
        "secret": SECRET,
        "transport": transport,
    }
    options.update(overrides)
    return HTTPClient(**options)  # type: ignore[arg-type]


def test_client_selects_http_transport_with_base_url() -> None:
    transport = FakeTransport()
    client = Client(
        base_url="https://smtp.example.com",
        username=USERNAME,
        secret=SECRET,
        transport=transport,
    )
    result = client.send(message())
    assert result.message_ref == REF
    assert len(transport.requests) == 1


def test_http_send_posts_message_and_envelope() -> None:
    transport = FakeTransport()
    result = make_client(transport).send(message())
    method, url, headers, body, timeout = transport.requests[0]
    parts = urlsplit(url)
    query = parse_qs(parts.query, keep_blank_values=True)
    assert method == "POST"
    assert parts.scheme == "https"
    assert parts.netloc == "smtp.example.com"
    assert parts.path == "/v1/messages"
    assert query == {
        "from": ["sender@example.com"],
        "to": ["a@example.com", "b@example.com"],
    }
    assert headers["Content-Type"] == "message/rfc822"
    assert headers["Accept"] == "application/json"
    expected_auth = base64.b64encode(f"{USERNAME}:{SECRET}".encode()).decode()
    assert headers["Authorization"] == f"Basic {expected_auth}"
    assert body is not None
    for expected in (b"From: sender@example.com", b"Subject: Hello", b"hello body"):
        assert expected in body
    assert timeout == 660.0
    assert result.message_ref == REF
    assert result.code == 202
    assert result.message == "202 Accepted"
    assert result.recipients == ()


@pytest.mark.parametrize(
    ("base_url", "expected_path"),
    [
        ("https://smtp.example.com", "/v1/messages"),
        ("https://smtp.example.com/", "/v1/messages"),
        ("https://smtp.example.com/prefix", "/prefix/v1/messages"),
        ("https://smtp.example.com/prefix/", "/prefix/v1/messages"),
        ("https://smtp.example.com/v1/messages", "/v1/messages"),
        ("http://127.0.0.1:8080", "/v1/messages"),
    ],
)
def test_http_base_url_resolves_messages_path(base_url: str, expected_path: str) -> None:
    transport = FakeTransport()
    client = make_client(transport, base_url=base_url)
    client.send_raw(Envelope(recipients=("recipient@example.com",)), b"raw")
    assert urlsplit(transport.requests[0][1]).path == expected_path


def test_http_null_sender_and_send_raw_preserve_body() -> None:
    transport = FakeTransport(body=b'{"message_ref":"ref-1"}')
    raw = b"From: sender@example.com\r\nTo: recipient@example.com\r\n\r\nbody\r\n"
    client = make_client(transport, base_url="https://smtp.example.com/")
    result = client.send_raw(Envelope(recipients=("recipient@example.com",)), raw)
    _method, url, _headers, body, _timeout = transport.requests[0]
    query = parse_qs(urlsplit(url).query, keep_blank_values=True)
    assert query == {"from": [""], "to": ["recipient@example.com"]}
    assert body == raw
    assert result.message_ref == "ref-1"


def test_http_send_raw_collects_chunks() -> None:
    transport = FakeTransport()
    envelope = Envelope(sender="sender@example.com", recipients=("recipient@example.com",))
    chunks = [b"Subject: Split\r\n\r\n", b"body"]
    make_client(transport).send_raw(envelope, iter(chunks))
    assert transport.requests[0][3] == b"Subject: Split\r\n\r\nbody"


def test_http_timeout_option_is_forwarded() -> None:
    transport = FakeTransport()
    make_client(transport, timeout=12.5).send_raw(
        Envelope(recipients=("recipient@example.com",)), b"raw"
    )
    assert transport.requests[0][4] == 12.5


def test_http_error_mapping() -> None:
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
    transport = FakeTransport(
        status=403, reason="Forbidden", body=body, headers={"Retry-After": "60"}
    )
    with pytest.raises(HTTPError) as info:
        make_client(transport).send(message())
    error = info.value
    assert error.status_code == 403
    assert error.code == "not_permitted"
    assert error.detail == "sender domain is not granted"
    assert error.message == "sender domain is not granted"
    assert error.retry_after == 60.0
    assert error.permanent is True
    assert error.retryable is False
    assert error.smtp is not None
    assert error.smtp.code == 550
    assert error.smtp.enhanced_code == "5.7.1"
    assert error.smtp.message == "sender domain is not granted"
    assert error.__cause__ is error.smtp
    assert str(error) == "mail: HTTP submission 403 not_permitted: sender domain is not granted"
    assert SubmissionError is HTTPError


@pytest.mark.parametrize(
    ("status", "permanent", "retryable"),
    [
        (400, True, False),
        (401, True, False),
        (413, True, False),
        (422, True, False),
        (429, False, True),
        (500, False, True),
        (503, False, True),
    ],
)
def test_http_error_classification(status: int, permanent: bool, retryable: bool) -> None:
    transport = FakeTransport(status=status, reason="Status", body=b"{}")
    with pytest.raises(HTTPError) as info:
        make_client(transport).send_raw(Envelope(recipients=("recipient@example.com",)), b"raw")
    assert info.value.permanent is permanent
    assert info.value.retryable is retryable


def test_http_error_smtp_reply_decides_permanent() -> None:
    body = json.dumps(
        {"code": "temporarily_refused", "smtp": {"code": 450, "message": "try later"}}
    ).encode()
    transport = FakeTransport(status=403, reason="Forbidden", body=body)
    with pytest.raises(HTTPError) as info:
        make_client(transport).send_raw(Envelope(recipients=("recipient@example.com",)), b"raw")
    assert info.value.permanent is False
    assert info.value.detail == ""
    assert str(info.value) == "mail: HTTP submission 403 temporarily_refused: try later"


@pytest.mark.parametrize("value", ["", "0", "-5", "soon"])
def test_http_retry_after_invalid_or_negative_is_zero(value: str) -> None:
    transport = FakeTransport(
        status=503, reason="Service Unavailable", body=b"{}", headers={"Retry-After": value}
    )
    with pytest.raises(HTTPError) as info:
        make_client(transport).send_raw(Envelope(recipients=("recipient@example.com",)), b"raw")
    assert info.value.retry_after == 0.0


def test_http_retry_after_accepts_http_date() -> None:
    value = format_datetime(datetime.now(UTC) + timedelta(seconds=120), usegmt=True)
    transport = FakeTransport(
        status=429,
        reason="Too Many Requests",
        body=b'{"code":"rate_limited"}',
        headers={"retry-after": value},
    )
    with pytest.raises(HTTPError) as info:
        make_client(transport).send_raw(Envelope(recipients=("recipient@example.com",)), b"raw")
    assert 0.0 < info.value.retry_after <= 125.0


def test_http_error_detail_fallbacks() -> None:
    transport = FakeTransport(status=403, reason="Forbidden", body=b"not json")
    with pytest.raises(HTTPError) as info:
        make_client(transport).send_raw(Envelope(recipients=("recipient@example.com",)), b"raw")
    assert info.value.detail == "403 Forbidden"

    transport = FakeTransport(status=403, reason="Forbidden", body=b'{"error":"nope"}')
    with pytest.raises(HTTPError) as info:
        make_client(transport).send_raw(Envelope(recipients=("recipient@example.com",)), b"raw")
    assert info.value.detail == "nope"


def test_http_rate_limit_is_retryable() -> None:
    transport = FakeTransport(
        status=429,
        reason="Too Many Requests",
        body=b'{"code":"rate_limited","detail":"slow down"}',
    )
    with pytest.raises(HTTPError) as info:
        make_client(transport).send_raw(
            Envelope(sender="sender@example.com", recipients=("recipient@example.com",)),
            b"message",
        )
    assert info.value.retryable is True
    assert info.value.permanent is False


def test_http_rejects_smtp_only_envelope_extensions() -> None:
    transport = FakeTransport()
    client = make_client(transport)
    with pytest.raises(ValueError, match="DELIVERBY"):
        client.send(message().require_tls())
    with pytest.raises(ValueError, match="DELIVERBY"):
        client.send(message().deliver_by(DeliveryBy(600, DeliveryByMode.RETURN)))
    with pytest.raises(ValueError, match="DELIVERBY"):
        client.send_raw(Envelope(recipients=("recipient@example.com",), require_tls=True), b"raw")
    with pytest.raises(ValueError, match="DELIVERBY"):
        client.send_raw(
            Envelope(
                recipients=("recipient@example.com",),
                delivery_by=DeliveryBy(600, DeliveryByMode.RETURN),
            ),
            b"raw",
        )
    assert transport.requests == []


@pytest.mark.parametrize(
    ("overrides", "pattern"),
    [
        ({"base_url": ""}, "base URL"),
        ({"base_url": "   "}, "base URL"),
        ({"base_url": "ftp://smtp.example.com"}, "http or https"),
        ({"base_url": "https:///path"}, "host"),
        ({"base_url": "https://smtp.example.com:bad"}, "port"),
        ({"username": ""}, "username"),
        ({"secret": ""}, "secret"),
        ({"timeout": 0}, "timeout"),
    ],
)
def test_http_validation(overrides: dict[str, object], pattern: str) -> None:
    options: dict[str, object] = {
        "base_url": "https://smtp.example.com",
        "username": USERNAME,
        "secret": SECRET,
        "transport": FakeTransport(),
    }
    options.update(overrides)
    with pytest.raises(ValueError, match=pattern):
        HTTPClient(**options)  # type: ignore[arg-type]


def test_http_base_url_and_host_are_mutually_exclusive() -> None:
    with pytest.raises(ValueError, match="either host or base_url"):
        Client(
            host="smtp.example.com",
            base_url="https://smtp.example.com",
            username=USERNAME,
            secret=SECRET,
        )


def test_http_requires_base_url_when_host_missing() -> None:
    with pytest.raises(ValueError, match="host is required"):
        Client(username=USERNAME, secret=SECRET)


def test_http_requires_message_and_envelope_types() -> None:
    client = make_client(FakeTransport())
    with pytest.raises(TypeError, match="message is required"):
        client.send("not a message")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="envelope is required"):
        client.send_raw("not an envelope", b"raw")  # type: ignore[arg-type]


def test_http_rejects_invalid_envelopes_before_sending() -> None:
    transport = FakeTransport()
    client = make_client(transport)
    with pytest.raises(ValueError, match="at least one recipient"):
        client.send_raw(Envelope(sender="sender@example.com"), b"raw")
    with pytest.raises(ValueError, match="mail:"):
        client.send_raw(
            Envelope(sender="not an address", recipients=("recipient@example.com",)), b"raw"
        )
    with pytest.raises(ValueError, match="mail:"):
        client.send_raw(
            Envelope(sender="sender@example.com", recipients=("not an address",)), b"raw"
        )
    assert transport.requests == []


def test_http_accepted_response_body_variants() -> None:
    envelope = Envelope(recipients=("recipient@example.com",))
    result = make_client(FakeTransport(body=b"")).send_raw(envelope, b"raw")
    assert result.message_ref == ""
    assert result.code == 202

    for body in (b"not json", b"[]", b'{"message_ref": 1}'):
        with pytest.raises(CorbieError, match="decode HTTP submission response"):
            make_client(FakeTransport(body=body)).send_raw(envelope, b"raw")


def test_http_rejects_oversized_response() -> None:
    transport = FakeTransport(body=b"x" * ((1 << 20) + 1))
    with pytest.raises(CorbieError, match="exceeds"):
        make_client(transport).send_raw(Envelope(recipients=("recipient@example.com",)), b"raw")


def test_http_transport_failure_preserves_cause() -> None:
    failure = OSError("network down")
    transport = FakeTransport(failure=failure)
    with pytest.raises(CorbieError, match="submit over HTTPS") as info:
        make_client(transport).send_raw(Envelope(recipients=("recipient@example.com",)), b"raw")
    assert info.value.__cause__ is failure


def test_http_close_is_idempotent_and_transport_remains_usable() -> None:
    transport = FakeTransport()
    with make_client(transport) as client:
        client.close()
        client.close()
        result = client.send_raw(Envelope(recipients=("recipient@example.com",)), b"raw")
    assert result.message_ref == REF


def test_http_default_urllib_transport_posts_to_local_server() -> None:
    captured: dict[str, object] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            captured["path"] = self.path
            captured["headers"] = {key.lower(): value for key, value in self.headers.items()}
            captured["body"] = body
            response = json.dumps({"message_ref": REF}).encode()
            self.send_response(202)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            del format, args

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host = str(server.server_address[0])
        port = int(server.server_address[1])
        client = HTTPClient(
            base_url=f"http://{host}:{port}",
            username=USERNAME,
            secret=SECRET,
        )
        result = client.send(message())
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert result.message_ref == REF
    path = str(captured["path"])
    parts = urlsplit(path)
    assert parts.path == "/v1/messages"
    assert parse_qs(parts.query, keep_blank_values=True)["from"] == ["sender@example.com"]
    headers = captured["headers"]
    assert isinstance(headers, dict)
    assert headers["content-type"] == "message/rfc822"
    assert headers["accept"] == "application/json"
    expected = base64.b64encode(f"{USERNAME}:{SECRET}".encode()).decode()
    assert headers["authorization"] == f"Basic {expected}"
    assert b"Subject: Hello" in captured["body"]  # type: ignore[operator]
