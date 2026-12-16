"""Decoded client notification event payloads.

An accepted event carries the parsed message and the routing-script decision
that resolved it; a delivery-attempt event carries the outcome of one egress
side effect.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

from corbie.errors import DecodeError
from corbie.notify.accepted import (
    AcceptedMessage,
    Envelope,
    HeaderField,
    MessageSummary,
    RawEmail,
    Verdicts,
)
from corbie.notify.routing import (
    RoutingDecision,
    RoutingFault,
    RoutingHttpCall,
    RoutingIntent,
    RoutingSkip,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = [
    "AttemptChannel",
    "AttemptEvent",
    "FaultEvent",
    "NotificationEvent",
    "NotificationKind",
    "StatusOutcome",
    "decode_event",
    "decode_notification",
]


class NotificationKind(StrEnum):
    """The kind of notification a :class:`NotificationEvent` carries."""

    ACCEPTED = "accepted"
    ATTEMPT = "attempt"
    FAULT = "fault"


class StatusOutcome(StrEnum):
    """The lifecycle state reported for a delivery attempt.

    Not every channel reports every value: an SMTP attempt can report
    ``suppressed``, and an object-storage attempt reports only the first five.
    The set is open on the wire: a status this SDK does not know is preserved
    as a raw string on :attr:`AttemptEvent.status`.
    """

    ATTEMPTED = "attempted"
    DELIVERED = "delivered"
    DEFERRED = "deferred"
    FAILED = "failed"
    EXPIRED = "expired"
    SUPPRESSED = "suppressed"


class AttemptChannel(StrEnum):
    """The egress worker that produced an :class:`AttemptEvent`.

    The set is open on the wire: a channel this SDK does not know is preserved
    as a raw string on :attr:`AttemptEvent.channel`, which still compares equal
    to the matching member.
    """

    SMTP = "smtp"
    S3 = "s3"


@dataclass(frozen=True, slots=True)
class AttemptEvent:
    """One delivery attempt for an accepted message.

    :attr:`channel` names the egress worker that produced the attempt; the
    remaining fields describe that worker's protocol and default when they do
    not apply. A routing script that stages several effects reports each one,
    so an inbound message whose script forwards and archives produces an
    attempt event for each. Every attempt carries a :attr:`correlation_id` that
    points at the ``task_id`` of the accepted event for the message it stems
    from.

    Attributes:
        channel: The egress worker that produced the attempt. Compare it
            against :class:`AttemptChannel`; unknown future values are
            preserved as their raw string.
        task_id: The delivery task. For a submission listener it equals the
            accepted event's ``task_id``.
        tenant_id: The owning tenant.
        listener_id: The source listener.
        message_ref: The Corbie message reference, when one was recorded.
        correlation_id: The ``task_id`` of the accepted event for the message,
            when one was recorded.
        status: The attempt outcome. Compare it against :class:`StatusOutcome`;
            unknown future values are preserved as their raw string.
        attempt: The delivery attempt number, starting at 1.
        accepted_at_utc: The Unix time, in seconds, when Corbie accepted the
            message.
        occurred_at_utc: The Unix time, in seconds, when the attempt was built.
        source_ip: The SMTP egress source address, when known.
        destination_domain: The recipient domain for an SMTP attempt.
        remote_host: The remote MTA hostname, when known.
        smtp_code: The remote SMTP reply code.
        enhanced_status_code: The RFC 3463 enhanced status code.
        reason: The bounded, machine-readable delivery classification.
        remote_response: The remote reply text, truncated by the server.
        correlation_task_id: Links a generated DSN back to its original task.
        storage_ref: The storage integration identifier for an ``s3`` attempt.
        bucket_name: The destination bucket for an ``s3`` attempt.
        object_key: The stored object key for an ``s3`` attempt.
        endpoint_host: The storage endpoint host for an ``s3`` attempt.
        error_code: The storage provider error code, when one was returned.
        status_code: The storage HTTP response status for an ``s3`` attempt.
        message: The failure description, truncated by the server.
        next_retry_at_utc: The Unix time, in seconds, of the next attempt when
            the attempt will be retried.
    """

    channel: str = ""
    status: str = ""
    task_id: str = ""
    tenant_id: str = ""
    listener_id: str = ""
    message_ref: str = ""
    correlation_id: str = ""
    attempt: int = 0
    accepted_at_utc: int = 0
    occurred_at_utc: int = 0
    source_ip: str = ""
    destination_domain: str = ""
    remote_host: str = ""
    smtp_code: int = 0
    enhanced_status_code: str = ""
    reason: str = ""
    remote_response: str = ""
    correlation_task_id: str = ""
    storage_ref: str = ""
    bucket_name: str = ""
    object_key: str = ""
    endpoint_host: str = ""
    error_code: str = ""
    status_code: int = 0
    message: str = ""
    next_retry_at_utc: int = 0


@dataclass(frozen=True, slots=True)
class FaultEvent:
    """An MTA listener's routing-script fault.

    A fault defers the transaction with a ``451 4.3.0`` reply, so no accepted
    event exists to carry it. This event is how the tenant learns why the
    message was not accepted.

    Fault events are sampled: each ``smtp-mta`` replica publishes at most one
    per script revision per minute. :attr:`suppressed_faults` counts the same
    revision's faults the replica did not report since its previous event, so
    one sample explains a broken revision without flooding the stream.

    Attributes:
        tenant_id: The owning tenant.
        listener_id: The MTA listener whose script faulted.
        message_ref: The Corbie message reference of the deferred transaction.
        occurred_at_utc: The Unix time, in seconds, when the fault was reported.
        script_revision_id: The published script revision that faulted.
        script_revision: The revision number that faulted.
        mail_from: The envelope sender. It may be empty for a null reverse-path.
        recipient: The recipient context whose routing faulted.
        smtp_response: The reply the sender received, for example a ``451``
            deferral.
        fault: The stable fault reason, message, and script line.
        log: The script's ``corbie.log`` lines, in order.
        http_calls: Every ``corbie.http`` call the invocation made.
        suppressed_faults: Same-revision faults the producer did not report
            since its previous fault event.
    """

    tenant_id: str = ""
    listener_id: str = ""
    message_ref: str = ""
    occurred_at_utc: int = 0
    script_revision_id: str = ""
    script_revision: int = 0
    mail_from: str = ""
    recipient: str = ""
    smtp_response: str = ""
    fault: RoutingFault = field(default_factory=RoutingFault)
    log: tuple[str, ...] = ()
    http_calls: tuple[RoutingHttpCall, ...] = ()
    suppressed_faults: int = 0


@dataclass(frozen=True, slots=True)
class NotificationEvent:
    """A decoded client notification.

    Exactly one of :attr:`accepted`, :attr:`attempt`, or :attr:`fault` is set,
    matching :attr:`kind`.
    """

    kind: NotificationKind
    accepted: AcceptedMessage | None = None
    attempt: AttemptEvent | None = None
    fault: FaultEvent | None = None


_ACCEPTED = "accepted"
_ATTEMPT = "attempt"
_FAULT = "fault"


def decode_event(kind: str, body: bytes | bytearray | memoryview) -> NotificationEvent:
    """Decode one notification event from its kind and raw JSON body.

    `kind` is the event type, such as ``accepted``, ``attempt``, or ``fault``,
    as carried by a webhook ``X-Corbie-Event`` header or the final token of a
    NATS notification subject. When `kind` is empty or unrecognized, the body
    is probed for its shape.

    Args:
        kind: The event type.
        body: The raw JSON body bytes.

    Returns:
        The decoded notification.

    Raises:
        DecodeError: The body is not valid JSON, has a field of the wrong type,
            or cannot be identified.
    """
    normalized = kind.strip()
    return _decode_kind(normalized, normalized, bytes(body))


def decode_notification(subject: str, body: bytes) -> NotificationEvent:
    """Decode one notification body published to a notification subject.

    The event kind is the final token of `subject`. When the subject is
    unavailable or unrecognized, the body is probed: an attempt carries a
    ``channel``, an accepted event carries a ``routing_decision``, and a fault
    event carries a top-level ``fault``.

    Args:
        subject: The notification subject the body was published to.
        body: The raw JSON body bytes.

    Returns:
        The decoded notification.

    Raises:
        DecodeError: The body is not valid JSON, has a field of the wrong type,
            or cannot be identified.
    """
    return _decode_kind(_subject_kind(subject), subject, bytes(body))


def _decode_kind(kind: str, subject: str, body: bytes) -> NotificationEvent:
    source = _parse(subject, body)
    if kind == _ACCEPTED:
        return NotificationEvent(NotificationKind.ACCEPTED, accepted=_accepted(subject, source))
    if kind == _ATTEMPT:
        return NotificationEvent(NotificationKind.ATTEMPT, attempt=_attempt(subject, source))
    if kind == _FAULT:
        return NotificationEvent(NotificationKind.FAULT, fault=_fault_event(subject, source))

    channel = source.get("channel")
    if isinstance(channel, str) and channel != "":
        return NotificationEvent(NotificationKind.ATTEMPT, attempt=_attempt(subject, source))
    if source.get("routing_decision") is not None:
        return NotificationEvent(NotificationKind.ACCEPTED, accepted=_accepted(subject, source))
    if source.get("fault") is not None:
        return NotificationEvent(NotificationKind.FAULT, fault=_fault_event(subject, source))
    message = "unrecognized notification body"
    raise DecodeError(subject, message)


def _subject_kind(subject: str) -> str:
    trimmed = subject.strip()
    index = trimmed.rfind(".")
    return trimmed[index + 1 :].strip() if index >= 0 else trimmed


def _parse(subject: str, body: bytes) -> Mapping[str, object]:
    try:
        data = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        message = "notification payload"
        raise DecodeError(subject, message) from error
    if not isinstance(data, dict):
        message = "unrecognized notification body"
        raise DecodeError(subject, message)
    return data


def _accepted(subject: str, data: Mapping[str, object]) -> AcceptedMessage:
    return AcceptedMessage(
        task_id=_required_str(subject, data, "task_id"),
        tenant_id=_required_str(subject, data, "tenant_id"),
        listener_id=_required_str(subject, data, "listener_id"),
        message_ref=_str(subject, data, "message_ref"),
        attempt=_required_positive_int(subject, data, "attempt"),
        accepted_at_utc=_required_int(subject, data, "accepted_at_utc"),
        occurred_at_utc=_required_int(subject, data, "occurred_at_utc"),
        routing_decision=_routing_decision(
            subject, _required_mapping(subject, data, "routing_decision")
        ),
        verdicts=_optional_verdicts(subject, data),
        envelope=_envelope(subject, _required_mapping(subject, data, "envelope")),
        message=_message(subject, _optional_mapping(subject, data, "message")),
        headers=_headers(subject, _list(subject, data, "headers")),
        raw_email=_raw_email(subject, _optional_mapping(subject, data, "raw_email")),
    )


def _routing_decision(subject: str, data: Mapping[str, object]) -> RoutingDecision:
    revision = _int(subject, data, "script_revision")
    fault = _optional_mapping(subject, data, "fault")
    http_calls = _optional_list(subject, data, "http_calls")
    return RoutingDecision(
        terminal_action=_required_str(subject, data, "terminal_action"),
        used_listener_default=_required_bool(subject, data, "used_listener_default"),
        script_revision_id=_str(subject, data, "script_revision_id"),
        script_revision=revision if revision > 0 else 0,
        intents=tuple(_intent(subject, item) for item in _list(subject, data, "intents")),
        skipped=tuple(_skip(subject, item) for item in _list(subject, data, "skipped")),
        log=_str_tuple(subject, data, "log"),
        fault=_fault(subject, fault) if fault is not None else None,
        http_calls=(
            tuple(_http_call(subject, item) for item in http_calls)
            if http_calls is not None
            else ()
        ),
    )


def _intent(subject: str, value: object) -> RoutingIntent:
    data = _as_mapping(subject, value, "routing intent")
    return RoutingIntent(
        kind=_required_str(subject, data, "kind"),
        header=_str(subject, data, "header"),
        value=_str(subject, data, "value"),
        address=_str(subject, data, "address"),
        ref=_str(subject, data, "ref"),
        pool=_str(subject, data, "pool"),
        key=_str(subject, data, "key"),
        template=_str(subject, data, "template"),
        code=_int(subject, data, "code"),
        enhanced=_str(subject, data, "enhanced"),
        text=_str(subject, data, "text"),
        reason=_str(subject, data, "reason"),
    )


def _skip(subject: str, value: object) -> RoutingSkip:
    data = _as_mapping(subject, value, "skipped intent")
    return RoutingSkip(
        intent=_intent(subject, _required_mapping(subject, data, "intent")),
        reason=_required_text(subject, data, "reason"),
    )


def _fault(subject: str, data: Mapping[str, object]) -> RoutingFault:
    return RoutingFault(
        reason=_required_text(subject, data, "reason"),
        message=_required_text(subject, data, "message"),
        line=_int(subject, data, "line"),
    )


def _http_call(subject: str, value: object) -> RoutingHttpCall:
    data = _as_mapping(subject, value, "http call")
    return RoutingHttpCall(
        endpoint=_required_text(subject, data, "endpoint"),
        status=_required_int(subject, data, "status"),
        duration_ms=_required_int(subject, data, "duration_ms"),
        request_bytes=_required_int(subject, data, "request_bytes"),
        response_bytes=_required_int(subject, data, "response_bytes"),
        error=_str(subject, data, "error"),
        cached=_bool(subject, data, "cached"),
    )


def _optional_verdicts(subject: str, data: Mapping[str, object]) -> Verdicts | None:
    source = _optional_mapping(subject, data, "verdicts")
    if source is None:
        return None
    return Verdicts(
        action=_required_text(subject, source, "action"),
        score=_required_float(subject, source, "score"),
        required_score=_required_float(subject, source, "required_score"),
        is_spam=_required_bool(subject, source, "is_spam"),
        has_malware=_required_bool(subject, source, "has_malware"),
        malware_names=_str_tuple(subject, source, "malware_names"),
        is_skipped=_required_bool(subject, source, "is_skipped"),
        error=_required_text(subject, source, "error"),
    )


def _envelope(subject: str, data: Mapping[str, object]) -> Envelope:
    return Envelope(
        # An empty sender is the null reverse-path, so it must be present as a
        # string but may be empty.
        mail_from=_required_text(subject, data, "mail_from"),
        rcpt_to=_str_tuple(subject, data, "rcpt_to"),
    )


def _message(subject: str, data: Mapping[str, object] | None) -> MessageSummary:
    if data is None:
        return MessageSummary()
    return MessageSummary(
        subject=_str(subject, data, "subject"),
        from_=_str_tuple(subject, data, "from"),
        to=_str_tuple(subject, data, "to"),
        cc=_str_tuple(subject, data, "cc"),
        message_id=_str(subject, data, "message_id"),
        date=_str(subject, data, "date"),
    )


def _headers(subject: str, values: tuple[object, ...]) -> tuple[HeaderField, ...]:
    fields: list[HeaderField] = []
    for value in values:
        data = _as_mapping(subject, value, "header")
        fields.append(
            HeaderField(
                name=_required_str(subject, data, "name"),
                value=_required_text(subject, data, "value"),
            )
        )
    return tuple(fields)


def _raw_email(subject: str, data: Mapping[str, object] | None) -> RawEmail:
    if data is None:
        return RawEmail()
    return RawEmail(
        url=_str(subject, data, "url"),
        token_type=_str(subject, data, "token_type"),
        access_token=_str(subject, data, "access_token"),
        expires_at_utc=_int(subject, data, "expires_at_utc"),
        size_bytes=_int(subject, data, "size_bytes"),
        sha256_hex=_str(subject, data, "sha256_hex"),
        content_type=_str(subject, data, "content_type"),
    )


def _attempt(subject: str, data: Mapping[str, object]) -> AttemptEvent:
    return AttemptEvent(
        channel=_required_str(subject, data, "channel"),
        status=_required_str(subject, data, "status"),
        task_id=_required_str(subject, data, "task_id"),
        tenant_id=_required_str(subject, data, "tenant_id"),
        listener_id=_required_str(subject, data, "listener_id"),
        message_ref=_str(subject, data, "message_ref"),
        correlation_id=_str(subject, data, "correlation_id"),
        attempt=_required_positive_int(subject, data, "attempt"),
        accepted_at_utc=_int(subject, data, "accepted_at_utc"),
        occurred_at_utc=_required_int(subject, data, "occurred_at_utc"),
        source_ip=_str(subject, data, "source_ip"),
        destination_domain=_str(subject, data, "destination_domain"),
        remote_host=_str(subject, data, "remote_host"),
        smtp_code=_int(subject, data, "smtp_code"),
        enhanced_status_code=_str(subject, data, "enhanced_status_code"),
        reason=_str(subject, data, "reason"),
        remote_response=_str(subject, data, "remote_response"),
        correlation_task_id=_str(subject, data, "correlation_task_id"),
        storage_ref=_str(subject, data, "storage_ref"),
        bucket_name=_str(subject, data, "bucket_name"),
        object_key=_str(subject, data, "object_key"),
        endpoint_host=_str(subject, data, "endpoint_host"),
        error_code=_str(subject, data, "error_code"),
        status_code=_int(subject, data, "status_code"),
        message=_str(subject, data, "message"),
        next_retry_at_utc=_int(subject, data, "next_retry_at_utc"),
    )


def _fault_event(subject: str, data: Mapping[str, object]) -> FaultEvent:
    http_calls = _optional_list(subject, data, "http_calls")
    return FaultEvent(
        tenant_id=_required_str(subject, data, "tenant_id"),
        listener_id=_required_str(subject, data, "listener_id"),
        message_ref=_required_str(subject, data, "message_ref"),
        occurred_at_utc=_required_int(subject, data, "occurred_at_utc"),
        script_revision_id=_required_text(subject, data, "script_revision_id"),
        script_revision=_required_int(subject, data, "script_revision"),
        mail_from=_required_text(subject, data, "mail_from"),
        recipient=_required_str(subject, data, "recipient"),
        smtp_response=_required_text(subject, data, "smtp_response"),
        fault=_fault(subject, _required_mapping(subject, data, "fault")),
        log=_required_str_tuple(subject, data, "log"),
        http_calls=(
            tuple(_http_call(subject, item) for item in http_calls)
            if http_calls is not None
            else ()
        ),
        suppressed_faults=_required_int(subject, data, "suppressed_faults"),
    )


def _as_mapping(subject: str, value: object, label: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        message = f"{label} must be an object"
        raise DecodeError(subject, message)
    return value


def _required_mapping(subject: str, data: Mapping[str, object], key: str) -> Mapping[str, object]:
    value = data.get(key)
    if value is None:
        message = f"field {key!r} must be an object"
        raise DecodeError(subject, message)
    return _as_mapping(subject, value, f"field {key!r}")


def _optional_mapping(
    subject: str, data: Mapping[str, object], key: str
) -> Mapping[str, object] | None:
    value = data.get(key)
    if value is None:
        return None
    return _as_mapping(subject, value, f"field {key!r}")


def _list(subject: str, data: Mapping[str, object], key: str) -> tuple[object, ...]:
    return _optional_list(subject, data, key) or ()


def _optional_list(subject: str, data: Mapping[str, object], key: str) -> tuple[object, ...] | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, list):
        message = f"field {key!r} must be an array"
        raise DecodeError(subject, message)
    return tuple(value)


def _required_list(subject: str, data: Mapping[str, object], key: str) -> tuple[object, ...]:
    value = data.get(key)
    if not isinstance(value, list):
        message = f"field {key!r} must be an array"
        raise DecodeError(subject, message)
    return tuple(value)


def _str(subject: str, data: Mapping[str, object], key: str) -> str:
    value = data.get(key)
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    message = f"field {key!r} must be a string"
    raise DecodeError(subject, message)


def _required_str(subject: str, data: Mapping[str, object], key: str) -> str:
    value = data.get(key)
    if isinstance(value, str) and value != "":
        return value
    message = f"field {key!r} must be a non-empty string"
    raise DecodeError(subject, message)


def _required_text(subject: str, data: Mapping[str, object], key: str) -> str:
    value = data.get(key)
    if isinstance(value, str):
        return value
    message = f"field {key!r} must be a string"
    raise DecodeError(subject, message)


def _int(subject: str, data: Mapping[str, object], key: str) -> int:
    value = data.get(key)
    if value is None:
        return 0
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    message = f"field {key!r} must be an integer"
    raise DecodeError(subject, message)


def _required_int(subject: str, data: Mapping[str, object], key: str) -> int:
    value = data.get(key)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    message = f"field {key!r} must be an integer"
    raise DecodeError(subject, message)


def _required_positive_int(subject: str, data: Mapping[str, object], key: str) -> int:
    value = _required_int(subject, data, key)
    if value > 0:
        return value
    message = f"field {key!r} must be a positive integer"
    raise DecodeError(subject, message)


def _required_float(subject: str, data: Mapping[str, object], key: str) -> float:
    value = data.get(key)
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    message = f"field {key!r} must be a number"
    raise DecodeError(subject, message)


def _bool(subject: str, data: Mapping[str, object], key: str) -> bool:
    value = data.get(key)
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    message = f"field {key!r} must be a boolean"
    raise DecodeError(subject, message)


def _required_bool(subject: str, data: Mapping[str, object], key: str) -> bool:
    value = data.get(key)
    if isinstance(value, bool):
        return value
    message = f"field {key!r} must be a boolean"
    raise DecodeError(subject, message)


def _str_tuple(subject: str, data: Mapping[str, object], key: str) -> tuple[str, ...]:
    return _string_tuple(subject, _list(subject, data, key), key)


def _required_str_tuple(subject: str, data: Mapping[str, object], key: str) -> tuple[str, ...]:
    return _string_tuple(subject, _required_list(subject, data, key), key)


def _string_tuple(subject: str, values: tuple[object, ...], key: str) -> tuple[str, ...]:
    items: list[str] = []
    for value in values:
        if not isinstance(value, str):
            message = f"field {key!r} must be an array of strings"
            raise DecodeError(subject, message)
        items.append(value)
    return tuple(items)
