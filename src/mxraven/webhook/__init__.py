"""Signed endpoint request verification for routing-script ``mx.http`` calls.

Routing scripts call tenant-registered endpoints, and mxRaven signs each call
with the endpoint's key. The signature scheme is the one mxRaven used for
webhook deliveries, so this entry point remains published as
:mod:`mxraven.webhook`.

The script decides the request body, so verification stops at the signature:
parse the body your endpoint defines.

Example:
    ```python
    import json

    from mxraven.webhook import Verifier, WebhookRequest

    verifier = Verifier(secret=endpoint_secret)
    request = WebhookRequest.create(method, url, headers, body)
    verifier.verify(request)
    payload = json.loads(request.body)
    ```

The signing secret is shown only once, when the endpoint is created or its
secret is rotated. It is used as literal key bytes; do not base64-decode it.
Map :class:`WebhookError` onto the response status: ``400`` malformed request,
``401`` bad signature, and ``413`` body too large.

An endpoint configured with a stored credential is called with that credential
header instead of mxRaven's signature. Those calls carry no ``X-MxRaven-*``
headers, so :class:`Verifier` does not apply; authenticate the credential the
endpoint expects.
"""

from __future__ import annotations

from mxraven.errors import InvalidSignatureError, PayloadTooLargeError, WebhookError
from mxraven.webhook.request import WebhookRequest
from mxraven.webhook.verifier import (
    HEADER_LISTENER,
    HEADER_REVISION,
    HEADER_SIGNATURE,
    HEADER_SIGNATURE_KID,
    HEADER_TIMESTAMP,
    HEADER_WEBHOOK_ID,
    Verifier,
)

__all__ = [
    "HEADER_LISTENER",
    "HEADER_REVISION",
    "HEADER_SIGNATURE",
    "HEADER_SIGNATURE_KID",
    "HEADER_TIMESTAMP",
    "HEADER_WEBHOOK_ID",
    "InvalidSignatureError",
    "PayloadTooLargeError",
    "Verifier",
    "WebhookError",
    "WebhookRequest",
]
