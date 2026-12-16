"""Tests for the public exception hierarchy."""

from __future__ import annotations

import pytest

from corbie.errors import (
    CorbieError,
    FeedbackError,
    HTTPError,
    InvalidSignatureError,
    PayloadTooLargeError,
    RawEmailError,
    SMTPConnectionError,
    SMTPError,
    SMTPProtocolError,
    SMTPTimeoutError,
    SMTPTransactionError,
    SubmissionError,
    WebhookError,
)


@pytest.mark.parametrize(
    ("code", "permanent", "transient"),
    [
        (399, False, False),
        (400, False, True),
        (499, False, True),
        (500, True, False),
        (599, True, False),
        (600, False, False),
    ],
)
def test_smtp_error_predicates(code: int, permanent: bool, transient: bool) -> None:
    error = SMTPError(code, "nope")
    assert error.permanent is permanent
    assert error.transient is transient


def test_smtp_error_formatting() -> None:
    assert str(SMTPError(421, "Try later")) == "smtp 421: Try later"
    assert str(SMTPError(550, "No", "5.1.1")) == "smtp 550 5.1.1: No"


def test_smtp_transaction_error_carries_result() -> None:
    marker = object()
    error = SMTPTransactionError("all recipients rejected", marker)  # type: ignore[arg-type]
    assert error.result is marker
    assert isinstance(error, CorbieError)


def test_connection_errors_are_corbie_errors() -> None:
    assert issubclass(SMTPConnectionError, CorbieError)
    assert issubclass(SMTPTimeoutError, SMTPConnectionError)
    assert issubclass(SMTPProtocolError, CorbieError)


def test_webhook_error_hierarchy() -> None:
    assert issubclass(InvalidSignatureError, WebhookError)
    assert issubclass(PayloadTooLargeError, WebhookError)
    assert issubclass(WebhookError, CorbieError)
    assert issubclass(RawEmailError, CorbieError)
    assert not issubclass(RawEmailError, WebhookError)


@pytest.mark.parametrize(
    ("status", "retryable"),
    [
        (400, False),
        (404, False),
        (429, True),
        (500, True),
        (503, True),
    ],
)
def test_feedback_error_retryable(status: int, retryable: bool) -> None:
    assert FeedbackError(status).retryable is retryable


def test_feedback_error_formatting() -> None:
    assert str(FeedbackError(404)) == "feedback: request failed with status 404"
    assert (
        str(FeedbackError(404, "message evidence not found"))
        == "feedback: request failed with status 404: message evidence not found"
    )


@pytest.mark.parametrize(
    ("status", "permanent", "retryable"),
    [
        (0, False, False),
        (400, True, False),
        (403, True, False),
        (429, False, True),
        (500, False, True),
        (503, False, True),
    ],
)
def test_http_error_predicates(status: int, permanent: bool, retryable: bool) -> None:
    error = HTTPError(status)
    assert error.permanent is permanent
    assert error.retryable is retryable


def test_http_error_carries_smtp_reply() -> None:
    smtp = SMTPError(550, "not permitted", "5.7.1")
    error = HTTPError(403, "not_permitted", "sender denied", 30.0, smtp)
    assert error.status_code == 403
    assert error.code == "not_permitted"
    assert error.detail == "sender denied"
    assert error.message == "sender denied"
    assert error.retry_after == 30.0
    assert error.smtp is smtp
    assert error.__cause__ is smtp
    assert error.permanent is True
    assert error.retryable is False
    assert str(error) == "mail: HTTP submission 403 not_permitted: sender denied"
    assert SubmissionError is HTTPError


def test_http_error_smtp_reply_decides_permanent() -> None:
    transient = HTTPError(403, detail="", smtp=SMTPError(450, "try later"))
    assert transient.permanent is False
    assert str(transient) == "mail: HTTP submission 403: try later"
    permanent = HTTPError(503, smtp=SMTPError(550, "no"))
    assert permanent.permanent is True
    assert permanent.retryable is True
