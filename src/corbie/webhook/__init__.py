"""Signed endpoint and notification webhook verification for Corbie.

Routing scripts call tenant-registered endpoints with ``corbie.http``, and
listener webhook subscriptions POST client notification events to endpoints.
Corbie signs each call with the endpoint's key using HMAC-SHA256 and the
``X-Corbie-*`` headers. A ``corbie.http`` body is defined by the script, so
verification stops at the signature; a notification delivery carries the event
type in ``X-Corbie-Event`` and the body decodes to a
:class:`corbie.notify.NotificationEvent`.

Example:
    ```python
    import json

    from corbie.webhook import Verifier, WebhookRequest

    verifier = Verifier(secret=endpoint_secret)
    request = WebhookRequest.create(method, url, headers, body)
    verifier.verify(request)
    payload = json.loads(request.body)
    ```

    ```python
    event = verifier.verify_event(request)
    ```

The signing secret is shown only once, when the endpoint is created or its
secret is rotated. It is used as literal key bytes; do not base64-decode it.
Map :class:`WebhookError` onto the response status: ``400`` malformed request,
``401`` bad signature, and ``413`` body too large.

An endpoint configured with a stored credential is called with that credential
header instead of Corbie's signature. Those calls carry no ``X-Corbie-*``
headers, so :class:`Verifier` does not apply; authenticate the credential the
endpoint expects.
"""

from __future__ import annotations

from corbie.errors import InvalidSignatureError, PayloadTooLargeError, WebhookError
from corbie.notify.event import NotificationEvent, decode_event
from corbie.webhook.request import WebhookRequest
from corbie.webhook.verifier import (
    HEADER_EVENT,
    HEADER_LISTENER,
    HEADER_REVISION,
    HEADER_SIGNATURE,
    HEADER_SIGNATURE_KID,
    HEADER_TIMESTAMP,
    HEADER_WEBHOOK_ID,
    Verifier,
)

__all__ = [
    "HEADER_EVENT",
    "HEADER_LISTENER",
    "HEADER_REVISION",
    "HEADER_SIGNATURE",
    "HEADER_SIGNATURE_KID",
    "HEADER_TIMESTAMP",
    "HEADER_WEBHOOK_ID",
    "InvalidSignatureError",
    "NotificationEvent",
    "PayloadTooLargeError",
    "Verifier",
    "WebhookError",
    "WebhookRequest",
    "decode_event",
]
