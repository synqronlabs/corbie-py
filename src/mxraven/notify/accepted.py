"""Decoded accepted-message payload shapes for the notification stream.

An accepted event describes one inbound message after the listener's routing
script resolved: the envelope, the parsed header summary, the routing decision,
and — for an MTA listener — time-limited access to the raw RFC 5322 message.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from mxraven._internal.http import DEFAULT_ASYNC_TRANSPORT, DEFAULT_SYNC_TRANSPORT
from mxraven.errors import RawEmailError
from mxraven.notify.routing import RoutingDecision

if TYPE_CHECKING:
    from mxraven._internal.http import AsyncTransport, SyncTransport

__all__ = [
    "AcceptedMessage",
    "Envelope",
    "HeaderField",
    "MessageSummary",
    "RawEmail",
    "Verdicts",
]

_MAX_RAW_EMAIL_BYTES = 64 << 20
_HTTP_OK = 200
_HTTP_SUCCESS_MAX = 300


@dataclass(frozen=True, slots=True)
class Verdicts:
    """Spam and malware scan results."""

    action: str = ""
    score: float = 0.0
    required_score: float = 0.0
    is_spam: bool = False
    has_malware: bool = False
    malware_names: tuple[str, ...] = ()
    is_skipped: bool = False
    error: str = ""


@dataclass(frozen=True, slots=True)
class Envelope:
    """The SMTP envelope of an accepted message."""

    mail_from: str = ""
    rcpt_to: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class MessageSummary:
    """A summary of the parsed message headers.

    An empty tuple means the corresponding header was absent.
    """

    subject: str = ""
    from_: tuple[str, ...] = ()
    to: tuple[str, ...] = ()
    cc: tuple[str, ...] = ()
    message_id: str = ""
    date: str = ""


@dataclass(frozen=True, slots=True)
class HeaderField:
    """One message header occurrence."""

    name: str
    value: str


@dataclass(frozen=True, slots=True)
class RawEmail:
    """Time-limited access to the raw RFC 822 message.

    Raw-message access is granted to MTA listeners only, so every field is
    empty on a submission listener's accepted event.

    Attributes:
        url: The message download URL, or an empty string without
            raw-message access.
        token_type: The authorization scheme, normally ``Bearer``.
        access_token: The bearer token for the download URL, or an empty
            string without raw-message access. Treat it as a secret and do not
            log it.
        expires_at_utc: The Unix time, in seconds, when the token expires.
        size_bytes: The raw message size in bytes.
        sha256_hex: The lowercase hex SHA-256 of the raw message bytes.
        content_type: The parsed message media type.
    """

    url: str = ""
    token_type: str = ""
    access_token: str = ""
    expires_at_utc: int = 0
    size_bytes: int = 0
    sha256_hex: str = ""
    content_type: str = ""

    def fetch(self, *, timeout: float = 60.0, transport: SyncTransport | None = None) -> bytes:
        """Download and verify the raw message.

        Args:
            timeout: The request timeout in seconds.
            transport: An optional transport to use instead of the default.

        Returns:
            The verified raw message bytes.

        Raises:
            RawEmailError: The URL or token is missing, the response is not
                2xx, the size does not match, or the SHA-256 digest does not
                match.

        Note:
            The raw-email access token is a secret; do not log it.
        """
        chosen = transport or DEFAULT_SYNC_TRANSPORT
        _require_raw_fields(self)
        response = chosen.request(
            "GET",
            self.url.strip(),
            headers={"Authorization": _authorization(self)},
            body=None,
            timeout=timeout,
        )
        return _verify_raw(self, response.status, response.reason, response.body)

    async def fetch_async(
        self, *, timeout: float = 60.0, transport: AsyncTransport | None = None
    ) -> bytes:
        """Asynchronously download and verify the raw message.

        Args:
            timeout: The request timeout in seconds.
            transport: An optional transport to use instead of the default.

        Returns:
            The verified raw message bytes.

        Raises:
            RawEmailError: The URL or token is missing, the response is not
                2xx, the size does not match, or the SHA-256 digest does not
                match.

        Note:
            The raw-email access token is a secret; do not log it.
        """
        chosen = transport or DEFAULT_ASYNC_TRANSPORT
        _require_raw_fields(self)
        response = await chosen.request(
            "GET",
            self.url.strip(),
            headers={"Authorization": _authorization(self)},
            body=None,
            timeout=timeout,
        )
        return _verify_raw(self, response.status, response.reason, response.body)


def _authorization(raw: RawEmail) -> str:
    scheme = raw.token_type.strip() or "Bearer"
    return f"{scheme} {raw.access_token}"


def _require_raw_fields(raw: RawEmail) -> None:
    if not raw.url.strip():
        message = "raw email: URL is empty"
        raise RawEmailError(message)
    if not raw.access_token.strip():
        message = "raw email: access token is empty"
        raise RawEmailError(message)


def _verify_raw(raw: RawEmail, status: int, reason: str, body: bytes) -> bytes:
    if not _HTTP_OK <= status < _HTTP_SUCCESS_MAX:
        message = f"raw email: fetch: unexpected status {status} {reason}".strip()
        raise RawEmailError(message)
    if len(body) > _MAX_RAW_EMAIL_BYTES:
        message = "raw email: exceeds the maximum size"
        raise RawEmailError(message)
    if raw.size_bytes > 0 and len(body) > raw.size_bytes:
        message = f"raw email: exceeds {raw.size_bytes} bytes"
        raise RawEmailError(message)
    if raw.size_bytes > 0 and len(body) != raw.size_bytes:
        message = f"raw email: size = {len(body)} bytes, want {raw.size_bytes}"
        raise RawEmailError(message)
    digest = raw.sha256_hex.strip()
    if digest and hashlib.sha256(body).hexdigest() != digest.lower():
        message = "raw email: SHA-256 mismatch"
        raise RawEmailError(message)
    return body


@dataclass(frozen=True, slots=True)
class AcceptedMessage:
    """A message a listener accepted.

    The event is published after acceptance and after the routing script
    resolved, including when the terminal drops the message: acceptance and
    disposal are separate facts.

    Attributes:
        task_id: The delivery task identifier, stable across retries.
        tenant_id: The owning tenant.
        listener_id: The listener that accepted the message.
        message_ref: The mxRaven message reference. For an outbound listener
            it is the value the submission reply reported as ``message_ref=``,
            so an event can be joined to the send that produced it.
        attempt: The delivery attempt number, starting at 1.
        accepted_at_utc: The Unix time, in seconds, when mxRaven accepted the
            message.
        occurred_at_utc: The Unix time, in seconds, when the event was built.
        routing_decision: What the listener's routing script did for this
            message.
        verdicts: The spam and malware scan results, when scanning ran.
        envelope: The SMTP envelope.
        message: The parsed message header summary.
        headers: Every message header, sorted by name in the producer's order.
        raw_email: Access to the full raw RFC 822 message. The body and
            attachments are not inlined. Check
            :attr:`RawEmail.access_token` before downloading; it is empty on a
            submission listener's event.
    """

    task_id: str = ""
    tenant_id: str = ""
    listener_id: str = ""
    message_ref: str = ""
    attempt: int = 0
    accepted_at_utc: int = 0
    occurred_at_utc: int = 0
    routing_decision: RoutingDecision = field(default_factory=RoutingDecision)
    verdicts: Verdicts | None = None
    envelope: Envelope = field(default_factory=Envelope)
    message: MessageSummary = field(default_factory=MessageSummary)
    headers: tuple[HeaderField, ...] = ()
    raw_email: RawEmail = field(default_factory=RawEmail)
