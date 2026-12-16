"""Notification payload tests, ported from corbie-js notify/decode.test.ts."""

from __future__ import annotations

import json

import pytest

from corbie.errors import DecodeError
from corbie.notify import (
    AttemptChannel,
    NotificationKind,
    RoutingIntentKind,
    StatusOutcome,
    TerminalAction,
    decode_event,
)
from corbie.notify.event import decode_notification

ACCEPTED = "tenant.tenant-1.listener.listener-1.events.accepted"
ATTEMPT = "tenant.tenant-1.listener.listener-1.events.attempt"
FAULT = "tenant.tenant-1.listener.listener-1.events.fault"

ACCEPTED_BODY = json.dumps(
    {
        "task_id": "task-1",
        "tenant_id": "tenant-1",
        "listener_id": "listener-1",
        "message_ref": "message-ref-1",
        "attempt": 1,
        "accepted_at_utc": 1700000000,
        "occurred_at_utc": 1700000001,
        "routing_decision": {
            "terminal_action": "TERMINAL_ACTION_TYPE_DELIVER",
            "used_listener_default": False,
            "script_revision_id": "rev-1",
            "script_revision": 3,
            "intents": [
                {"kind": "header.set", "header": "X-Seen", "value": "1"},
                {"kind": "header.remove", "header": "X-Originating-IP"},
            ],
            "skipped": [
                {
                    "intent": {"kind": "forward.smtp", "ref": "unverified"},
                    "reason": "destination is not verified",
                }
            ],
            "log": ["hello from the script"],
            "http_calls": [
                {
                    "endpoint": "risk-check",
                    "status": 200,
                    "duration_ms": 12,
                    "request_bytes": 30,
                    "response_bytes": 10,
                    "cached": True,
                }
            ],
        },
        "verdicts": {
            "action": "accept",
            "score": 0,
            "required_score": 5,
            "is_spam": False,
            "has_malware": False,
            "malware_names": [],
            "is_skipped": True,
            "error": "",
        },
        "envelope": {"mail_from": "sender@example.com", "rcpt_to": ["rcpt@example.com"]},
        "message": {"subject": "hi", "message_id": "<1@example.com>"},
        "headers": [{"name": "Subject", "value": "hi"}],
        "raw_email": {
            "url": "https://raw.example/messages/task-1.eml",
            "token_type": "Bearer",
            "access_token": "secret-token",
            "expires_at_utc": 1700100000,
            "size_bytes": 12,
            "sha256_hex": "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824",
            "content_type": "text/plain",
        },
    }
).encode()

SMTP_ATTEMPT_BODY = json.dumps(
    {
        "channel": "smtp",
        "task_id": "task-1",
        "tenant_id": "tenant-1",
        "listener_id": "listener-1",
        "message_ref": "message-ref-1",
        "correlation_id": "accepted-1",
        "status": "deferred",
        "attempt": 3,
        "accepted_at_utc": 1700000000,
        "occurred_at_utc": 1700000001,
        "source_ip": "192.0.2.1",
        "destination_domain": "example.com",
        "remote_host": "mx.example.com",
        "smtp_code": 451,
        "enhanced_status_code": "4.7.1",
        "reason": "smtp_transient",
        "remote_response": "try later",
        "next_retry_at_utc": 1700000060,
        "correlation_task_id": "corr-1",
    }
).encode()

S3_ATTEMPT_BODY = json.dumps(
    {
        "channel": "s3",
        "task_id": "task-1",
        "tenant_id": "tenant-1",
        "listener_id": "listener-1",
        "message_ref": "message-ref-1",
        "correlation_id": "accepted-1",
        "status": "delivered",
        "attempt": 2,
        "accepted_at_utc": 1700000000,
        "occurred_at_utc": 1700000001,
        "storage_ref": "storage-1",
        "bucket_name": "bucket",
        "object_key": "inbound/a.eml",
        "endpoint_host": "s3.example.com",
        "status_code": 200,
    }
).encode()

