# Notifications

The notification stream is Corbie's pull channel for mail events. It publishes
the durable events a listener produces over NATS JetStream, using the same
credential as submission. Notifications are off by default; enable them for the
listener with the Corbie administrative API first, which creates the durable
consumer the client reads from. The same events can also be delivered over
signed HTTP webhooks by creating a listener webhook subscription and verifying
the deliveries with `corbie.webhook`.

This surface needs the optional `notify` extra, which installs the NATS
transport:

```sh
uv add "corbie[notify]"
# or
pip install "corbie[notify]"
```

The rest of the SDK stays dependency-free.

## Events

Each event is one of three kinds. On the notification stream the kind is the
final token of the NATS subject (`accepted`, `attempt`, or `fault`). When the
subject is unavailable, the SDK probes the body: an attempt carries a `channel`,
an accepted event carries a `routing_decision`, and a fault event carries a
top-level `fault`.

- `accepted` — a message the listener accepted after its routing script
  resolved, decoded into `corbie.notify.AcceptedMessage`. It carries the SMTP
  envelope, the parsed header summary, every header, the routing decision, and
  optional scan verdicts. An MTA listener's accepted event also carries
  raw-message access that `RawEmail.fetch()` downloads; a submission
  listener's leaves it empty.
- `attempt` — one egress side effect for an accepted message, decoded into
  `corbie.notify.AttemptEvent`. A routing script that stages several effects
  reports each one, so a message whose script forwards and archives produces an
  attempt event for each. The channel is `smtp` or `s3`.
- `fault` — a sampled MTA routing-script fault, decoded into
  `corbie.notify.FaultEvent`. A faulting MTA script defers the message with a
  `451 4.3.0` reply, so no accepted event exists to explain it. Submission
  faults still use the listener-type default and appear on the accepted event.

Every kind carries `message_ref`, the Corbie message reference. For an
outbound listener it is the value a submission reply reports as
`message_ref=`, so it joins an event back to the send that produced it:
`send()` returns the same value as `result.message_ref`. It is the only
identifier in an event the caller already holds, and it groups the attempts of
a fan-out that otherwise have distinct task ids.

`decode_event(kind, body)` decodes an event from an explicit kind, such as the
`X-Corbie-Event` header of a webhook delivery; `decode_notification(subject,
body)` derives the kind from the final token of a NATS subject.
`decode_event` probes the body when the kind is empty or unrecognized.

### Routing decisions

`AcceptedMessage.routing_decision` records what the listener's Lua routing
script did:

| Field | Meaning |
| --- | --- |
| `terminal_action` | The resolved terminal, one of `TerminalAction`. |
| `used_listener_default` | Whether the listener-type default applied because no script ran, the script staged no terminal, or a submission script faulted. An MTA script fault defers instead. |
| `script_revision_id`, `script_revision` | The published script revision that ran, when one ran. |
| `intents` | The non-terminal effects that executed with the terminal, in call order. |
| `skipped` | Non-terminal effects an execution-time check skipped, such as a header covered by a passing DKIM signature. |
| `log` | The script's `corbie.log` lines, in order. A fault adds a synthesized line. |
| `fault` | Why a submission listener's script faulted and the default applied. An MTA fault is reported by a `FaultEvent`. The message may contain tenant-authored text. |
| `http_calls` | Audit records for `corbie.http` calls: endpoint, status, duration, sizes, error, and `cached` when an identical earlier call in the same transaction answered it. Response bodies are never recorded. |

Compare `terminal_action` against `TerminalAction` and `intents[].kind` against
`RoutingIntentKind`. Both enums are open on the wire, so an unknown future
value is preserved as its raw string.

```python
from corbie.notify import NotificationKind

event = delivery.event
if event.kind is NotificationKind.ACCEPTED and event.accepted is not None:
    decision = event.accepted.routing_decision
    print(decision.terminal_action)
    for line in decision.log:
        print("script:", line)
    if decision.fault is not None:
        print("fault:", decision.fault.reason, decision.fault.message)
```

### Fault events

