"""Asynchronous Corbie mail runtime.

Exposes :class:`corbie.aio.Client`, the asyncio counterpart of
:class:`corbie.Client`, with the same semantics and error surface, and
:class:`corbie.aio.HTTPClient` for HTTPS submission.
"""

from __future__ import annotations

from corbie.aio.client import Client, HTTPClient

__all__ = ["Client", "HTTPClient"]