FAULT_BODY = json.dumps(
    {
        "tenant_id": "tenant-1",
        "listener_id": "listener-1",
        "message_ref": "message-ref-1",
        "occurred_at_utc": 1700000001,
        "script_revision_id": "revision-3",
        "script_revision": 3,
        "mail_from": "sender@example.com",
        "recipient": "rcpt@example.com",
        "smtp_response": "451 4.3.0 try again",
        "fault": {"reason": "runtime_error", "message": "boom", "line": 4},
        "log": ["start"],
        "http_calls": [
            {
                "endpoint": "risk",
                "status": 200,
                "duration_ms": 12,
                "request_bytes": 64,
                "response_bytes": 8,
                "cached": True,
            }
        ],
        "suppressed_faults": 7,
    }
).encode()


def test_decodes_and_maps_an_accepted_event() -> None:
    event = decode_notification(ACCEPTED, ACCEPTED_BODY)
    assert event.kind is NotificationKind.ACCEPTED
    assert event.attempt is None
    accepted = event.accepted
    assert accepted is not None
    assert accepted.task_id == "task-1"
    assert accepted.tenant_id == "tenant-1"
    assert accepted.listener_id == "listener-1"
    assert accepted.message_ref == "message-ref-1"
    assert accepted.attempt == 1
    assert accepted.accepted_at_utc == 1700000000
    assert accepted.occurred_at_utc == 1700000001
    assert accepted.raw_email.access_token == "secret-token"
    assert accepted.verdicts is not None
    assert accepted.verdicts.is_skipped is True
    assert accepted.envelope.mail_from == "sender@example.com"
    assert accepted.envelope.rcpt_to == ("rcpt@example.com",)
    assert accepted.message.subject == "hi"
    assert accepted.headers[0].name == "Subject"

    decision = accepted.routing_decision
    assert decision.terminal_action == TerminalAction.DELIVER
    assert decision.used_listener_default is False
    assert decision.script_revision_id == "rev-1"
    assert decision.script_revision == 3
    assert decision.intents[0].kind == RoutingIntentKind.HEADER_SET
    assert decision.intents[0].header == "X-Seen"
    assert decision.intents[1].kind == RoutingIntentKind.HEADER_REMOVE
    assert decision.skipped[0].intent.kind == RoutingIntentKind.FORWARD_SMTP
    assert decision.skipped[0].reason == "destination is not verified"
    assert decision.log == ("hello from the script",)
    assert decision.fault is None
    assert decision.http_calls[0].endpoint == "risk-check"
    assert decision.http_calls[0].duration_ms == 12
    assert decision.http_calls[0].cached is True


def test_defaults_the_routing_arrays_and_drops_a_zero_revision() -> None:
    body = json.dumps(
        {
            "task_id": "task-1",
            "tenant_id": "tenant-1",
            "listener_id": "listener-1",
            "attempt": 1,
            "accepted_at_utc": 1700000000,
            "occurred_at_utc": 1700000001,
            "routing_decision": {
                "terminal_action": "TERMINAL_ACTION_TYPE_DELIVER",
                "used_listener_default": True,
                "script_revision": 0,
                "log": [],
            },
            "envelope": {"mail_from": "sender@example.com", "rcpt_to": []},
            "raw_email": {
                "url": "",
                "token_type": "",
                "access_token": "",
                "expires_at_utc": 0,
                "size_bytes": 0,
                "sha256_hex": "",
            },
        }
    ).encode()

    event = decode_notification("x.events.accepted", body)
    accepted = event.accepted
    assert accepted is not None
    decision = accepted.routing_decision
    assert decision.terminal_action == TerminalAction.DELIVER
    assert decision.used_listener_default is True
    assert decision.script_revision_id == ""
    assert decision.script_revision == 0
    assert decision.intents == ()
    assert decision.skipped == ()
    assert decision.log == ()
    assert decision.fault is None
    assert decision.http_calls == ()
    assert accepted.message == accepted.message.__class__()
    assert accepted.headers == ()
    assert accepted.raw_email.access_token == ""


