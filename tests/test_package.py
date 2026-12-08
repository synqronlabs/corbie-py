"""Smoke tests that the package imports and reports a version."""

from __future__ import annotations

import corbie


def test_version_is_a_non_empty_string() -> None:
    assert isinstance(corbie.__version__, str)
    assert corbie.__version__
