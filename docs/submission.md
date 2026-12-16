# SMTP and HTTPS submission

The root `corbie` package submits mail to the Corbie submission service. Over
SMTP it connects to port 587 and the service requires STARTTLS and SMTP AUTH.
Environments that can make HTTP requests but cannot speak SMTP can submit over
HTTPS to `POST /v1/messages` instead.

## Composing messages

`Message` is a mutable, chainable builder. A message may be sent more than once.

```python
from corbie import Message

message = (
    Message()
    .from_("Acme <noreply@acme.example>")
    .reply_to("support@acme.example")
    .to("customer@example.com")
    .cc("accounting@acme.example")
    .bcc("audit@acme.example")
    .subject("Invoice 1842")
    .header("X-Campaign", "september")
    .text("Your invoice is attached.")
    .html("<p>Your invoice is attached.</p>")
    .attach_file("invoice.pdf", pdf_bytes)
)
```

- Setting both `text` and `html` produces a `multipart/alternative` body.
- `attach_file` adds a file with an `application/octet-stream` content type; use
  `attach` to set a content type, or `attach_inline` for `cid:` references.
- `bcc` adds envelope recipients without a visible `Bcc` header.
- `null_sender` uses a null reverse-path for bounce and auto-generated mail
  while keeping the `From` header.
- Bodies whose lines would exceed the RFC 5322 limit of 998 octets are encoded
  as `quoted-printable` automatically; otherwise ASCII bodies use `7bit` and
  non-ASCII bodies use `8bit`.

## SMTP submission

```python
import os

from corbie import Client

with Client(
    host="smtp.corbie.mx",
    username=os.environ["CORBIE_KEY_PREFIX"],
    secret=os.environ["CORBIE_SECRET"],
) as client:
    result = client.send(message)
```

The `MAIL FROM` address and the visible `From` header must use a verified,
sending-enabled domain granted to the submission listener.

### Requiring TLS and bounding delivery time

`Message.require_tls` requests that every hop delivering the message use TLS
([RFC 8689](https://www.rfc-editor.org/rfc/rfc8689)). The SMTP session must
already be encrypted and the service must advertise `REQUIRETLS`, otherwise
`send` raises `SMTPError`.

`Message.deliver_by` asks the service to deliver within a bounded window
([RFC 2852](https://www.rfc-editor.org/rfc/rfc2852)). `DeliveryByMode.RETURN`
asks for the message to be returned when the deadline passes;
`DeliveryByMode.NOTIFY` asks for a delayed notification instead. The service
must advertise `DELIVERBY`, otherwise `send` raises `SMTPCapabilityError`.

```python
from corbie import DeliveryBy, DeliveryByMode

message = (
    Message()
    .from_("noreply@acme.example")
    .to("customer@example.com")
    .require_tls()
    .deliver_by(DeliveryBy(600, DeliveryByMode.RETURN))
    .text("Time-sensitive notice.")
)
```

Both options are also available on `Envelope` for `send_raw`. HTTPS submission
does not support `DELIVERBY` or `REQUIRETLS`, and rejects them with `ValueError`.

### Sending raw messages over SMTP

Use `send_raw` to stream an already serialized RFC 5322 message with an explicit
envelope. The message is not parsed, so the caller is responsible for RFC 5322
correctness.

```python
from corbie import Envelope

client.send_raw(
    Envelope(sender="bounce@acme.example", recipients=("customer@example.com",)),
    raw_message_bytes,
)
```

## HTTPS submission

For environments that cannot speak SMTP, submit the same message over HTTPS.
Pass `base_url` to `Client` (or construct `HTTPClient`) to select the HTTPS
transport; `corbie.aio.Client` and `corbie.aio.HTTPClient` are the asyncio
counterparts.

```python
import os

from corbie import Client

with Client(
    base_url="https://smtp.corbie.mx",
    username=os.environ["CORBIE_KEY_PREFIX"],
    secret=os.environ["CORBIE_SECRET"],
) as client:
    result = client.send(message)
```

The client posts the whole RFC 5322 message to `/v1/messages` with
`Content-Type: message/rfc822` and the same listener credential as HTTP Basic
auth. The envelope is sent in the query string: `from` (empty for a null sender)
and one `to` parameter per envelope recipient. A `202` response means Corbie
durably queued the message and returns a `Result` whose `message_ref` is the
Corbie message reference, `code` is `202`, and `recipients` is empty because
HTTPS submission does not report per-recipient detail.

HTTPS submission supports `send` and `send_raw`; on the HTTPS transport an
iterable of chunks is collected before upload. It supports a subset of SMTP:
`DELIVERBY` and `REQUIRETLS` are rejected, and binary attachments must be
encoded (for example base64) as in any RFC 5322 message. The request timeout
defaults to 11 minutes and can be changed with the `timeout` constructor option.
The same 25 MiB message size, 100 recipient, and ten-minute upload limits apply
as on SMTP.

Retrying is not automatic. A refusal raises `HTTPError` with `status_code`, the
stable problem `code`, `detail`, `retry_after` in seconds, and `smtp` carrying
the server's SMTP reply when the mail server made the decision. `retryable` is
true for `429` and `5xx`; `permanent` follows the SMTP reply when present and is
otherwise true for `4xx` except `429`. Retry a `429` or `503` with the same
request and a stable `Message-ID`; a permanent refusal queued nothing.

```python
from corbie import HTTPError

try:
    result = client.send(message)
except HTTPError as error:
    if error.permanent:
        ...  # Fix the request, sender identity, or message format.
    elif error.retryable:
        ...  # Retry later with the same Message-ID, honoring error.retry_after.
```

## Results

`send` returns a `Result` with the Corbie `message_ref`, the final SMTP reply or
HTTPS status, and per-recipient acceptance when SMTP returns it.

## Connection pooling

An SMTP `Client` keeps a bounded pool of authenticated connections and is safe
for concurrent use. Always call `close` or use the client as a context manager;
`close` is idempotent. The HTTPS transport holds no persistent resources, so
`close` is a no-op for it.
