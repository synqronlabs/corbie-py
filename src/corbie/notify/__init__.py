"""Corbie client notification events.

The notification stream is Corbie's pull channel for mail events. It consumes
the durable events a listener publishes over NATS JetStream, using the same
credential as submission. The transport requires the optional ``notify``
extra; install ``corbie[notify]``. The same events can be delivered over signed
HTTP webhooks by creating a listener webhook subscription and verifying the
delivery with :mod:`corbie.webhook`.

An accepted event carries the parsed message, the SMTP envelope, the
routing-script decision, and — for an MTA listener — raw-message access that
:class:`RawEmail` downloads. An attempt event describes one egress side effect
a routing script triggered. A fault event reports a sampled MTA routing-script
fault that deferred the transaction, so the fault arrives here instead of on an
accepted event.

Example:
    ```python
    from corbie.notify import NotificationClient

    with NotificationClient.connect(
        url="wss://nats.corbie.sh",
        username="crb_tx_ab12cd34ef56",
        secret=api_key_secret,
        listener=listener_id,
    ) as client:
        for delivery in client.events():
            event = delivery.event
            if event.accepted is not None:
                handle(event.accepted)
            elif event.fault is not None:
                handle_fault(event.fault)
            delivery.ack()
            break
    ```
"""

from __future__ import annotations

from corbie.errors import DecodeError, NotificationError
from corbie.notify.accepted import (
    AcceptedMessage,
    Envelope,
    HeaderField,
    MessageSummary,
    RawEmail,
    Verdicts,
)
from corbie.notify.client import (
    NotificationClient,
    NotificationDelivery,
    NotificationIterator,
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
