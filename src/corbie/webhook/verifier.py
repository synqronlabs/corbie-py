"""Corbie signed request verification.

Routing scripts call tenant-registered endpoints with ``corbie.http``, and
listener webhook subscriptions POST client notification events to endpoints.
Corbie signs each call with the endpoint's key using the same HMAC-SHA256
scheme. A ``corbie.http`` body is defined by the script; a notification
delivery body is a client notification event. Parse the payload your endpoint
defines after verification.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from corbie.errors import InvalidSignatureError, PayloadTooLargeError, WebhookError
from corbie.notify.event import NotificationEvent, decode_event

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from corbie.webhook.request import WebhookRequest

__all__ = [
    "HEADER_EVENT",
    "HEADER_LISTENER",
    "HEADER_REVISION",
    "HEADER_SIGNATURE",
    "HEADER_SIGNATURE_KID",
    "HEADER_TIMESTAMP",
    "HEADER_WEBHOOK_ID",
    "Verifier",
]

HEADER_WEBHOOK_ID = "x-corbie-webhook-id"
HEADER_TIMESTAMP = "x-corbie-timestamp"
HEADER_SIGNATURE = "x-corbie-signature"
HEADER_SIGNATURE_KID = "x-corbie-signature-kid"
HEADER_LISTENER = "x-corbie-listener"
HEADER_REVISION = "x-corbie-revision"
HEADER_EVENT = "x-corbie-event"

_DEFAULT_TOLERANCE = 300.0
_DEFAULT_MAX_BODY = 1 << 20
_SIGNATURE_SCHEME = "sha256="
_DIGITS = frozenset("0123456789")


class Verifier:
    """Verifies the signature of a signed Corbie request.

    A verifier is safe for concurrent use once constructed. Configure it with
    a signing secret, with per-key secrets for rotation, or both.

    The listener, revision, and event headers identify the call but are not
    part of the signed canonical request. Treat them as context, not as an
    authorization decision.

    This verifies signed ``corbie.http`` calls and signed notification webhook
    deliveries. An endpoint configured with a stored credential is called with
    that credential header instead and carries no ``X-Corbie-*`` headers;
    authenticate it yourself.

    Example:
        ```python
        verifier = Verifier(secret=endpoint_secret)
        verifier.verify(request)
        payload = json.loads(request.body)
        ```

        ```python
        event = verifier.verify_event(request)
        ```

    Args:
        secret: The signing secret, used as literal bytes and never decoded.
        keys: Per-key secrets for rotation, keyed by signing key ID.
        tolerance: The maximum accepted clock skew in seconds; ``0`` disables
            the timestamp check. Defaults to five minutes.
        max_body_bytes: The maximum body size in bytes. Defaults to 1 MiB.
        clock: A callable returning the current Unix time; used for testing.

    Raises:
        ValueError: No secret was supplied or an option is invalid.
    """

    def __init__(
        self,
        *,
        secret: str = "",
        keys: Mapping[str, str] | None = None,
        tolerance: float = _DEFAULT_TOLERANCE,
        max_body_bytes: int = _DEFAULT_MAX_BODY,
        clock: Callable[[], float] | None = None,
    ) -> None:
        """Initialize the verifier."""
        self._secret = secret
        self._keys: dict[str, str] = {}
        for kid, value in (keys or {}).items():
            if not kid.strip():
                message = "webhook: signing key ID must not be empty"
                raise ValueError(message)
            if value == "":
                message = "webhook: signing secret must not be empty"
                raise ValueError(message)
            self._keys[kid] = value
        if secret == "" and not self._keys:
            message = "webhook: a signing secret is required"
            raise ValueError(message)
        if tolerance < 0:
            message = "webhook: tolerance must not be negative"
            raise ValueError(message)
        if max_body_bytes <= 0:
            message = "webhook: maximum body size must be positive"
            raise ValueError(message)
        self._tolerance = tolerance
        self._max_body_bytes = max_body_bytes
        self._clock = clock if clock is not None else time.time

    def verify(self, request: WebhookRequest) -> None:
        """Verify a request's signature.

        Args:
            request: The inbound request.

        Raises:
            InvalidSignatureError: The signature does not match.
            PayloadTooLargeError: The body exceeds the configured limit.
            WebhookError: A required header is missing or the timestamp is
                stale.
        """
        self._check(request)

    def verify_event(self, request: WebhookRequest) -> NotificationEvent:
        """Verify a notification webhook delivery and decode its event.

        `request` is a delivery from a listener webhook subscription: the event
        type comes from :data:`HEADER_EVENT` and the body is the same JSON
        payload a stream worker receives. The signature is checked exactly as
        in :meth:`verify`.

        Args:
            request: The inbound delivery.

        Returns:
            The decoded notification event.

        Raises:
            InvalidSignatureError: The signature does not match.
            PayloadTooLargeError: The body exceeds the configured limit.
            WebhookError: A required header is missing, the event header is
                missing, or the timestamp is stale.
            DecodeError: The body is not a valid notification event.
        """
        self._check(request)
        kind = request.header(HEADER_EVENT).strip()
        if kind == "":
            message = "webhook: missing event header"
            raise WebhookError(message)
        return decode_event(kind, request.body)

    def verify_notification(self, request: WebhookRequest) -> NotificationEvent:
        """Alias for :meth:`verify_event`."""
        return self.verify_event(request)

    def _check(self, request: WebhookRequest) -> None:
        if len(request.body) > self._max_body_bytes:
            message = f"webhook: request body exceeds {self._max_body_bytes} bytes"
            raise PayloadTooLargeError(message)
        webhook_id = request.header(HEADER_WEBHOOK_ID).strip()
        if webhook_id == "":
            message = "webhook: missing webhook ID header"
            raise WebhookError(message)
        timestamp = request.header(HEADER_TIMESTAMP).strip()
        if timestamp == "":
            message = "webhook: missing timestamp header"
            raise WebhookError(message)
        signature = request.header(HEADER_SIGNATURE).strip()
        if signature == "":
            message = "webhook: missing signature header"
            raise WebhookError(message)

        self._check_timestamp(timestamp)
        secret = self._secret_for(request.header(HEADER_SIGNATURE_KID))

        if not signature.startswith(_SIGNATURE_SCHEME):
            message = "webhook: unsupported signature algorithm"
            raise WebhookError(message)
        try:
            provided = bytes.fromhex(signature[len(_SIGNATURE_SCHEME) :])
        except ValueError as error:
            message = "webhook: malformed signature"
            raise WebhookError(message) from error

        expected = _sign(
            secret=secret,
            method=request.method,
            url=request.url,
            timestamp=timestamp,
            webhook_id=webhook_id,
            body=request.body,
        )
        if not hmac.compare_digest(provided, expected):
            raise InvalidSignatureError

    def _check_timestamp(self, timestamp: str) -> None:
        if self._tolerance <= 0:
            return
        if not timestamp or not all(char in _DIGITS for char in timestamp):
            message = f"webhook: invalid timestamp {timestamp!r}"
            raise WebhookError(message)
        skew = abs(self._clock() - int(timestamp))
        if skew > self._tolerance:
            message = "webhook: timestamp is outside the accepted clock skew"
            raise WebhookError(message)

    def _secret_for(self, kid: str) -> str:
        value = kid.strip()
        if self._keys:
            if value == "":
                message = "webhook: missing signature key ID"
                raise WebhookError(message)
            secret = self._keys.get(value)
            if secret is None:
                message = f"webhook: unknown signature key ID {value!r}"
                raise WebhookError(message)
            return secret
        return self._secret


def _sign(
    *,
    secret: str,
    method: str,
    url: str,
    timestamp: str,
    webhook_id: str,
    body: bytes,
) -> bytes:
    parts = urlsplit(url)
    target = parts.path if parts.path else "/"
    if parts.query:
        target = f"{target}?{parts.query}"
    canonical = "\n".join(
        [
            timestamp,
            webhook_id,
            method,
            parts.netloc.lower(),
            target,
            hashlib.sha256(body).hexdigest(),
        ]
    )
    return hmac.new(secret.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).digest()
