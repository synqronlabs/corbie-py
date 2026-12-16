"""Routing-script outcomes carried by accepted notifications.

Every listener routes inbound mail with one published Lua script. The script
stages effects, the platform validates and executes them, and the resolved
decision is published on the accepted notification so a client can see exactly
why a message was routed the way it was.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

__all__ = [
    "RoutingDecision",
    "RoutingFault",
    "RoutingHttpCall",
    "RoutingIntent",
    "RoutingIntentKind",
    "RoutingSkip",
    "TerminalAction",
]


class TerminalAction(StrEnum):
    """The terminal action a routing script resolved for a listener context.

    Values are the Corbie worker enum names. Every accepted event carries one,
    including when the listener-type default applied.
    """

    UNSPECIFIED = "TERMINAL_ACTION_TYPE_UNSPECIFIED"
    DELIVER_DEDICATED = "TERMINAL_ACTION_TYPE_DELIVER_DEDICATED"
    SMARTHOST_RELAY = "TERMINAL_ACTION_TYPE_SMARTHOST_RELAY"
    # Retained because the wire enum keeps it; terminal webhook delivery was removed.
    DELIVER_WEBHOOK = "TERMINAL_ACTION_TYPE_DELIVER_WEBHOOK"
    SMTP_FORWARD = "TERMINAL_ACTION_TYPE_SMTP_FORWARD"
    RELAY = "TERMINAL_ACTION_TYPE_RELAY"
    S3_STORE = "TERMINAL_ACTION_TYPE_S3_STORE"
    AUTO_REPLY = "TERMINAL_ACTION_TYPE_AUTO_REPLY"
    DROP = "TERMINAL_ACTION_TYPE_DROP"
    REJECT = "TERMINAL_ACTION_TYPE_REJECT"
    DELIVER = "TERMINAL_ACTION_TYPE_DELIVER"
    SRS_RETURN = "TERMINAL_ACTION_TYPE_SRS_RETURN"
    LOCAL_DSN = "TERMINAL_ACTION_TYPE_LOCAL_DSN"


class RoutingIntentKind(StrEnum):
    """The kind of effect a routing script staged.

    Values are the routing script's own effect names. The set is open on the
    wire: a kind this SDK does not know is preserved as a raw string on
    :attr:`RoutingIntent.kind`.
    """

    HEADER_SET = "header.set"
    HEADER_APPEND = "header.append"
    HEADER_REMOVE = "header.remove"
    RECIPIENT_ADD = "recipients.add"
    ARCHIVE_S3 = "archive.s3"
    FORWARD_SMTP = "forward.smtp"
    DELIVER_SHARED = "deliver.shared"
    DELIVER_DEDICATED = "deliver.dedicated"
    DELIVER_SMARTHOST = "deliver.smarthost"
    RELAY_SMTP = "relay.smtp"
    REPLY = "reply"
    DROP = "drop"
    REJECT = "reject"
    DEFER = "defer"


@dataclass(frozen=True, slots=True)
class RoutingIntent:
    """One effect a routing script staged.

    The wire shape is one flat object whose populated fields depend on
    :attr:`kind`; this type mirrors it rather than modelling each kind as a
    separate union, so a kind the server adds still decodes without losing its
    fields.

    Attributes:
        kind: The effect kind. Compare it against :class:`RoutingIntentKind`;
            unknown future values are preserved as their raw string.
        header: The header name for ``header.set``, ``header.append``, and
            ``header.remove``.
        value: The header value for ``header.set`` and ``header.append``.
        address: The recipient address for ``recipients.add``.
        ref: The destination reference for ``forward.smtp``, ``relay.smtp``,
            ``deliver.smarthost``, and ``archive.s3``.
        pool: The dedicated IP pool reference for the delivery kinds that
            accept one.
        key: The object key for ``archive.s3``.
        template: The template reference for ``reply``.
        code: The SMTP reply code for ``reject`` and ``defer``.
        enhanced: The RFC 3463 enhanced status code for ``reject`` and
            ``defer``.
        text: The reply text for ``reject`` and ``defer``.
        reason: The machine-readable reason recorded for the effect.
    """

    kind: str = ""
    header: str = ""
    value: str = ""
    address: str = ""
    ref: str = ""
    pool: str = ""
    key: str = ""
    template: str = ""
    code: int = 0
    enhanced: str = ""
    text: str = ""
    reason: str = ""


@dataclass(frozen=True, slots=True)
class RoutingSkip:
    """A non-terminal effect that an execution-time check skipped.

    Attributes:
        intent: The effect that was skipped.
        reason: Why it was skipped, for example a header covered by a passing
            signature.
    """

    intent: RoutingIntent = field(default_factory=RoutingIntent)
    reason: str = ""


@dataclass(frozen=True, slots=True)
class RoutingFault:
    """Why a routing script faulted.

    On a submission listener, the fault made the listener-type default apply
    and is carried by :class:`RoutingDecision`. On an MTA listener it deferred
    the transaction and is carried by :class:`corbie.notify.FaultEvent`.

    Attributes:
        reason: The stable fault reason, for example ``quarantined`` or
            ``routing_budget_exhausted``.
        message: The human-readable failure description. It may contain
            tenant-authored text; do not treat it as trusted markup.
        line: The script line that faulted, or ``0`` when the fault has no
            source position.
    """

    reason: str = ""
    message: str = ""
    line: int = 0


@dataclass(frozen=True, slots=True)
class RoutingHttpCall:
    """The audit record of one ``corbie.http`` call.

    Response bodies are never recorded. :attr:`status` is ``0`` when the
    request did not produce an HTTP response.

    Attributes:
        endpoint: The endpoint reference the script named.
        status: The HTTP response status, or ``0`` when no response was
            received.
        duration_ms: The wall-clock duration of the call in milliseconds.
        request_bytes: The request body size in bytes.
        response_bytes: The response body size in bytes, capped by the
            platform.
        error: The transport failure description, when the call failed.
        cached: Whether an identical earlier call in the same MTA transaction
            answered this one, so the endpoint was called only once for both.
    """

    endpoint: str = ""
    status: int = 0
    duration_ms: int = 0
    request_bytes: int = 0
    response_bytes: int = 0
    error: str = ""
    cached: bool = False


@dataclass(frozen=True, slots=True)
class RoutingDecision:
    """What a listener's routing script did for one accepted message.

    The decision records the terminal, the executed non-terminal effects, the
    effects an execution-time check skipped, the script's own log lines, and
    any fault, so routing can be debugged from the event stream alone.

    Attributes:
        terminal_action: The resolved terminal action. Compare it against
            :class:`TerminalAction`; unknown future values are preserved as
            their raw string.
        used_listener_default: Whether the listener-type default applied. The
            default applies when the listener has no published script, the
            script staged no terminal, or a submission script faulted.
            Submission listeners default to shared-pool delivery; MTA listeners
            default to dropping the message. An MTA script fault does not use
            the default: it defers the transaction and publishes a
            :class:`corbie.notify.FaultEvent` instead.
        script_revision_id: The published script revision that ran, when one
            ran.
        script_revision: The published script revision number that ran, or
            ``0`` when no script ran. Revision numbers start at 1.
        intents: The non-terminal effects that executed with the terminal, in
            call order. The terminal effect itself is described by
            :attr:`terminal_action`.
        skipped: Non-terminal effects skipped by an execution-time check.
        log: The script's ``corbie.log`` lines, in order. At most 8 lines of 256
            bytes each, with CR and LF escaped by the platform. A fault adds a
            synthesized line, so this is populated even when the script
            failed.
        fault: The fault that made the listener-type default apply on a
            submission listener. An MTA script fault is reported by a
            :class:`corbie.notify.FaultEvent` instead.
        http_calls: Every ``corbie.http`` call the invocation made. At most two. A
            repeated identical call within one MTA transaction carries
            :attr:`RoutingHttpCall.cached`.
    """

    terminal_action: str = ""
    used_listener_default: bool = False
    script_revision_id: str = ""
    script_revision: int = 0
    intents: tuple[RoutingIntent, ...] = ()
    skipped: tuple[RoutingSkip, ...] = ()
    log: tuple[str, ...] = ()
    fault: RoutingFault | None = None
    http_calls: tuple[RoutingHttpCall, ...] = ()
