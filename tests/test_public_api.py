"""Tests for the public package surface, ported from corbie-js index.test.ts."""

from __future__ import annotations

import corbie
from corbie import DEFAULT_ADDRESS_PORT, HTTPClient, HTTPError, SubmissionError
from corbie.aio import HTTPClient as AsyncHTTPClient
from corbie.notify import decode_event as notify_decode_event
from corbie.webhook import decode_event as webhook_decode_event


def test_default_address_port() -> None:
    assert DEFAULT_ADDRESS_PORT == 587


def test_public_names_are_importable() -> None:
    for name in corbie.__all__:
        assert hasattr(corbie, name)


def test_mail_surface_additions_are_exported() -> None:
    assert SubmissionError is HTTPError
    assert HTTPClient is not None
    assert AsyncHTTPClient is not None
    assert notify_decode_event is webhook_decode_event
