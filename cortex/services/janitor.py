"""Erases once a day what has been kept for as long as it may be, and every hour the copies of
everything that nobody has fetched. As long as nobody can say which day it is, nothing goes."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import NoReturn, Protocol

from cortex.application.clock import Clock
from cortex.application.pace import look_again
from cortex.libs.config.settings import StorageConfig

logger = logging.getLogger(__name__)

DAY = 24 * 60 * 60
SOON, LOOK = 10 * 60.0, 60 * 60.0
"""Seconds until the first time after a start, and between two looks whether a day is over.
A timer stands still while the Mac sleeps, so nobody waits for a whole day in one piece."""
HALF_WRITTEN = 1
"""Days. A file that is still called ``.tmp`` then belongs to somebody who has crashed."""
LEFT_OVER = 7
"""Days, for what versions up to 0.6 have kept and nobody reads any more."""


class Database(Protocol):
    async def enforce_retention(self) -> object:
        """Erase whatever else is kept for a time, once that is over."""


class Copies(Protocol):
    def tidy(self, now: float) -> None:
        """Remove those that nobody has fetched."""


def how_long(storage: StorageConfig) -> dict[str, int]:
    """For each folder, after how many days a file in it goes. A copy from before an update has days
    in it, so it is kept for no longer than those. Nor are the notes about projects and about the
    end of a day, which versions up to 0.6 wrote."""

    return {
        **dict.fromkeys(
            ("sessions", "migration-backups", "projects", "handovers"),
            storage.session_retention_days,
        ),
        "reports": storage.error_retention_days,
        "logs": storage.error_retention_days,
        **dict.fromkeys(("cache", "calibration", "baselines", "chronotype"), LEFT_OVER),
    }


def sweep(root: Path, days: Mapping[str, int], now: float) -> int:
    """Erase the files that nobody has written to for so many days. Says how many went."""

    gone = 0
    for name, most in days.items():
        # From the inside out, so that a folder is looked at when everything in it is gone.
        found = sorted((root / name).rglob("*"), key=lambda path: len(path.parts), reverse=True)
        for path in (*found, root / name):
            try:
                if path.is_dir() and not path.is_symlink():
                    if not any(path.iterdir()):
                        path.rmdir()
                    continue
                if not path.exists() and not path.is_symlink():
                    continue
                kept = HALF_WRITTEN if path.suffix == ".tmp" else most
                if now - path.lstat().st_mtime > kept * DAY:
                    path.unlink()
                    gone += 1
            except OSError as error:
                logger.warning("A file whose time is over is still there: %s", type(error).__name__)
    return gone


class Janitor:
    """``is_believed`` says whether the clock on the wall can be."""

    def __init__(
        self,
        storage: StorageConfig,
        root: Path,
        database: Database,
        copies: Copies,
        clock: Clock,
        is_believed: Callable[[], Awaitable[bool]],
        *,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._days = how_long(storage)
        self._root = root
        self._database = database
        self._copies = copies
        self._clock = clock
        self._is_believed = is_believed
        self._now = now
        self._swept: int | None = None

    async def run(self) -> NoReturn:
        every = SOON
        while True:
            await look_again(every)
            every = LOOK
            if not await self._is_believed():
                continue
            self._copies.tidy(self._now())
            at = self._clock.continuous_ns() // 1_000_000_000
            if self._swept is None or at - self._swept >= DAY:
                self._swept = at
                await self.sweep()

    async def sweep(self) -> None:
        try:
            gone = await asyncio.to_thread(sweep, self._root, self._days, self._now())
            if gone:
                logger.info("%d files are gone whose time was over", gone)
            await self._database.enforce_retention()
        except Exception:
            logger.exception("What is too old could not be erased")


__all__ = ["DAY", "Janitor", "how_long", "sweep"]
