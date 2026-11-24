# MIME parsing

An accepted notification describes inbound mail as JSON, but an MTA listener's
event also carries the full message as raw RFC 5322 bytes behind its
`raw_email` reference. `mxraven.mime` turns those bytes into headers, addresses,
bodies, and decoded attachments. It uses only the standard library.

## Parse bytes you already hold

```python
from mxraven.mime import parse_email

email = parse_email(raw_bytes)
print(email.subject, len(email.attachments))
for attachment in email.attachments:
    print(attachment.filename, attachment.content_type, len(attachment.content))
```

## Fetch and parse in one step

```python
from mxraven.mime import fetch_and_parse_raw_email
from mxraven.notify import NotificationKind

event = delivery.event
if event.kind is NotificationKind.ACCEPTED and event.accepted is not None:
    raw = event.accepted.raw_email
    if raw.access_token:
        email = fetch_and_parse_raw_email(raw)
        print(email.subject, email.text)
```

Raw-message access is granted to MTA listeners only. On a submission listener's
event every `raw_email` field is empty and there is nothing to download.

The download verifies the declared size and SHA-256 digest and sends the
short-lived bearer token in the `Authorization` header. Do not log that token.

The asyncio counterpart lives in `mxraven.aio.mime`:

```python
from mxraven.aio.mime import fetch_and_parse_raw_email

email = await fetch_and_parse_raw_email(event.accepted.raw_email)
```

## Parsed message

`ParsedEmail` carries:

| Field | Meaning |
| --- | --- |
| `headers` | Every header field, in order, with continuation lines unfolded. Values are not decoded. |
| `subject` | The decoded `Subject`. |
| `from_`, `to`, `cc`, `bcc`, `reply_to` | Parsed mailboxes with decoded display names. |
| `message_id` | The `Message-ID` without angle brackets. |
| `date` | The parsed `Date`, when present and parseable. |
| `text`, `html` | The first decoded `text/plain` and `text/html` bodies. |
| `attachments` | Every non-body part with decoded content, filename, content type, and `Content-ID`. |

`ParsedAttachment.inline` is true when a part is marked `inline` or carries a
`Content-ID`, which is how an inline image referenced by `cid:` from an HTML
body is identified.

## Parser behavior

The parser is defensive: malformed messages yield the best available
interpretation instead of an error. It understands `multipart/mixed`,
`multipart/alternative`, and `multipart/related`, decodes `base64` and
`quoted-printable` transfer encodings, decodes RFC 2047 encoded words, and
reassembles RFC 2231 parameters. Declared charsets are decoded; unknown charsets
fall back to UTF-8 and then Windows-1252. `message/rfc822` parts are surfaced as
attachments rather than parsed recursively.

Only structurally unbounded input is rejected, so an untrusted message cannot
exhaust the stack or memory:

| Error | Meaning |
| --- | --- |
| `MimeNestingError` | MIME nesting exceeds 20 levels. |
| `MimePartsError` | More than 2000 MIME entities. |

A failed raw-message download raises `RawEmailError`; a size or SHA-256 mismatch
raises the same error.
