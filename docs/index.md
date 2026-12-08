# Corbie Python SDK

The official Python SDK for the Corbie **mail-facing** runtime surfaces.

It covers these integration points:

- **SMTP submission** (`corbie`) — submit mail through the Corbie submission
  service.
- **Signed endpoint requests** (`corbie.webhook`) — verify the signatures on
  `corbie.http` calls made by a listener's routing script.
- **MIME parsing** (`corbie.mime`) — turn the raw message behind an accepted
  notification into headers, bodies, and decoded attachments.
- **Feedback** (`corbie.feedback`) — train the spam filter and perform RFC 8058
  one-click unsubscribes.
- **Notifications** (`corbie.notify`) — consume a listener's accepted-message,
  delivery-attempt, and sampled routing-fault events over NATS JetStream,
  including routing-script decisions.

Control-plane administration is out of scope and lives in the separate
control-plane SDK.

!!! note "Stable API"
    The public API follows Semantic Versioning. Breaking changes require a new
    major release.

## Install

```sh
uv add corbie
# or
pip install corbie
```

See [SMTP submission](submission.md), [Signed endpoint requests](webhooks.md),
[MIME parsing](mime.md), [Feedback](feedback.md), and
[Notifications](notifications.md) for usage, or the
[API reference](reference/index.md) for the complete surface.
