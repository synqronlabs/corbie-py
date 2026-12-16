# Signed endpoint and webhook verification

A listener's routing script can call a tenant endpoint with `corbie.http`, and
a listener webhook subscription POSTs client notification events to an endpoint.
Corbie signs each call with the endpoint's key using HMAC-SHA256 over a
canonical request string and sends the signature in the `X-Corbie-*` headers.

A `corbie.http` body is defined by the script, so verification stops at the
signature: parse the payload your endpoint defines. A notification delivery
carries the event type in `X-Corbie-Event` and the body is the same event JSON a
stream worker receives.

## Verify signed requests

```python
import json

from corbie.webhook import Verifier, WebhookRequest

verifier = Verifier(secret=endpoint_secret)
request = WebhookRequest.create(method, url, headers, body)  # any adapter
verifier.verify(request)

payload = json.loads(request.body)
```

`WebhookRequest.from_wsgi(environ)` and `WebhookRequest.from_asgi(scope, body)`
build the same value from those frameworks. The body must be the exact raw
bytes; a parsed JSON body cannot be verified.

## Verify and decode notification webhook deliveries

A webhook subscription delivery is a `POST` whose body is the notification event
JSON and whose `X-Corbie-Event` header names the event type (`accepted`,
`attempt`, or `fault`). The signature scheme is identical.

```python
from corbie.webhook import Verifier, WebhookRequest

verifier = Verifier(secret=endpoint_secret)
request = WebhookRequest.create(method, url, headers, body)
event = verifier.verify_event(request)

if event.accepted is not None:
    handle_accepted(event.accepted)
elif event.attempt is not None:
    handle_attempt(event.attempt)
elif event.fault is not None:
    handle_fault(event.fault)
```

`X-Corbie-Webhook-ID` identifies the event and is the same on every retry, so
it can be used to drop duplicates. Event types you do not recognize should be
ignored; `decode_event(kind, body)` from `corbie.webhook` or `corbie.notify`
decodes an event directly when you verify the request separately. Return any
`2xx` status to acknowledge a delivery; anything else is retried by Corbie. An
endpoint with a stored credential receives its credential header instead of the
signature and `X-Corbie-*` headers.

## Error handling

Map the exception onto the response status:

| Exception | Status | Meaning |
| --- | --- | --- |
| — | `2xx` | The signature is valid; handle the request. |
| `WebhookError` | `400` | A required header is missing, the timestamp is stale, or the URL is invalid. |
| `InvalidSignatureError` | `401` | The signature does not match. |
| `PayloadTooLargeError` | `413` | The request body is larger than `max_body_bytes`. |
| `DecodeError` | `400` | The signed body is not a valid notification event. |

`InvalidSignatureError` and `PayloadTooLargeError` are subclasses of
`WebhookError`, so branch on the specific class first and use `WebhookError` for
the remaining `400` cases.

## Canonical string

Fields are joined by newlines (`\n`):

```text
{timestamp}
{webhook_id}
{METHOD}
{lowercase host, including port when present}
{escaped path plus raw query, or "/"}
{lowercase hex SHA-256 of the exact raw body}
```

| Header | Meaning |
| --- | --- |
| `X-Corbie-Webhook-ID` | The request ID, a fresh UUID for every call, or the event ID on a notification delivery. |
| `X-Corbie-Timestamp` | Unix signing time, in seconds. |
| `X-Corbie-Signature` | `sha256=<lowercase hex HMAC>`. |
| `X-Corbie-Signature-Kid` | Signing key ID. |
| `X-Corbie-Listener` | The listener whose script made the call or whose event was delivered. |
| `X-Corbie-Revision` | The published script revision that made the call. |
| `X-Corbie-Event` | Notification deliveries only: `accepted`, `attempt`, or `fault`. |

`X-Corbie-Listener`, `X-Corbie-Revision`, and `X-Corbie-Event` identify the
call but are not part of the signed canonical request. Treat them as context,
not as an authorization decision.

The signing secret is used as literal key bytes; do not base64-decode it. It is
shown only once, when the endpoint is created or its secret is rotated. The
timestamp is checked against the current time with a five-minute tolerance by
default.

## Stored credentials

An endpoint configured with a stored credential is called with that credential
header instead of Corbie's signature. Those calls carry no `X-Corbie-*`
headers, so `Verifier` does not apply; authenticate the credential the endpoint
expects instead.

## Options

`Verifier` accepts a `secret`, per-key `keys` for rotation, a `tolerance` in
seconds (`0` disables the timestamp check), `max_body_bytes` (default 1 MiB),
and a `clock` callable used by tests. A verifier is safe for concurrent use
once constructed.
