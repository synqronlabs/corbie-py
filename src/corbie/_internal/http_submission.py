"""Internal helpers for HTTPS submission to ``POST /v1/messages``.

The HTTPS endpoint is the compatibility path for clients that cannot speak
SMTP. It accepts the same raw RFC 5322 message and listener credential as SMTP
submission and answers ``202 Accepted`` with the message reference.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from corbie._internal.address import mailbox_to_string, parse_address
from corbie.errors import CorbieError, HTTPError, SMTPError
from corbie.result import Result

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from corbie._internal.http import AsyncTransport, HttpResponse, SyncTransport
    from corbie.message import BuiltMessage, DeliveryBy, Envelope

__all__ = [
    "DEFAULT_HTTP_SUBMISSION_TIMEOUT",
    "HTTP_SUBMISSION_PATH",
    "MAX_HTTP_RESPONSE_BODY",
    "AsyncHttpSubmission",
    "SyncHttpSubmission",
    "resolve_http_endpoint",
    "validate_http_credentials",
    "validate_http_timeout",
]

HTTP_SUBMISSION_PATH = "/v1/messages"
DEFAULT_HTTP_SUBMISSION_TIMEOUT = 11 * 60.0
MAX_HTTP_RESPONSE_BODY = 1 << 20
_HTTP_ACCEPTED = 202


@dataclass(frozen=True, slots=True)
class _PreparedRequest:
    url: str
    headers: dict[str, str]
    body: bytes
    timeout: float


class SyncHttpSubmission:
    """Submits raw or composed messages over HTTPS with a synchronous transport."""

    __slots__ = ("_endpoint", "_secret", "_timeout", "_transport", "_username")

    def __init__(
        self,
        *,
        endpoint: str,
        username: str,
        secret: str,
        timeout: float,
        transport: SyncTransport,
    ) -> None:
        """Initialize the HTTPS submitter."""
        self._endpoint = endpoint
        self._username = username
        self._secret = secret
        self._timeout = timeout
        self._transport = transport

    def send_message(self, built: BuiltMessage) -> Result:
        """Submit a serialized message."""
        sender, recipients = _built_envelope(built)
        return self._submit(sender, recipients, built.data)

    def send_raw(self, envelope: Envelope, body: bytes) -> Result:
        """Submit a raw message with an explicit envelope."""
        sender, recipients = _raw_envelope(envelope)
        return self._submit(sender, recipients, body)

    def _submit(self, sender: str, recipients: Sequence[str], body: bytes) -> Result:
        request = _prepare_request(
            endpoint=self._endpoint,
            username=self._username,
            secret=self._secret,
            sender=sender,
            recipients=recipients,
            body=body,
            timeout=self._timeout,
        )
        try:
            response = self._transport.request(
                "POST",
                request.url,
                headers=request.headers,
                body=request.body,
                timeout=request.timeout,
            )
        except Exception as error:
            message = "mail: submit over HTTPS"
            raise CorbieError(message) from error
        return parse_http_response(response)


class AsyncHttpSubmission:
    """Submits raw or composed messages over HTTPS with an asynchronous transport."""

    __slots__ = ("_endpoint", "_secret", "_timeout", "_transport", "_username")

    def __init__(
        self,
        *,
        endpoint: str,
        username: str,
        secret: str,
        timeout: float,
        transport: AsyncTransport,
    ) -> None:
        """Initialize the HTTPS submitter."""
        self._endpoint = endpoint
        self._username = username
        self._secret = secret
        self._timeout = timeout
        self._transport = transport

    async def send_message(self, built: BuiltMessage) -> Result:
        """Submit a serialized message."""
        sender, recipients = _built_envelope(built)
        return await self._submit(sender, recipients, built.data)

    async def send_raw(self, envelope: Envelope, body: bytes) -> Result:
        """Submit a raw message with an explicit envelope."""
        sender, recipients = _raw_envelope(envelope)
        return await self._submit(sender, recipients, body)

    async def _submit(self, sender: str, recipients: Sequence[str], body: bytes) -> Result:
        request = _prepare_request(
            endpoint=self._endpoint,
            username=self._username,
            secret=self._secret,
            sender=sender,
            recipients=recipients,
            body=body,
            timeout=self._timeout,
        )
        try:
            response = await self._transport.request(
                "POST",
                request.url,
                headers=request.headers,
                body=request.body,
                timeout=request.timeout,
            )
        except Exception as error:
            message = "mail: submit over HTTPS"
            raise CorbieError(message) from error
        return parse_http_response(response)


def resolve_http_endpoint(base_url: str) -> str:
    """Resolve a submission base URL to the ``/v1/messages`` endpoint.

    Raises:
        ValueError: The URL is empty, is not HTTP(S), or has no host.
    """
    value = base_url.strip()
    if not value:
        message = "mail: HTTP submission base URL is required"
        raise ValueError(message)
    parts = urlsplit(value)
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        message = f"mail: HTTP submission base URL must use http or https, got {parts.scheme!r}"
        raise ValueError(message)
    if not parts.netloc or parts.hostname is None:
        message = "mail: HTTP submission base URL must include a host"
        raise ValueError(message)
    if any(char.isspace() for char in parts.netloc):
        message = "mail: HTTP submission base URL host must not contain whitespace"
        raise ValueError(message)
    try:
        _ = parts.port
    except ValueError as error:
        message = "mail: invalid HTTP submission port"
        raise ValueError(message) from error
    path = parts.path.rstrip("/")
    if not path.endswith(HTTP_SUBMISSION_PATH):
        path += HTTP_SUBMISSION_PATH
    if not path.startswith("/"):
        path = f"/{path}"
    return urlunsplit((scheme, parts.netloc, path, parts.query, ""))


def validate_http_credentials(username: str, secret: str) -> None:
    """Validate the submission credential."""
    if not username.strip():
        message = "mail: username must not be empty"
        raise ValueError(message)
    if secret == "":
        message = "mail: secret must not be empty"
        raise ValueError(message)


def validate_http_timeout(timeout: float) -> None:
    """Validate the HTTP request timeout."""
    if timeout <= 0:
        message = "mail: timeout must be positive"
        raise ValueError(message)


def parse_http_response(response: HttpResponse, *, now: datetime | None = None) -> Result:
    """Map an HTTPS submission response to a result or a typed refusal.

    Raises:
        HTTPError: The endpoint refused the message.
        CorbieError: The response was malformed or oversized.
    """
    if len(response.body) > MAX_HTTP_RESPONSE_BODY:
        message = f"mail: HTTP submission response exceeds {MAX_HTTP_RESPONSE_BODY} bytes"
        raise CorbieError(message)
    if response.status == _HTTP_ACCEPTED:
        message_ref = _decode_accepted(response.body)
        status_message = f"{response.status} {response.reason.strip()}".strip()
        return Result(message_ref=message_ref, code=response.status, message=status_message)

    error = _http_error_from_response(response, now)
    if error.smtp is not None:
        raise error from error.smtp
    raise error


def _decode_accepted(body: bytes) -> str:
    if not body.strip():
        return ""
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        message = "mail: decode HTTP submission response"
        raise CorbieError(message) from error
    if payload is None:
        return ""
    if not isinstance(payload, dict):
        message = "mail: decode HTTP submission response"
        raise CorbieError(message)
    value = payload.get("message_ref", "")
    if value is None:
        return ""
    if not isinstance(value, str):
        message = "mail: decode HTTP submission response"
        raise CorbieError(message)
    return value


def _http_error_from_response(response: HttpResponse, now: datetime | None) -> HTTPError:
    code = ""
    detail = ""
    error_field = ""
    smtp: SMTPError | None = None
    if response.body:
        try:
            payload = json.loads(response.body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            payload = None
        if isinstance(payload, dict):
            code = _string_field(payload.get("code")).strip()
            detail = _string_field(payload.get("detail")).strip()
            error_field = _string_field(payload.get("error")).strip()
            raw_smtp = payload.get("smtp")
            if isinstance(raw_smtp, dict):
                raw_code = raw_smtp.get("code")
                smtp_code = (
                    raw_code if isinstance(raw_code, int) and not isinstance(raw_code, bool) else 0
                )
                smtp = SMTPError(
                    smtp_code,
                    _string_field(raw_smtp.get("message")),
                    _string_field(raw_smtp.get("enhanced_code")),
                )
    status_line = f"{response.status} {response.reason.strip()}".strip()
    if not detail:
        detail = error_field
    if not detail and smtp is None:
        detail = status_line
    return HTTPError(
        status_code=response.status,
        code=code,
        detail=detail,
        retry_after=_parse_retry_after(_header_value(response.headers, "retry-after"), now),
        smtp=smtp,
    )


def _string_field(value: object) -> str:
    return value if isinstance(value, str) else ""


def _header_value(headers: Mapping[str, str], name: str) -> str:
    wanted = name.lower()
    for key, value in headers.items():
        if key.lower() == wanted:
            return str(value)
    return ""


def _parse_retry_after(value: str, now: datetime | None) -> float:
    text = value.strip()
    if not text:
        return 0.0
    try:
        seconds = int(text)
    except ValueError:
        pass
    else:
        return float(seconds) if seconds > 0 else 0.0
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        return 0.0
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    current = now if now is not None else datetime.now(UTC)
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    delay = when.timestamp() - current.timestamp()
    return delay if delay > 0 else 0.0


def _prepare_request(
    *,
    endpoint: str,
    username: str,
    secret: str,
    sender: str,
    recipients: Sequence[str],
    body: bytes,
    timeout: float,
) -> _PreparedRequest:
    target = _target_with_envelope(endpoint, sender, recipients)
    credentials = base64.b64encode(f"{username}:{secret}".encode()).decode("ascii")
    headers = {
        "Content-Type": "message/rfc822",
        "Accept": "application/json",
        "Authorization": f"Basic {credentials}",
    }
    return _PreparedRequest(url=target, headers=headers, body=body, timeout=timeout)


def _target_with_envelope(endpoint: str, sender: str, recipients: Sequence[str]) -> str:
    parts = urlsplit(endpoint)
    params = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key != "from"
    ]
    params.append(("from", sender))
    params.extend(("to", recipient) for recipient in recipients)
    params.sort(key=lambda item: item[0])
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params), ""))


def _built_envelope(built: BuiltMessage) -> tuple[str, tuple[str, ...]]:
    _reject_extensions(require_tls=built.require_tls, delivery_by=built.delivery_by)
    sender = mailbox_to_string(parse_address(built.sender)) if built.sender.strip() else ""
    recipients = tuple(mailbox_to_string(parse_address(item)) for item in built.recipients)
    if not recipients:
        message = "mail: envelope requires at least one recipient"
        raise ValueError(message)
    return sender, recipients


def _raw_envelope(envelope: Envelope) -> tuple[str, tuple[str, ...]]:
    _reject_extensions(require_tls=envelope.require_tls, delivery_by=envelope.delivery_by)
    sender = mailbox_to_string(parse_address(envelope.sender)) if envelope.sender.strip() else ""
    recipients = tuple(mailbox_to_string(parse_address(item)) for item in envelope.recipients)
    if not recipients:
        message = "mail: envelope requires at least one recipient"
        raise ValueError(message)
    return sender, recipients


def _reject_extensions(*, require_tls: bool, delivery_by: DeliveryBy | None) -> None:
    if require_tls or delivery_by is not None:
        message = "mail: HTTP submission does not support DELIVERBY or REQUIRETLS"
        raise ValueError(message)
