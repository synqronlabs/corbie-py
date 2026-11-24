# mxRaven Python SDK

The official Python SDK for the mxRaven **mail-facing** runtime surfaces.

It covers these integration points:

- **SMTP submission** (`mxraven`) — submit mail through the mxRaven submission
  service.
- **Signed endpoint requests** (`mxraven.webhook`) — verify the signatures on
  `mx.http` calls made by a listener's routing script.
- **MIME parsing** (`mxraven.mime`) — turn the raw message behind an accepted
  notification into headers, bodies, and decoded attachments.
- **Feedback** (`mxraven.feedback`) — train the spam filter and perform RFC 8058
  one-click unsubscribes.
- **Notifications** (`mxraven.notify`) — consume a listener's accepted-message,
  delivery-attempt, and sampled routing-fault events over NATS JetStream,
  including routing-script decisions.

Control-plane administration is out of scope and lives in the separate
control-plane SDK.

!!! note "Stable API"
    The public API follows Semantic Versioning. Breaking changes require a new
    major release.

## Install

```sh
uv add mxraven
# or
pip install mxraven
```

See [SMTP submission](submission.md), [Signed endpoint requests](webhooks.md),
[MIME parsing](mime.md), [Feedback](feedback.md), and
[Notifications](notifications.md) for usage, or the
[API reference](reference/index.md) for the complete surface.
