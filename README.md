# Corbie Python SDK

[![PYPI](https://img.shields.io/pypi/v/corbie?label=PYPI&color=007ec6&style=for-the-badge)](https://pypi.org/project/corbie/)
[![CI](https://img.shields.io/github/actions/workflow/status/synqronlabs/corbie-py/ci.yml?branch=main&label=CI&style=for-the-badge)](https://github.com/synqronlabs/corbie-py/actions/workflows/ci.yml)
[![DOCS](https://img.shields.io/badge/DOCS-API%20REFERENCE-007ec6?style=for-the-badge)](https://synqronlabs.github.io/corbie-py/)
[![LICENSE](https://img.shields.io/badge/LICENSE-APACHE%202.0-007ec6?style=for-the-badge)](./LICENSE)
[![PYTHON](https://img.shields.io/badge/PYTHON-3.11%2B-fe7d37?style=for-the-badge)](https://www.python.org)

A Python SDK for the Corbie **mail-facing** runtime surfaces:

- **SMTP and HTTPS submission** — the root package (`corbie`) and asyncio
  counterpart (`corbie.aio`).
- **Signed endpoint and notification webhook verification** — `corbie.webhook`.
- **Inbound MIME parsing** — `corbie.mime` and `corbie.aio.mime`.
- **Recipient feedback and RFC 8058 one-click unsubscribe** — `corbie.feedback`.
- **Client notification events over NATS JetStream** — `corbie.notify` and
  `corbie.aio.notify`, including routing-script decisions and sampled MTA fault
  events.

It is the Python counterpart of the Go SDK at
[`github.com/synqronlabs/corbie-go/v2/mail`](https://pkg.go.dev/github.com/synqronlabs/corbie-go/v2/mail)
and the TypeScript SDK, and exposes the same capabilities behind an idiomatic
Python API.

> **Status:** stable. The public API follows Semantic Versioning; breaking
> changes require a new major release.

Control-plane administration — tenants, domains, suppression lists,
deliverability reporting, mail analytics — is **out of scope**. It lives in the
separate control-plane SDK.

## Requirements

Python 3.11 or later. The SDK has **zero runtime dependencies**; it uses only
the standard library. Client notifications are the one exception and need the
optional `notify` extra.

## Install

```sh
uv add corbie
# or
pip install corbie
```

For client notifications, install the extra:

```sh
uv add "corbie[notify]"
# or
pip install "corbie[notify]"
```

## Quick start

```python
import os

from corbie import Client, Message

client = Client(
    host="smtp.corbie.mx",
    username="crb_tx_ab12cd34ef56",
    secret=os.environ["CORBIE_SECRET"],
)

try:
    result = client.send(
        Message()
        .from_("Acme <noreply@acme.example>")
        .to("customer@example.com")
        .subject("Your receipt")
        .text("Thanks for your order.")
        .html("<p>Thanks for your order.</p>")
    )
    print("accepted as", result.message_ref)
finally:
    client.close()
```

The submission service requires STARTTLS and SMTP AUTH, so both are always
used. The SDK does not read environment variables itself. Load secrets from a
secret manager in production.

### Sending raw messages

Use `send_raw` to stream an already serialized RFC 5322 message with an explicit
envelope. The caller is responsible for RFC 5322 correctness.

```python
from corbie import Envelope

client.send_raw(
    Envelope(sender="bounce@acme.example", recipients=("customer@example.com",)),
    raw_message_bytes,
)
```

### Submitting over HTTPS

For environments that can make HTTP requests but cannot speak SMTP, pass
`base_url` to `Client` (or use `HTTPClient`, including in `corbie.aio`) to post
the message to `POST /v1/messages`. The request uses HTTP Basic auth with the
same listener credential and puts the envelope in the query string. A `202`
response returns the same `Result` with `message_ref` set and no per-recipient
detail.

```python
with Client(
    base_url="https://smtp.corbie.mx",
    username="crb_tx_ab12cd34ef56",
    secret=os.environ["CORBIE_SECRET"],
) as client:
    result = client.send(message)
```

HTTPS submission supports composed and raw messages but rejects the SMTP-only
`DELIVERBY` and `REQUIRETLS` extensions. Refusals raise `HTTPError` with
`status_code`, `code`, `detail`, `retry_after`, and the underlying `smtp` reply
when one was returned. `retryable` is true for `429` and `5xx`; retrying is
never automatic.

### Errors

Rejected SMTP commands raise `SMTPError`; when every recipient is rejected,
`SMTPTransactionError` is raised with the per-recipient `result`. HTTPS
submission refusals raise `HTTPError` (also exported as `SubmissionError`).

```python
from corbie import HTTPError, SMTPError

try:
    client.send(message)
except SMTPError as error:
    if error.permanent:
        ...  # 5xx: do not retry the same message.
except HTTPError as error:
    if error.permanent:
        ...  # Fix the request, sender identity, or message format.
```

## Signed endpoint and webhook verification

A listener's routing script can call a tenant endpoint with `corbie.http`, and a
webhook subscription can POST listener notification events to an endpoint.
Corbie signs each call with the endpoint's signing secret, not the submission
credential. Verification stops at the signature because the script decides the
`corbie.http` request body; parse the payload your endpoint defines, or decode a
notification delivery into a `NotificationEvent`.

```python
import json
import os

from corbie.webhook import HEADER_LISTENER, Verifier, WebhookRequest

verifier = Verifier(secret=os.environ["CORBIE_ENDPOINT_SECRET"])
request = WebhookRequest.create(method, url, headers, body)  # any adapter
verifier.verify(request)

payload = json.loads(request.body)
caller = request.header(HEADER_LISTENER)  # unsigned context, not authorization
```

For a notification webhook delivery, the event type is in `X-Corbie-Event`
(`accepted`, `attempt`, or `fault`). `verifier.verify_event(request)` verifies
the same signature and decodes the body into a `NotificationEvent`; the
`X-Corbie-Webhook-ID` header is stable across retries and can be used to drop
duplicates.

The signature is HMAC-SHA256 over a canonical request string and is sent in the
`X-Corbie-*` headers. `X-Corbie-Listener`, `X-Corbie-Revision`, and
`X-Corbie-Event` identify the call but are not part of the signature. The
signing secret is used as literal key bytes; do not base64-decode it.

An endpoint configured with a stored credential is called with that credential
header instead of Corbie's signature. Those calls carry no `X-Corbie-*`
headers, so `Verifier` does not apply; authenticate the credential your endpoint
expects.

## Parsing inbound email

An accepted notification carries raw-message access for an MTA listener. Turn
those bytes into headers, addresses, bodies, and decoded attachments.

```python
from corbie.mime import fetch_and_parse_raw_email

if event.accepted is not None and event.accepted.raw_email.access_token:
    email = fetch_and_parse_raw_email(event.accepted.raw_email)
    print(email.subject, len(email.attachments))
```

`parse_email(raw_bytes)` parses bytes you already hold. The asyncio counterpart
is `corbie.aio.mime`. See
[MIME parsing](https://synqronlabs.github.io/corbie-py/mime/) for the full
surface.

## Feedback

Teach the spam filter with the exact raw message bytes Corbie processed, or
perform a one-click unsubscribe. Learning uses the same submission credential as
SMTP submission, over HTTP Basic auth.

```python
from corbie.feedback import Client as FeedbackClient

feedback = FeedbackClient(
    base_url="https://api.corbie.sh",
    username="crb_tx_ab12cd34ef56",
    secret=os.environ["CORBIE_SECRET"],
)
feedback.learn_spam(raw_message_bytes)
```

## Notifications

Consume the durable mail events a listener publishes over NATS JetStream. This
needs the `notify` extra and the listener's credential. An accepted event
carries the listener's routing-script decision, including staged effects, skips,
script log lines, and any fault. A sampled MTA fault event explains a script
fault that deferred the transaction. The same events can instead be POSTed to a
listener webhook subscription and verified with `corbie.webhook`.

```python
from corbie.notify import NotificationClient

with NotificationClient.connect(
    url="wss://nats.corbie.sh",
    username="crb_tx_ab12cd34ef56",
    secret=os.environ["CORBIE_SECRET"],
    listener=listener_id,
) as client:
    for delivery in client.events():
        event = delivery.event
        if event.accepted is not None:
            print(event.accepted.routing_decision.terminal_action)
        elif event.attempt is not None:
            print(event.attempt.channel, event.attempt.status)
        elif event.fault is not None:
            print(event.fault.fault.reason, event.fault.suppressed_faults)
        delivery.ack()
```

The asyncio counterpart is `corbie.aio.notify`. See
[Notifications](https://synqronlabs.github.io/corbie-py/notifications/) for
the full surface.

## Development

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```sh
make install   # uv sync: create .venv and install dev dependencies
make format    # ruff format + safe fixes
make lint      # ruff format --check + ruff check
make typecheck # mypy
make test      # pytest
make check     # every quality gate, including build
make docs      # mkdocs build --strict
```

`make check` mirrors the CI job and must pass before a change is considered
complete.

## Toolchain

| Concern                | Tool                                                                     |
| ---------------------- | ------------------------------------------------------------------------ |
| Environment / deps     | [uv](https://docs.astral.sh/uv/)                                         |
| Build backend          | [hatchling](https://hatch.pypa.io) + [hatch-vcs](https://github.com/ofek/hatch-vcs) |
| Lint / format          | [Ruff](https://docs.astral.sh/ruff/) (`ruff check` + `ruff format`)      |
| Type checking          | [mypy](https://mypy.readthedocs.io) (`strict`)                           |
| Testing                | [pytest](https://docs.pytest.org) + [pytest-cov](https://pytest-cov.readthedocs.io), [trustme](https://trustme.readthedocs.io) |
| API docs               | [MkDocs Material](https://squidfunk.github.io/mkdocs-material/) + [mkdocstrings](https://mkdocstrings.github.io) |
| Versioning / changelog | [hatch-vcs](https://github.com/ofek/hatch-vcs) + [towncrier](https://towncrier.readthedocs.io) |
| Release                | GitHub Actions with PyPI Trusted Publishing and attestations             |

## Releases

Releases are cut from `vMAJOR.MINOR.PATCH` git tags. The version is derived from
the tag by hatch-vcs, and `CHANGELOG.md` is assembled from the fragments in
`changelog.d/`. Publishing runs from GitHub Actions via PyPI Trusted Publishing
(OIDC) with build attestations; do not publish manually.

## License

Apache License 2.0. See [LICENSE](./LICENSE) and [NOTICE](./NOTICE).
