"""Tests for the public package surface, ported from corbie-js index.test.ts."""

from __future__ import annotations

import corbie
from corbie import DEFAULT_ADDRESS_PORT


def test_default_address_port() -> None:
    assert DEFAULT_ADDRESS_PORT == 587


def test_public_names_are_importable() -> None:
    for name in corbie.__all__:
        assert hasattr(corbie, name)
