"""Asking a daemon over HTTP, without a network."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any

import httpx

from cortex.libs.auth import load_or_create_token
from cortex.services.api_gateway.app import create_app
from cortex.services.runtime_daemon import CortexDaemon


@asynccontextmanager
async def asking(
    daemon: CortexDaemon, *, key: str | None = None, **others: Any
) -> AsyncIterator[httpx.AsyncClient]:
    """Shows the key of this Mac with every request, or another one, or none if it is empty.
    ``others`` answer instead of the daemon, by their names in ``Reach``."""

    shown = load_or_create_token() if key is None else key
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(replace(daemon.reach(), **others))),
        base_url="http://127.0.0.1",
        headers={"X-Cortex-Auth-Token": shown} if shown else {},
    ) as client:
        yield client


__all__ = ["asking"]