def test_decodes_a_routing_fault() -> None:
    body = json.dumps(
        {
            "task_id": "task-1",
            "tenant_id": "tenant-1",
            "listener_id": "listener-1",
            "attempt": 1,
            "accepted_at_utc": 1700000000,
            "occurred_at_utc": 1700000001,
            "routing_decision": {
                "terminal_action": "TERMINAL_ACTION_TYPE_DROP",
                "used_listener_default": True,
                "intents": [],
                "log": ["script fault at line 4"],
                "fault": {
                    "reason": "quarantined",
                    "message": "too many faults",
                    "line": 4,
                },
            },
            "envelope": {"mail_from": "", "rcpt_to": ["rcpt@example.com"]},
            "raw_email": {"url": "", "access_token": ""},
        }
    ).encode()

    event = decode_notification("x.events.accepted", body)
    accepted = event.accepted
    assert accepted is not None
    assert accepted.envelope.mail_from == ""
    assert accepted.routing_decision.fault is not None
    assert accepted.routing_decision.fault.reason == "quarantined"
    assert accepted.routing_decision.fault.message == "too many faults"
    assert accepted.routing_decision.fault.line == 4


def test_requires_an_envelope_sender_field() -> None:
    body = json.dumps(
        {
            "task_id": "task-1",
            "tenant_id": "tenant-1",
            "listener_id": "listener-1",
            "attempt": 1,
            "accepted_at_utc": 1700000000,
            "occurred_at_utc": 1700000001,
            "routing_decision": {
                "terminal_action": "TERMINAL_ACTION_TYPE_DELIVER",
                "used_listener_default": False,
                "intents": [],
                "log": [],
            },
            "envelope": {"rcpt_to": []},
            "raw_email": {"url": "", "access_token": ""},
        }
    ).encode()
    with pytest.raises(DecodeError, match="mail_from"):
        decode_notification("x.events.accepted", body)


def test_decodes_a_sampled_fault_event() -> None:
    event = decode_notification(FAULT, FAULT_BODY)
    assert event.kind is NotificationKind.FAULT
    assert event.accepted is None
    assert event.attempt is None
    fault = event.fault
    assert fault is not None
    assert fault.tenant_id == "tenant-1"
    assert fault.listener_id == "listener-1"
    assert fault.message_ref == "message-ref-1"
    assert fault.occurred_at_utc == 1700000001
    assert fault.script_revision_id == "revision-3"
    assert fault.script_revision == 3
    assert fault.mail_from == "sender@example.com"
    assert fault.recipient == "rcpt@example.com"
    assert fault.smtp_response == "451 4.3.0 try again"
    assert fault.fault.reason == "runtime_error"
    assert fault.fault.message == "boom"
    assert fault.fault.line == 4
    assert fault.log == ("start",)
    assert fault.http_calls[0].endpoint == "risk"
    assert fault.http_calls[0].cached is True
    assert fault.suppressed_faults == 7


@pytest.mark.parametrize(
    ("kind", "body", "expected"),
    [
        ("accepted", ACCEPTED_BODY, NotificationKind.ACCEPTED),
        (" attempt ", SMTP_ATTEMPT_BODY, NotificationKind.ATTEMPT),
        ("fault", FAULT_BODY, NotificationKind.FAULT),
        ("unknown", SMTP_ATTEMPT_BODY, NotificationKind.ATTEMPT),
        ("", ACCEPTED_BODY, NotificationKind.ACCEPTED),
    ],
)
def test_decode_event_decodes_or_probes_by_kind(
    kind: str, body: bytes, expected: NotificationKind
) -> None:
    event = decode_event(kind, body)
    assert event.kind is expected


def test_decode_event_uses_kind_as_error_subject() -> None:
    with pytest.raises(DecodeError) as info:
        decode_event(" attempt ", b"{")
    assert info.value.subject == "attempt"


def test_decodes_fault_without_optional_http_calls() -> None:
    body = json.dumps(
        {
            "tenant_id": "tenant-1",
            "listener_id": "listener-1",
            "message_ref": "message-ref-1",
            "occurred_at_utc": 1700000001,
            "script_revision_id": "revision-3",
            "script_revision": 3,
            "mail_from": "",
            "recipient": "rcpt@example.com",
            "smtp_response": "451 4.3.0 try again",
            "fault": {"reason": "quarantined", "message": "held"},
            "log": [],
            "suppressed_faults": 0,
        }
    ).encode()
    event = decode_notification("x.fault", body)
    assert event.fault is not None
    assert event.fault.http_calls == ()
    assert event.fault.mail_from == ""


