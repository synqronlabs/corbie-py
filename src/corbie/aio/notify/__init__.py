"""Asynchronous Corbie client notification events.

The asyncio counterpart of :mod:`corbie.notify`, with the same payloads and
error surface. The transport requires the optional ``notify`` extra; install
``corbie[notify]``.
"""

from __future__ import annotations

from corbie.aio.notify.client import (
    NotificationClient,
    NotificationDelivery,
    NotificationIterator,
)
from corbie.errors import DecodeError, NotificationError
from corbie.notify.accepted import (
    AcceptedMessage,
    Envelope,
    HeaderField,
    MessageSummary,
    RawEmail,
    Verdicts,
)
from corbie.notify.event import (
    AttemptChannel,
    AttemptEvent,
    FaultEvent,
    NotificationEvent,
    NotificationKind,
    StatusOutcome,
    decode_event,
    decode_notification,
)
from corbie.notify.handler import (
    STOP_CONSUMING,
    NotificationHandler,
    NotificationResult,
    StopConsuming,
)
from corbie.notify.routing import (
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
    "decode_event",
    "decode_notification",
]
