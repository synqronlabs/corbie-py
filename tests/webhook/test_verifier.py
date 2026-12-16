"""Tests for signed endpoint request verification, ported from corbie-js."""

from __future__ import annotations

import hashlib
import hmac
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import pytest

from corbie.errors import DecodeError, InvalidSignatureError, PayloadTooLargeError, WebhookError
from corbie.notify import NotificationEvent, NotificationKind
from corbie.webhook import (
    HEADER_EVENT,
    HEADER_LISTENER,
    HEADER_REVISION,
    HEADER_SIGNATURE,
    HEADER_SIGNATURE_KID,
    HEADER_TIMESTAMP,
    HEADER_WEBHOOK_ID,
    Verifier,
    WebhookRequest,
    decode_event,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

SECRET = "whsec_dGVzdHNlY3JldA"
OTHER_SECRET = "whsec_other"
KID = "whk_test"
URL = "https://hooks.example.com/corbie?tenant=acme"
WEBHOOK_ID = "task-123"

BODY = '{"from":"sender@example.net","verdict":"allow"}'


def sign(secret: str, timestamp: str, body: str, *, method: str = "POST", url: str = URL) -> str:
    parts = urlsplit(url)
    target = parts.path if parts.path else "/"
    if parts.query:
        target = f"{target}?{parts.query}"
    canonical = "\n".join(
        [
            timestamp,
            WEBHOOK_ID,
            method,
            parts.netloc.lower(),
            target,
            hashlib.sha256(body.encode()).hexdigest(),
        ]
    )
    digest = hmac.new(secret.encode(), canonical.encode(), hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def make_request(
    body: str = BODY,
    *,
    timestamp: str = "1700000000",
    secret: str = SECRET,
    url: str = URL,
    signature: str | None = None,
    **extra: str,
) -> WebhookRequest:
    headers: Mapping[str, str] = {
        "X-Corbie-Webhook-ID": WEBHOOK_ID,
        "X-Corbie-Timestamp": timestamp,
        "X-Corbie-Signature-Kid": KID,
        "X-Corbie-Signature": signature
        if signature is not None
        else sign(secret, timestamp, body, url=url),
        **extra,
    }
    return WebhookRequest.create("POST", url, headers, body.encode())


def fixed_clock(value: float):
    return lambda: value


def test_body_hash_matches_reference() -> None:
    assert len(BODY.encode()) == 47
    assert (
        hashlib.sha256(BODY.encode()).hexdigest()
        == "5664a43a2f3184c46309324111255567760e50db5ed6742271075abcc67c0d96"
    )


@pytest.mark.parametrize(
    ("secret", "timestamp", "expected"),
    [
        (SECRET, "1700000000", "79fa771222dd7114c307394d5e404b0050e94dba32f62e1c61e86c06691eece2"),
        (SECRET, "1789302600", "385ac10b6cecf4e7843f3344261c8a011f2ac7b622a52089639ae2048080c94f"),
        (
            OTHER_SECRET,
            "1700000000",
            "54c58acc96c480d74ffd78704c11e3631cdb109b1c77ab23fa2d35d74095ca93",
        ),
    ],
)
def test_signature_vectors(secret: str, timestamp: str, expected: str) -> None:
    assert sign(secret, timestamp, BODY) == f"sha256={expected}"


def test_verify_accepts_a_signed_request() -> None:
    Verifier(secret=SECRET, clock=fixed_clock(1700000000)).verify(make_request())


def test_exposes_the_listener_and_revision_header_names() -> None:
    assert HEADER_WEBHOOK_ID == "x-corbie-webhook-id"
    assert HEADER_TIMESTAMP == "x-corbie-timestamp"
    assert HEADER_SIGNATURE == "x-corbie-signature"
    assert HEADER_SIGNATURE_KID == "x-corbie-signature-kid"
    assert HEADER_LISTENER == "x-corbie-listener"
    assert HEADER_REVISION == "x-corbie-revision"
    assert HEADER_EVENT == "x-corbie-event"


def test_listener_and_revision_are_unsigned_context() -> None:
    request = make_request()
    changed = WebhookRequest.create(
        request.method,
        request.url,
        {
            **request.headers,
            HEADER_LISTENER: "listener-other",
            HEADER_REVISION: "9",
        },
        request.body,
    )
    Verifier(secret=SECRET, clock=fixed_clock(1700000000)).verify(changed)


def test_rejects_oversized_body() -> None:
    verifier = Verifier(secret=SECRET, max_body_bytes=16, clock=fixed_clock(1700000000))
    with pytest.raises(PayloadTooLargeError):
        verifier.verify(make_request())


def test_rejects_tampered_body() -> None:
    request = make_request()
    tampered = WebhookRequest.create(
        request.method, request.url, request.headers, request.body + b" "
    )
    with pytest.raises(InvalidSignatureError):
        Verifier(secret=SECRET, clock=fixed_clock(1700000000)).verify(tampered)


def test_rejects_wrong_secret() -> None:
    request = make_request(secret=OTHER_SECRET)
    with pytest.raises(InvalidSignatureError):
        Verifier(secret=SECRET, clock=fixed_clock(1700000000)).verify(request)


@pytest.mark.parametrize(
    "header", ["X-Corbie-Webhook-ID", "X-Corbie-Timestamp", "X-Corbie-Signature"]
)
def test_missing_headers(header: str) -> None:
    request = make_request()
    headers = {
        name: value for name, value in request.headers.items() if name.lower() != header.lower()
    }
    stripped = WebhookRequest.create(request.method, request.url, headers, request.body)
    with pytest.raises(WebhookError):
        Verifier(secret=SECRET, clock=fixed_clock(1700000000)).verify(stripped)


def test_tolerance() -> None:
    request = make_request(timestamp="1699999400")
    with pytest.raises(WebhookError, match="clock skew"):
        Verifier(secret=SECRET, clock=fixed_clock(1700000000)).verify(request)
    Verifier(secret=SECRET, tolerance=0, clock=fixed_clock(1700000000)).verify(request)


def test_key_rotation() -> None:
    request = make_request()
    Verifier(keys={KID: SECRET}, clock=fixed_clock(1700000000)).verify(request)
    with pytest.raises(WebhookError, match="unknown signature key ID"):
        Verifier(keys={"whk_other": SECRET}, clock=fixed_clock(1700000000)).verify(request)


def test_key_rotation_requires_kid() -> None:
    request = make_request()
    headers = {
        name: value
        for name, value in request.headers.items()
        if name.lower() != "x-corbie-signature-kid"
    }
    without_kid = WebhookRequest.create(request.method, request.url, headers, request.body)
    with pytest.raises(WebhookError, match="missing signature key ID"):
        Verifier(keys={KID: SECRET}, clock=fixed_clock(1700000000)).verify(without_kid)


def test_unsupported_scheme() -> None:
    request = make_request(signature="sha1=deadbeef")
    with pytest.raises(WebhookError, match="unsupported signature algorithm"):
        Verifier(secret=SECRET, clock=fixed_clock(1700000000)).verify(request)


def test_request_target_is_signed() -> None:
    request = make_request()
    moved = WebhookRequest.create(
        request.method, "https://hooks.example.com/different", request.headers, request.body
    )
    with pytest.raises(InvalidSignatureError):
        Verifier(secret=SECRET, clock=fixed_clock(1700000000)).verify(moved)


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"secret": ""},
        {"keys": {"": SECRET}},
        {"keys": {KID: ""}},
        {"secret": SECRET, "tolerance": -1},
        {"secret": SECRET, "max_body_bytes": 0},
    ],
)
def test_invalid_options(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        Verifier(**kwargs)  # type: ignore[arg-type]


ATTEMPT_BODY = (
    '{"channel":"smtp","task_id":"task-1","tenant_id":"tenant-1",'
    '"listener_id":"listener-1","status":"delivered","attempt":1,'
    '"occurred_at_utc":1700000000}'
)


def test_verify_event_decodes_attempt_delivery() -> None:
    request = make_request(ATTEMPT_BODY, **{HEADER_EVENT: "attempt"})
    verifier = Verifier(secret=SECRET, clock=fixed_clock(1700000000))
    event = verifier.verify_event(request)
    assert isinstance(event, NotificationEvent)
    assert event.kind is NotificationKind.ATTEMPT
    assert event.attempt is not None
    assert event.attempt.task_id == "task-1"
    assert event.attempt.status == "delivered"
    assert verifier.verify_notification(request) == event


def test_verify_event_requires_event_header() -> None:
    request = make_request(ATTEMPT_BODY)
    verifier = Verifier(secret=SECRET, clock=fixed_clock(1700000000))
    with pytest.raises(WebhookError, match="event header"):
        verifier.verify_event(request)


def test_verify_event_checks_signature_before_event_header() -> None:
    request = make_request(ATTEMPT_BODY, secret=OTHER_SECRET, **{HEADER_EVENT: "attempt"})
    verifier = Verifier(secret=SECRET, clock=fixed_clock(1700000000))
    with pytest.raises(InvalidSignatureError):
        verifier.verify_event(request)


def test_verify_event_rejects_oversized_body() -> None:
    request = make_request(ATTEMPT_BODY, **{HEADER_EVENT: "attempt"})
    verifier = Verifier(
        secret=SECRET,
        clock=fixed_clock(1700000000),
        max_body_bytes=16,
    )
    with pytest.raises(PayloadTooLargeError):
        verifier.verify_event(request)


def test_verify_event_probes_unknown_kind_and_rejects_bad_body() -> None:
    request = make_request(ATTEMPT_BODY, **{HEADER_EVENT: "future_event"})
    verifier = Verifier(secret=SECRET, clock=fixed_clock(1700000000))
    assert verifier.verify_event(request).kind is NotificationKind.ATTEMPT

    invalid = make_request("{", **{HEADER_EVENT: "attempt"})
    with pytest.raises(DecodeError):
        verifier.verify_event(invalid)


def test_webhook_decode_event_exports_notify_decoder() -> None:
    event = decode_event(" attempt ", ATTEMPT_BODY.encode())
    assert event.kind is NotificationKind.ATTEMPT
    assert event.attempt is not None
    assert event.attempt.task_id == "task-1"
