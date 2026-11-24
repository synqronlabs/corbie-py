"""mxRaven client notification events.

The notification stream is mxRaven's only push channel for mail events. It
consumes the durable events a listener publishes over NATS JetStream, using the
same API key as SMTP submission. The transport requires the optional ``notify``
extra; install ``mxraven[notify]``.

An accepted event carries the parsed message, the SMTP envelope, the
routing-script decision, and — for an MTA listener — raw-message access that
:class:`RawEmail` downloads. An attempt event describes one egress side effect
a routing script triggered. A fault event reports a sampled MTA routing-script
fault that deferred the transaction, so the fault arrives here instead of on an
accepted event.

Example:
    ```python
    from mxraven.notify import NotificationClient

    with NotificationClient.connect(
        url="wss://nats.mxraven.com",
        username="mxr_tx_ab12cd34ef56",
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

from mxraven.errors import DecodeError, NotificationError
from mxraven.notify.accepted import (
    AcceptedMessage,
    Envelope,
    HeaderField,
    MessageSummary,
    RawEmail,
    Verdicts,
)
from mxraven.notify.client import (
    NotificationClient,
    NotificationDelivery,
    NotificationIterator,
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