@pytest.mark.parametrize(
    ("subject", "body"),
    [
        (
            "x.accepted",
            json.dumps(
                {
                    "task_id": "task-1",
                    "tenant_id": "tenant-1",
                    "listener_id": "listener-1",
                    "attempt": 1,
                    "accepted_at_utc": 1,
                    "occurred_at_utc": 2,
                    "envelope": {"mail_from": ""},
                }
            ).encode(),
        ),
        (
            "x.accepted",
            json.dumps(
                {
                    "task_id": "task-1",
                    "tenant_id": "tenant-1",
                    "listener_id": "listener-1",
                    "attempt": 1,
                    "accepted_at_utc": 1,
                    "occurred_at_utc": 2,
                    "routing_decision": {"used_listener_default": False},
                    "envelope": {"mail_from": ""},
                }
            ).encode(),
        ),
        (
            "x.attempt",
            json.dumps(
                {
                    "task_id": "task-1",
                    "tenant_id": "tenant-1",
                    "listener_id": "listener-1",
                    "status": "delivered",
                    "attempt": 1,
                    "occurred_at_utc": 2,
                }
            ).encode(),
        ),
        (
            "x.attempt",
            json.dumps(
                {
                    "channel": "smtp",
                    "task_id": "task-1",
                    "tenant_id": "tenant-1",
                    "listener_id": "listener-1",
                    "attempt": 1,
                    "occurred_at_utc": 2,
                }
            ).encode(),
        ),
        (
            "x.fault",
            json.dumps(
                {
                    "tenant_id": "tenant-1",
                    "listener_id": "listener-1",
                    "message_ref": "ref",
                    "occurred_at_utc": 2,
                    "script_revision_id": "rev",
                    "script_revision": 1,
                    "mail_from": "",
                    "recipient": "r@example.com",
                    "smtp_response": "451",
                    "log": [],
                    "suppressed_faults": 0,
                }
            ).encode(),
        ),
    ],
)
def test_rejects_missing_required_fields(subject: str, body: bytes) -> None:
    with pytest.raises(DecodeError):
        decode_notification(subject, body)


def test_rejects_a_non_positive_attempt() -> None:
    body = json.loads(SMTP_ATTEMPT_BODY)
    body["attempt"] = 0
    with pytest.raises(DecodeError, match="positive"):
        decode_notification(ATTEMPT, json.dumps(body).encode())


@pytest.mark.parametrize(
    ("body", "channel", "status"),
    [
        (SMTP_ATTEMPT_BODY, AttemptChannel.SMTP, StatusOutcome.DEFERRED),
        (S3_ATTEMPT_BODY, AttemptChannel.S3, StatusOutcome.DELIVERED),
    ],
)
def test_decodes_attempt_channels(
    body: bytes, channel: AttemptChannel, status: StatusOutcome
) -> None:
    event = decode_notification(ATTEMPT, body)
    assert event.kind is NotificationKind.ATTEMPT
    assert event.accepted is None
    assert event.attempt is not None
    assert event.attempt.channel == channel
    assert event.attempt.status == status
    assert event.attempt.correlation_id == "accepted-1"
    assert event.attempt.message_ref == "message-ref-1"


def test_maps_every_smtp_attempt_field() -> None:
    event = decode_notification(ATTEMPT, SMTP_ATTEMPT_BODY)
    assert event.attempt is not None
    attempt = event.attempt
    assert attempt.channel == "smtp"
    assert attempt.task_id == "task-1"
    assert attempt.tenant_id == "tenant-1"
    assert attempt.listener_id == "listener-1"
    assert attempt.message_ref == "message-ref-1"
    assert attempt.correlation_id == "accepted-1"
    assert attempt.status == "deferred"
    assert attempt.attempt == 3
    assert attempt.accepted_at_utc == 1700000000
    assert attempt.occurred_at_utc == 1700000001
    assert attempt.source_ip == "192.0.2.1"
    assert attempt.destination_domain == "example.com"
    assert attempt.remote_host == "mx.example.com"
    assert attempt.smtp_code == 451
    assert attempt.enhanced_status_code == "4.7.1"
    assert attempt.reason == "smtp_transient"
    assert attempt.remote_response == "try later"
    assert attempt.next_retry_at_utc == 1700000060
    assert attempt.correlation_task_id == "corr-1"


