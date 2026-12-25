"""What the camera saw of somebody at work: a row for every five minutes, at hand in memory and kept in
the database.

It is part of what is estimated of them, stays on this Mac, and goes when that is erased. A season of
long days are twelve thousand rows, and they are read once, when Cortex starts.
"""

from __future__ import annotations

import sqlite3
from bisect import bisect_left
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial
from operator import attrgetter
from typing import NamedTuple

from cortex.storage.database import SQLiteDatabase
from cortex.storage.estimate_store import FIVE_MS, FOREVER
from cortex.storage.later import Later

TABLE = "estimate_seen"


class SeenRow(NamedTuple):
    """In the numbers of the table: hundredths, tenths a minute, thousandths."""

    start_ms: int
    looked: int
    there: int
    at_screen: int | None = None
    pulse: int | None = None
    breathing: int | None = None
    eyes_closed: int | None = None


class SeenStore:
    """Times are Unix milliseconds. It needs a running event loop: whatever is told is written by a
    task."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self._database = database
        self._later = Later(database, "what the camera saw")
        self._rows: list[SeenRow] = []
        """In the order of time."""

    async def load(self) -> None:
        self._rows = await self._database.read(_read)

    def between(self, start_ms: int, end_ms: int) -> list[SeenRow]:
        """Those that begin in this time."""

        return self._rows[self._place(start_ms) : self._place(end_ms)]

    def keep(self, row: SeenRow) -> None:
        """In place of the one that there is of these five minutes, unless that one has seen more of
        them. Then Cortex was started again within them, and this one knows only what came after."""

        place = self._place(row.start_ms)
        there = place < len(self._rows) and self._rows[place].start_ms == row.start_ms
        if there and self._rows[place].looked > row.looked:
            return
        self._rows[place : place + there] = [row]
        self._later.write(partial(_keep, row))

    async def erase(self, start_ms: int, end_ms: int) -> None:
        """Returns once nothing of this time is left in the file, also of five minutes that only
        reach into it. If it raises, the rows are gone from memory, and they go from the file with the
        next change that can be written."""

        first, end_ms = max(0, start_ms - FIVE_MS + 1), min(end_ms, FOREVER)
        del self._rows[self._place(first) : self._place(end_ms)]
        await self._later.erase(partial(_erase, first, end_ms))

    @asynccontextmanager
    async def erased(self) -> AsyncIterator[None]:
        """While somebody else erases all of it: write nothing, and have nothing afterwards."""

        async with self._later.erased():
            yield
            self._rows.clear()

    async def written(self) -> None:
        await self._later.written()

    def _place(self, start_ms: int) -> int:
        return bisect_left(self._rows, start_ms, key=attrgetter("start_ms"))


def _read(connection: sqlite3.Connection) -> list[SeenRow]:
    found = connection.execute(f"SELECT * FROM {TABLE} ORDER BY start_unix_ms")
    return [SeenRow(*row) for row in found]


def _keep(row: SeenRow, connection: sqlite3.Connection) -> None:
    holes = ", ".join("?" for _ in row)
    connection.execute(f"INSERT OR REPLACE INTO {TABLE} VALUES ({holes})", row)


def _erase(start_ms: int, end_ms: int, connection: sqlite3.Connection) -> None:
    connection.execute(
        f"DELETE FROM {TABLE} WHERE start_unix_ms >= ? AND start_unix_ms < ?", (start_ms, end_ms)
    )


__all__ = ["TABLE", "SeenRow", "SeenStore"]
