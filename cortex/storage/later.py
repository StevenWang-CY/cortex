"""Changes to rows that are also in memory, written down when there is time.

Nobody waits for the disk. The changes are written in the order in which they came, all that wait in
one transaction. If that fails, they wait for the next one.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import asynccontextmanager
from functools import partial

from cortex.storage.database import SQLiteDatabase, StorageError

logger = logging.getLogger(__name__)

MOST = 24 * 12
"""So many changes wait for a disk that cannot be written: one every five minutes, for a day."""

Change = Callable[[sqlite3.Connection], None]


class Later:
    """``what`` names in the log whose rows they are. It needs a running event loop: whatever is
    told is written by a task."""

    def __init__(self, database: SQLiteDatabase, what: str) -> None:
        self._database = database
        self._what = what
        self._waiting: list[tuple[Change, bool]] = []
        """And whether it has to survive a power cut in the next moment."""
        self._turn = asyncio.Lock()
        self._writer: asyncio.Task[None] | None = None

    @property
    def is_done(self) -> bool:
        """Nothing waits, and nothing is on its way."""

        return not self._waiting and (self._writer is None or self._writer.done())

    def write(self, change: Change) -> None:
        self._waiting.append((change, False))
        while len(self._waiting) > MOST:
            # A disk that has been full for a day. What was asked to go must still go.
            self._waiting.remove(next(change for change in self._waiting if not change[1]))
        if self._writer is None or self._writer.done():
            self._writer = asyncio.create_task(self.written(), name="cortex-rows")

    async def written(self) -> None:
        """Returns once everything is written, or could not be. Nobody who ends Cortex is held up by
        it."""

        try:
            await self._write_down()
        except Exception as error:
            logger.warning("What is known of %s could not be written down yet: %s", self._what, error)

    async def erase(self, change: Change) -> None:
        """Returns once this is done, and nothing of what it erases is left in the file.

        If it raises, it is done with the next change that can be written. The file itself is then
        written anew, because SQLite leaves copies of rows behind where it has moved them. That takes
        as much room again as the file has. If there is not so much, a digest or a time may stay in a
        corner of it.
        """

        self._waiting.append((change, True))
        await self._write_down()
        try:
            await self._database.maintenance(lambda connection: connection.execute("VACUUM"))
        except StorageError as error:
            logger.warning("The rows are erased, but the file was not written anew: %s", error)

    @asynccontextmanager
    async def erased(self) -> AsyncIterator[None]:
        """While somebody else erases all of it: write nothing, and have nothing to write
        afterwards. If they fail, everything is as it was."""

        async with self._turn:
            yield
            self._waiting.clear()

    async def _write_down(self) -> None:
        async with self._turn:
            while self._waiting:
                changes, self._waiting = self._waiting, []
                try:
                    await self._database.transaction(
                        partial(self._make, [change for change, _ in changes]),
                        firm=any(firm for _, firm in changes),
                    )
                except BaseException:
                    self._waiting = changes + self._waiting
                    raise

    def _make(self, changes: Iterable[Change], connection: sqlite3.Connection) -> None:
        """One change after the other. One that the database refuses is left out. It would be refused
        each time, and everything that waits behind it with it."""

        for change in changes:
            connection.execute("SAVEPOINT change")
            try:
                change(connection)
            except (sqlite3.IntegrityError, OverflowError) as error:
                connection.execute("ROLLBACK TO change")
                logger.warning("A row of %s was refused and is left out: %s", self._what, error)
            connection.execute("RELEASE change")


__all__ = ["MOST", "Change", "Later"]