A `FaultEvent` carries the tenant, listener, and script revision; the deferred
transaction's `message_ref`; the envelope sender and faulted recipient; the
SMTP response the sender received; the `fault` reason, message, and line; the
script's `log` lines; and its `http_calls`.

Fault events are sampled: each `smtp-mta` replica publishes at most one per
script revision per minute. `suppressed_faults` counts that revision's faults
the replica did not report since its previous event, so one sample explains a
broken revision without flooding the stream.

```python
event = delivery.event
if event.kind is NotificationKind.FAULT and event.fault is not None:
    fault = event.fault
    print(fault.script_revision, fault.fault.reason, fault.suppressed_faults)
    for call in fault.http_calls:
        print(call.endpoint, call.status, call.cached)
```

## Receiving events on a webhook

A listener webhook subscription POSTs the same event JSON to a registered
endpoint instead of pulling it over NATS. Each delivery carries
`Content-Type: application/json`, the event type in `X-Corbie-Event`
(`accepted`, `attempt`, or `fault`), the listener in `X-Corbie-Listener`, and a
stable event ID in `X-Corbie-Webhook-ID`. The request is signed with the
endpoint's signing secret exactly like a `corbie.http` call, or carries the
endpoint's stored credential instead.

```python
from corbie.webhook import Verifier, WebhookRequest

verifier = Verifier(secret=endpoint_secret)
request = WebhookRequest.create(method, url, headers, body)  # any adapter
event = verifier.verify_event(request)
if event.accepted is not None:
    handle_accepted(event.accepted)
```

`verify_event` checks the signature, requires `X-Corbie-Event`, and decodes the
body into a `NotificationEvent`. Return any `2xx` status to acknowledge the
delivery; anything else is retried by Corbie. Ignore event types you do not
recognize. See [Signed endpoint and webhook verification](webhooks.md) for the
signature details and error mapping.

An endpoint configured with a stored credential receives its credential header
instead of the signature and `X-Corbie-*` headers, so validate that credential
yourself.

## Synchronous client

```python
import os

from corbie.notify import NotificationClient, NotificationKind

with NotificationClient.connect(
    url="wss://nats.corbie.sh",
    username="crb_tx_ab12cd34ef56",
    secret=os.environ["CORBIE_SECRET"],
    listener=listener_id,
) as client:
    for delivery in client.events():
        event = delivery.event
        if event.kind is NotificationKind.ACCEPTED:
            handle_accepted(event.accepted)
        elif event.kind is NotificationKind.ATTEMPT:
            handle_attempt(event.attempt)
        else:
            handle_fault(event.fault)
        delivery.ack()
```

`consume(handler)` dispatches each event to a handler and manages
acknowledgement:

- a handler that returns normally acknowledges the event;
- a handler that raises leaves the event unacknowledged, and the server
  redelivers it with exponential backoff capped at 30 seconds;
- a handler that returns `STOP_CONSUMING` acknowledges the event and stops
  consumption;
- an event the SDK cannot decode is terminated so it cannot poison the stream.
  Without an `on_error` handler, consumption stops with a `DecodeError`;
  with one, the error is reported and the next event is read.

Handlers run on a worker thread. To stop a blocking `consume` call, call
`close()` from another thread or return `STOP_CONSUMING`.

## Asynchronous client

The asyncio counterpart lives in `corbie.aio.notify` with the same payloads and
error surface:

```python
import asyncio

from corbie.aio.notify import NotificationClient


async def main() -> None:
    client = await NotificationClient.connect(
        url="wss://nats.corbie.sh",
        username="crb_tx_ab12cd34ef56",
        secret=os.environ["CORBIE_SECRET"],
        listener=listener_id,
    )
    try:
        async for delivery in client.events():
            await handle(delivery.event)
            await delivery.ack()
    finally:
        await client.close()


asyncio.run(main())
```

A handler may be a plain callable or a coroutine function. Cancelling the
`consume` task is a normal stop.

## Retention and delivery

The stream keeps events for 24 hours from creation regardless of
acknowledgement. Acknowledging stops redelivery; it does not remove the event.
A client that is offline longer than the retention window cannot recover the
gap. Connections that share one listener credential share one consumer, so
events are distributed between them rather than duplicated to each.
