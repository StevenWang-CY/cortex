"""End a WebSocket, also one at whose other end nobody reads any more."""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any


async def hang_up(connection: Any, code: int = 1000, reason: str = "", *, within: float) -> None:
    """Say goodbye, and after so many seconds go without it.

    The library has a time of its own for this. But that begins once its last word has gone out,
    and to somebody who does not read it never does.
    """

    try:
        with contextlib.suppress(Exception):
            async with asyncio.timeout(within):
                await connection.close(code, reason)
    finally:
        # Whoever says it may be ended in the middle of it.
        cut(connection)


def cut(connection: Any) -> None:
    """Without a goodbye, because nobody hears it any more. If it is over already nothing happens.

    A connection that is just closing has forgotten its loop. asyncio stumbles over that, and there
    is nothing left to end then.
    """

    with contextlib.suppress(AttributeError):
        connection.transport.abort()


__all__ = ["cut", "hang_up"]
