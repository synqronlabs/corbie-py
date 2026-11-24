"""Asynchronous mxRaven client notification events.

The asyncio counterpart of :mod:`mxraven.notify`, with the same payloads and
error surface. The transport requires the optional ``notify`` extra; install
``mxraven[notify]``.
"""

from __future__ import annotations

from mxraven.aio.notify.client import (
    NotificationClient,
    NotificationDelivery,
    NotificationIterator,
)
from mxraven.errors import DecodeError, NotificationError
from mxraven.notify.accepted import (
    AcceptedMessage,
    Envelope,
    HeaderField,
    MessageSummary,
    RawEmail,
    Verdicts,
)
from mxraven.notify.event import (
    AttemptChannel,
    AttemptEvent,
    FaultEvent,
    NotificationEvent,
    NotificationKind,
    StatusOutcome,
    decode_notification,
)
from mxraven.notify.handler import (
    STOP_CONSUMING,
    NotificationHandler,
    NotificationResult,
    StopConsuming,
)
from mxraven.notify.routing import (
    RoutingDecision,
    RoutingFault,
    RoutingHttpCall,
    RoutingIntent,
    RoutingIntentKind,
    RoutingSkip,
    TerminalAction,
)

__all__ = [
    "STOP_CONSUMING",
    "AcceptedMessage",
    "AttemptChannel",
    "AttemptEvent",
    "DecodeError",
    "Envelope",
    "FaultEvent",
    "HeaderField",
    "MessageSummary",
    "NotificationClient",
    "NotificationDelivery",
    "NotificationError",
    "NotificationEvent",
    "NotificationHandler",
    "NotificationIterator",
    "NotificationKind",
    "NotificationResult",
    "RawEmail",
    "RoutingDecision",
    "RoutingFault",
    "RoutingHttpCall",
    "RoutingIntent",
    "RoutingIntentKind",
    "RoutingSkip",
    "StatusOutcome",
    "StopConsuming",
    "TerminalAction",
    "Verdicts",
    "decode_notification",
]