def test_maps_every_s3_attempt_field() -> None:
    event = decode_notification(ATTEMPT, S3_ATTEMPT_BODY)
    assert event.attempt is not None
    attempt = event.attempt
    assert attempt.channel == "s3"
    assert attempt.status == "delivered"
    assert attempt.storage_ref == "storage-1"
    assert attempt.bucket_name == "bucket"
    assert attempt.object_key == "inbound/a.eml"
    assert attempt.endpoint_host == "s3.example.com"
    assert attempt.status_code == 200


@pytest.mark.parametrize("subject", ["", "unknown"])
@pytest.mark.parametrize(
    ("name", "body"),
    [("accepted", ACCEPTED_BODY), ("attempt", S3_ATTEMPT_BODY), ("fault", FAULT_BODY)],
)
def test_falls_back_to_the_body_shape(subject: str, name: str, body: bytes) -> None:
    del name
    assert decode_notification(subject, body) is not None


@pytest.mark.parametrize(
    ("name", "body", "legacy_type"),
    [
        ("accepted", ACCEPTED_BODY, "inbound_email"),
        ("attempt", S3_ATTEMPT_BODY, "s3_egress_status"),
    ],
)
def test_ignores_the_removed_event_type(name: str, body: bytes, legacy_type: str) -> None:
    parsed = json.loads(body)
    parsed["event_type"] = legacy_type
    event = decode_notification(f"tenant.t.listener.l.events.{name}", json.dumps(parsed).encode())
    assert event.kind.value == name


def test_reports_invalid_json_with_the_subject() -> None:
    with pytest.raises(DecodeError) as info:
        decode_notification(ACCEPTED, b"{")
    assert info.value.subject == ACCEPTED


def test_reports_an_unrecognized_body() -> None:
    with pytest.raises(DecodeError):
        decode_notification("x.events.unknown", json.dumps({"foo": "bar"}).encode())


def test_reports_a_field_with_the_wrong_type() -> None:
    body = json.dumps(
        {
            "channel": "smtp",
            "task_id": "task-1",
            "tenant_id": "tenant-1",
            "listener_id": "listener-1",
            "status": "delivered",
            "attempt": "one",
            "occurred_at_utc": 1700000001,
        }
    ).encode()
    with pytest.raises(DecodeError):
        decode_notification(ATTEMPT, body)


def test_reports_a_malformed_routing_intent() -> None:
    body = json.dumps(
        {
            "task_id": "task-1",
            "tenant_id": "tenant-1",
            "listener_id": "listener-1",
            "attempt": 1,
            "accepted_at_utc": 1700000000,
            "occurred_at_utc": 1700000001,
            "routing_decision": {
                "terminal_action": "TERMINAL_ACTION_TYPE_DELIVER",
                "used_listener_default": False,
                "intents": [{"kind": 42}],
                "log": [],
            },
            "envelope": {"mail_from": "", "rcpt_to": []},
            "raw_email": {"url": "", "access_token": ""},
        }
    ).encode()
    with pytest.raises(DecodeError):
        decode_notification("x.events.accepted", body)


@pytest.mark.parametrize(
    ("subject", "kind"),
    [
        ("tenant.tenant-1.listener.listener-1.events.accepted", NotificationKind.ACCEPTED),
        ("  spaced.attempt  ", NotificationKind.ATTEMPT),
    ],
)
def test_subject_kind_dispatch(subject: str, kind: NotificationKind) -> None:
    body = ACCEPTED_BODY if kind is NotificationKind.ACCEPTED else SMTP_ATTEMPT_BODY
    assert decode_notification(subject, body).kind is kind
