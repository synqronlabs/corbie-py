"""Exception hierarchy for the Corbie SDK.

Every error the SDK raises for a runtime or service condition derives from
:class:`CorbieError`. Programmer errors such as invalid constructor arguments
raise :class:`ValueError` or :class:`TypeError` instead, so callers can reserve
``except CorbieError`` for conditions they may need to handle.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from corbie.result import Result

__all__ = [
    "CorbieError",
    "DecodeError",
    "FeedbackError",
    "HTTPError",
    "InvalidSignatureError",
    "MimeError",
    "MimeNestingError",
    "MimePartsError",
    "NotificationError",
    "PayloadTooLargeError",
    "RawEmailError",
    "SMTPCapabilityError",
    "SMTPConnectionError",
    "SMTPError",
    "SMTPProtocolError",
    "SMTPTimeoutError",
    "SMTPTransactionError",
    "SubmissionError",
    "WebhookError",
]

_TRANSIENT_MIN = 400
_TRANSIENT_MAX = 500
_PERMANENT_MIN = 500
_PERMANENT_MAX = 600
_TOO_MANY_REQUESTS = 429
_SERVER_ERROR_MIN = 500
_HTTP_CLIENT_ERROR_MIN = 400
_HTTP_CLIENT_ERROR_MAX = 500


class CorbieError(Exception):
    """Base class for every error raised by the Corbie SDK."""


class SMTPConnectionError(CorbieError):
    """A connection could not be established or was lost.

    The underlying socket or TLS failure is preserved as :attr:`__cause__`.
    """


class SMTPTimeoutError(SMTPConnectionError):
    """An SMTP operation exceeded its deadline."""


class SMTPProtocolError(CorbieError):
    """The server sent a reply the client could not parse."""


class SMTPCapabilityError(CorbieError):
    """The server does not support a feature the message requires."""


class SMTPError(CorbieError):
    """An SMTP reply that rejected a command.

    Inspect :attr:`code` or :attr:`enhanced_code` to make a delivery decision.
    :attr:`message` is the server's human-readable text and is not stable.
    """

    def __init__(self, code: int, message: str, enhanced_code: str = "") -> None:
        """Initialize the error.

        Args:
            code: The three-digit SMTP reply code.
            message: The server's reply text.
            enhanced_code: The RFC 3463 ``X.Y.Z`` enhanced status code, when the
                server supplied one.
        """
        self.code = code
        self.enhanced_code = enhanced_code
        self.message = message
        super().__init__(_format_smtp_error(code, enhanced_code, message))

    @property
    def permanent(self) -> bool:
        """Whether the failure is permanent (5xx); retrying is unlikely to help."""
        return _PERMANENT_MIN <= self.code < _PERMANENT_MAX

    @property
    def transient(self) -> bool:
        """Whether the failure is transient (4xx); the message may be retried."""
        return _TRANSIENT_MIN <= self.code < _TRANSIENT_MAX


def _format_smtp_error(code: int, enhanced_code: str, message: str) -> str:
    if enhanced_code:
        return f"smtp {code} {enhanced_code}: {message}"
    return f"smtp {code}: {message}"


class SMTPTransactionError(CorbieError):
    """Every envelope recipient was rejected.

    The per-recipient detail is available on :attr:`result`.
    """

    def __init__(self, message: str, result: Result) -> None:
        """Initialize the error.

        Args:
            message: A human-readable summary.
            result: The transaction result, including each recipient's outcome.
        """
        self.result = result
        super().__init__(message)


class HTTPError(CorbieError):
    """A refusal from the Corbie HTTPS submission endpoint.

    `code` is the stable machine-readable problem code, such as
    ``not_permitted``, ``rate_limited``, or ``message_too_large``. `detail` is
    the human-readable explanation and is not stable. When the submission
    server made the decision, `smtp` carries its reply and is also available as
    :attr:`__cause__`.

    Attributes:
        status_code: The HTTP response status.
        code: The stable machine-readable problem code.
        detail: The safe human-readable explanation, when provided.
        retry_after: The server-requested delay before retrying, in seconds.
        smtp: The underlying SMTP refusal, when the submission server made the
            decision.
    """

    def __init__(
        self,
        status_code: int,
        code: str = "",
        detail: str = "",
        retry_after: float = 0.0,
        smtp: SMTPError | None = None,
    ) -> None:
        """Initialize the error.

        Args:
            status_code: The HTTP response status.
            code: The stable machine-readable problem code.
            detail: The human-readable explanation, when provided.
            retry_after: The requested retry delay in seconds.
            smtp: The underlying SMTP refusal, when one was returned.
        """
        self.status_code = status_code
        self.code = code
        self.detail = detail
        self.retry_after = retry_after
        self.smtp = smtp
        text = "mail: HTTP submission"
        if status_code != 0:
            text = f"{text} {status_code}"
        if code:
            text = f"{text} {code}"
        if detail:
            text = f"{text}: {detail}"
        elif smtp is not None and smtp.message:
            text = f"{text}: {smtp.message}"
        super().__init__(text)
        if smtp is not None:
            self.__cause__ = smtp

    @property
    def message(self) -> str:
        """The human-readable detail, if any. Alias of :attr:`detail`."""
        return self.detail

    @property
    def retryable(self) -> bool:
        """Whether retrying the same request may succeed later (429 or 5xx)."""
        return self.status_code == _TOO_MANY_REQUESTS or self.status_code >= _SERVER_ERROR_MIN

    @property
    def permanent(self) -> bool:
        """Whether retrying the same request will not succeed.

        When the submission server supplied an SMTP reply, its class decides;
        otherwise a 4xx other than ``429`` is permanent.
        """
        if self.smtp is not None:
            return self.smtp.permanent
        return (
            _HTTP_CLIENT_ERROR_MIN <= self.status_code < _HTTP_CLIENT_ERROR_MAX
            and self.status_code != _TOO_MANY_REQUESTS
        )


# Alias matching the Go SDK's SubmissionError name.
SubmissionError = HTTPError


class WebhookError(CorbieError):
    """Base class for signed request and notification webhook verification failures."""


class InvalidSignatureError(WebhookError):
    """A signed request's or notification delivery's HMAC signature did not match."""


class PayloadTooLargeError(WebhookError):
    """A signed request or notification delivery body exceeded the configured limit.

    An adapter should report this as HTTP ``413``. The limit is configured with
    ``Verifier.max_body_bytes`` and defaults to 1 MiB.
    """


class RawEmailError(CorbieError):
    """A raw message could not be downloaded or failed verification.

    The accepted notification exposes a short-lived URL and token for an MTA
    listener's raw message. A failed request, a size mismatch, or a SHA-256
    mismatch raises this error. The access token is a secret and must not be
    logged.
    """


class FeedbackError(CorbieError):
    """The feedback service returned a non-success response."""

    def __init__(self, status_code: int, message: str = "") -> None:
        """Initialize the error.

        Args:
            status_code: The HTTP response status.
            message: The service's ``error`` field, or the HTTP status text.
        """
        self.status_code = status_code
        self.message = message
        detail = message.strip()
        text = f"feedback: request failed with status {status_code}"
        if detail:
            text = f"{text}: {detail}"
        super().__init__(text)

    @property
    def detail(self) -> str:
        """The service's error detail, if any. Alias of :attr:`message`."""
        return self.message

    @property
    def retryable(self) -> bool:
        """Whether the request may succeed if retried later (429 or 5xx)."""
        return self.status_code == _TOO_MANY_REQUESTS or self.status_code >= _SERVER_ERROR_MIN


