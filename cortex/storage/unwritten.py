"""What could not be written down, until it is.

A disk can be full for a minute. What somebody chooses in that minute holds all the same, and has
to be there after the next start as well. So whoever could not write says so here, and is asked to
try once more every twenty seconds. As long as nobody waits for that, nobody wakes up.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import NoReturn

from cortex.application.pace import look_again

logger = logging.getLogger(__name__)

AGAIN = 20.0
"""Seconds."""

Write = Callable[[], Awaitable[object]]


class Unwritten:
    """One for the database. Whoever writes there knows it."""

    def __init__(self) -> None:
        self._waiting: dict[Write, None] = {}
        self._known: set[Write] = set()
        """Of these it was said in the log that they fail. Nobody needs to read that every time."""
        self._somebody = asyncio.Event()
        self._told = False
        self.changed: Callable[[], None] = _nobody
        """Is called when something begins to wait, and when nothing does any more."""

    def add(self, write: Write, why: Exception) -> None:
        """This has just failed. If it does so once more, it has to come here once more."""

        if write not in self._known:
            self._known.add(write)
            who = getattr(write, "__qualname__", "Somebody")
            logger.warning("%s could not write, and tries again: %s", who, why)
        self._waiting[write] = None
        self._somebody.set()
        self._tell()

    async def try_again(self) -> None:
        waiting, self._waiting = self._waiting, {}
        for write in waiting:
            try:
                await write()
            except Exception:
                logger.exception("Something could not be written down, and not for want of room")
        self._known &= self._waiting.keys()
        if not self._waiting:
            self._somebody.clear()
        self._tell()

    async def run(self) -> NoReturn:
        while True:
            await self._somebody.wait()
            await look_again(AGAIN)
            await self.try_again()

    def _tell(self) -> None:
        if self._told is not bool(self._waiting):
            self._told = bool(self._waiting)
            self.changed()


def _nobody() -> None:
    return None


__all__ = ["AGAIN", "Unwritten"]
