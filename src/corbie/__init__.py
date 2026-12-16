"""The official Python SDK for the Corbie mail runtime.

The root package exposes SMTP and HTTPS submission. Signed endpoint and
notification webhook verification, notification consumption, inbound MIME
parsing, and feedback live in :mod:`corbie.webhook`, :mod:`corbie.notify`,
:mod:`corbie.mime`, and :mod:`corbie.feedback`.

Control-plane administration (tenants, domains, suppressions, analytics) is out
of scope and is served by the separate Corbie control-plane SDK.
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

from corbie.client import DEFAULT_ADDRESS_PORT, Client, HTTPClient
from corbie.errors import (
    CorbieError,
    DecodeError,
    FeedbackError,
    HTTPError,
    InvalidSignatureError,
    MimeError,
    MimeNestingError,
    MimePartsError,
    NotificationError,
    PayloadTooLargeError,
    RawEmailError,
    SMTPCapabilityError,
    SMTPConnectionError,
    SMTPError,
    SMTPProtocolError,
    SMTPTimeoutError,
    SMTPTransactionError,
    SubmissionError,
    WebhookError,
)
from corbie.message import (
    Attachment,
    DeliveryBy,
    DeliveryByMode,
    Envelope,
    Header,
    Message,
)
from corbie.result import RecipientResult, Result

__all__ = [
    "DEFAULT_ADDRESS_PORT",
    "Attachment",
    "Client",
    "CorbieError",
    "DecodeError",
    "DeliveryBy",
    "DeliveryByMode",
    "Envelope",
    "FeedbackError",
    "HTTPClient",
    "HTTPError",
    "Header",
    "InvalidSignatureError",
    "Message",
    "MimeError",
    "MimeNestingError",
    "MimePartsError",
    "NotificationError",
    "PayloadTooLargeError",
    "RawEmailError",
    "RecipientResult",
    "Result",
    "SMTPCapabilityError",
    "SMTPConnectionError",
    "SMTPError",
    "SMTPProtocolError",
    "SMTPTimeoutError",
    "SMTPTransactionError",
    "SubmissionError",
    "WebhookError",
    "__version__",
]

try:
    __version__ = version("corbie")
except PackageNotFoundError:  # pragma: no cover - source tree without metadata
    __version__ = "0.0.0"
