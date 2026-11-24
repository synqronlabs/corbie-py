"""Tests for signed endpoint request verification, ported from mxraven-js."""

from __future__ import annotations

import hashlib
import hmac
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import pytest

from mxraven.errors import InvalidSignatureError, PayloadTooLargeError, WebhookError
from mxraven.webhook import (
    HEADER_LISTENER,
    HEADER_REVISION,
    HEADER_SIGNATURE,
    HEADER_SIGNATURE_KID,
    HEADER_TIMESTAMP,
    HEADER_WEBHOOK_ID,
    Verifier,
    WebhookRequest,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

SECRET = "whsec_dGVzdHNlY3JldA"
OTHER_SECRET = "whsec_other"
KID = "whk_test"
URL = "https://hooks.example.com/mxraven?tenant=acme"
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
        "X-MxRaven-Webhook-ID": WEBHOOK_ID,
        "X-MxRaven-Timestamp": timestamp,
        "X-MxRaven-Signature-Kid": KID,
        "X-MxRaven-Signature": signature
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
        (SECRET, "1700000000", "cb70ae20d823d10da10cc9ecafed4224b5433ab68fb3ab44314ccbefc677ce06"),
        (SECRET, "1789302600", "3102000a6c1ab22998c4e519b60f945cc0c33836b95f6207ed00b997fc7e911a"),
        (
            OTHER_SECRET,
            "1700000000",
            "9356891083aa3288b6af8f839b611363e9b7b611e2863bad303d20666ff79c1d",
        ),
    ],
)
def test_signature_vectors(secret: str, timestamp: str, expected: str) -> None:
    assert sign(secret, timestamp, BODY) == f"sha256={expected}"


def test_verify_accepts_a_signed_request() -> None:
    Verifier(secret=SECRET, clock=fixed_clock(1700000000)).verify(make_request())


def test_exposes_the_listener_and_revision_header_names() -> None:
    assert HEADER_WEBHOOK_ID == "x-mxraven-webhook-id"
    assert HEADER_TIMESTAMP == "x-mxraven-timestamp"
    assert HEADER_SIGNATURE == "x-mxraven-signature"
    assert HEADER_SIGNATURE_KID == "x-mxraven-signature-kid"
    assert HEADER_LISTENER == "x-mxraven-listener"
    assert HEADER_REVISION == "x-mxraven-revision"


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
    "header", ["X-MxRaven-Webhook-ID", "X-MxRaven-Timestamp", "X-MxRaven-Signature"]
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
        if name.lower() != "x-mxraven-signature-kid"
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
