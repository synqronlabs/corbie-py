"""Asynchronous Corbie mail runtime.

Exposes :class:`corbie.aio.Client`, the asyncio counterpart of
:class:`corbie.Client`, with the same semantics and error surface.
"""

from __future__ import annotations

from corbie.aio.client import Client

__all__ = ["Client"]