class NotificationError(CorbieError):
    """A failure connecting to or consuming the client notification stream.

    The underlying transport or JetStream failure is preserved as
    :attr:`__cause__`. Most connection failures are transient and are retried
    automatically; this error is only raised when an operation cannot continue.
    """


class DecodeError(NotificationError):
    """A notification body that does not match the SDK's payload model.

    This normally means the SDK is older than the server that produced the
    event. The event is terminated rather than redelivered, because redelivery
    can never succeed. When an error handler is configured, it receives the
    error and consumption continues; otherwise consumption stops and this error
    is raised.
    """

    def __init__(self, subject: str, message: str = "") -> None:
        """Initialize the error.

        Args:
            subject: The notification subject the undecodable body was
                published to.
            message: A short description of the decode failure.
        """
        self.subject = subject
        self.message = message
        detail = message.strip()
        text = f"notify: decode {subject!r}"
        if detail:
            text = f"{text}: {detail}"
        super().__init__(text)


class MimeError(CorbieError):
    """A MIME message cannot be parsed within the parser's limits.

    Malformed message content never raises; the parser returns the best
    interpretation it can. Only structurally unbounded input raises, so an
    untrusted message cannot exhaust the stack or memory.
    """


class MimeNestingError(MimeError):
    """MIME nesting exceeded the parser's maximum depth."""


class MimePartsError(MimeError):
    """A message contained more MIME entities than the parser allows."""
