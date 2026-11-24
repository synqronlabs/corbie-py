# Signed endpoint requests

A listener's routing script can call a tenant endpoint with `mx.http`. mxRaven
signs each call with the endpoint's key using HMAC-SHA256 over a canonical
request string and sends the signature in the `X-MxRaven-*` headers.

The signature scheme is the one mxRaven used for webhook deliveries, so the
module is still `mxraven.webhook`. The script decides the request body, so
verification stops at the signature: parse the payload your endpoint defines.

## Verify

```python
import json

from mxraven.webhook import Verifier, WebhookRequest

verifier = Verifier(secret=endpoint_secret)
request = WebhookRequest.create(method, url, headers, body)  # any adapter
verifier.verify(request)

payload = json.loads(request.body)
```

`WebhookRequest.from_wsgi(environ)` and `WebhookRequest.from_asgi(scope, body)`
build the same value from those frameworks. The body must be the exact raw
bytes; a parsed JSON body cannot be verified.

## Error handling

Map the exception onto the response status:

| Exception | Status | Meaning |
| --- | --- | --- |
| — | `2xx` | The signature is valid; handle the request. |
| `WebhookError` | `400` | A required header is missing, the timestamp is stale, or the URL is invalid. |
| `InvalidSignatureError` | `401` | The signature does not match. |
| `PayloadTooLargeError` | `413` | The request body is larger than `max_body_bytes`. |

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
| `X-MxRaven-Webhook-ID` | The request ID, a fresh UUID for every call. |
| `X-MxRaven-Timestamp` | Unix signing time, in seconds. |
| `X-MxRaven-Signature` | `sha256=<lowercase hex HMAC>`. |
| `X-MxRaven-Signature-Kid` | Signing key ID. |
| `X-MxRaven-Listener` | The listener whose routing script made the call. |
| `X-MxRaven-Revision` | The published script revision that made the call. |

`X-MxRaven-Listener` and `X-MxRaven-Revision` identify the call but are not
part of the signed canonical request. Treat them as context, not as an
authorization decision.

The signing secret is used as literal key bytes; do not base64-decode it. It is
shown only once, when the endpoint is created or its secret is rotated. The
timestamp is checked against the current time with a five-minute tolerance by
default.

## Stored credentials

An endpoint configured with a stored credential is called with that credential
header instead of mxRaven's signature. Those calls carry no `X-MxRaven-*`
headers, so `Verifier` does not apply; authenticate the credential the endpoint
expects instead.

## Options

`Verifier` accepts a `secret`, per-key `keys` for rotation, a `tolerance` in
seconds (`0` disables the timestamp check), `max_body_bytes` (default 1 MiB),
and a `clock` callable used by tests. A verifier is safe for concurrent use
once constructed.
