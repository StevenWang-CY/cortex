"""The rows of the estimate of focus and strain, at hand in memory and kept in the database.

Whoever reads never waits for the disk, and whoever writes does not either. Changes are
written in the order in which they came, all that wait in one transaction. If that fails,
they wait for the next one.

There is little of it: a byte for every five minutes of a season, and some stretches of time
a day. A digest of what somebody was with is written, and never read again except to go on
with a piece after a restart.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from array import array
from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import asynccontextmanager
from functools import partial
from typing import Any

from cortex.storage.database import SQLiteDatabase, StorageError

logger = logging.getLogger(__name__)

FIVE_MS = 5 * 60_000
A_DAY = 24 * 12
"""So many five minutes."""
ASIDE = 128
"""Is added to how undivided five minutes were, if most of them went to mail, a film or a game."""

TABLES = ("estimate_fives", "estimate_pieces", "estimate_hard", "estimate_said")

MOST = A_DAY
"""So many changes wait for a disk that cannot be written."""
FOREVER = 1 << 62

Change = Callable[[sqlite3.Connection], None]
Piece = tuple[int, int, int, str, int, str]
"""From, until, how many seconds are known, and a digest. If it is still open: until when it can
go on, and what tools belong to."""


class EstimateStore:
    """Times are Unix milliseconds. A row belongs to a time if it reaches into it.

    It needs a running event loop: whatever is told is written by a task.
    """

    def __init__(self, database: SQLiteDatabase) -> None:
        self._database = database
        self._fives: dict[int, bytearray] = {}
        """For each day since 1970 how undivided its five minutes were, in hundredths. 0 is
        unknown."""
        self._pieces = array("q")
        """From, until and how many seconds are known, one piece after the other."""
        self._hard: list[tuple[int, int, str, int]] = []
        self._said: list[tuple[int, int, str, int]] = []
        self._waiting: list[tuple[Change, bool]] = []
        """And whether it has to survive a power cut in the next moment."""
        self._turn = asyncio.Lock()
        self._writer: asyncio.Task[None] | None = None

    # -- reading ----------------------------------------------------------------------

    async def load(self) -> tuple[list[Piece], list[tuple[int, int, str, int, bool]]]:
        """Take up everything. Returns the pieces and the hard stretches that were still open."""

        fives, pieces, hard, said = await self._database.read(_read)
        for start_ms, percent, aside in fives:
            self._set(start_ms, percent, aside)
        for start, end, seconds, _, still, _ in pieces:
            if not still:
                self._pieces.extend((start, end, seconds))
        self._hard += [row[:4] for row in hard if not row[4]]
        self._said += said
        return [row for row in pieces if row[4]], [(*row[:4], True) for row in hard if row[4]]

    def fives(self, start_ms: int, end_ms: int) -> list[tuple[int, int, bool]]:
        first, last = start_ms // FIVE_MS, -(-end_ms // FIVE_MS)
        return [
            ((day * A_DAY + place) * FIVE_MS, value % ASIDE, value >= ASIDE)
            for day, page in self._fives.items()
            if first < (day + 1) * A_DAY and day * A_DAY < last
            for place, value in enumerate(page)
            if value and first <= day * A_DAY + place < last
        ]

    def pieces(self, start_ms: int, end_ms: int) -> list[tuple[int, int, int]]:
        rows = zip(self._pieces[0::3], self._pieces[1::3], self._pieces[2::3], strict=True)
        return [row for row in rows if row[0] < end_ms and row[1] > start_ms]

    def hard(self, start_ms: int, end_ms: int) -> list[tuple[int, int, str, int]]:
        return [row for row in self._hard if row[0] < end_ms and row[1] > start_ms]

    def said(self, start_ms: int, end_ms: int) -> list[tuple[int, int, str, int]]:
        return [row for row in self._said if row[0] < end_ms and row[1] > start_ms]

    # -- writing ----------------------------------------------------------------------

    def keep(
        self,
        fives: Iterable[tuple[int, int, bool]],
        pieces: Iterable[Piece],
        hard: Iterable[tuple[int, int, str, int, bool]],
    ) -> None:
        """What was open is replaced by this. What is open is written, and nobody is told."""

        fives, pieces, hard = tuple(fives), tuple(pieces), tuple(hard)
        for five in fives:
            self._set(*five)
        for start, end, seconds, _, still, _ in pieces:
            if not still:
                self._pieces.extend((start, end, seconds))
        self._hard += [row[:4] for row in hard if not row[4]]
        self._write(partial(_keep, fives, pieces, hard))

    def say(self, row: tuple[int, int, str, int]) -> None:
        self._said = [known for known in self._said if known[:3] != row[:3]] + [row]
        self._write(partial(_say, row))

    def unsay(self, start_ms: int, end_ms: int, answer: str) -> None:
        name = start_ms, end_ms, answer
        self._said = [known for known in self._said if known[:3] != name]
        self._write(partial(_unsay, name))

    async def erase(self, start_ms: int, end_ms: int) -> None:
        """Returns once nothing of this time is left in the file.

        If it raises, the rows are gone from memory, and they go from the file with the next
        change that can be written. The file itself is then written anew, because SQLite leaves
        copies of rows behind where it has moved them. That takes as much room again as the
        file has. If there is not so much, a digest or a time may stay in a corner of it.
        """

        # The database refuses larger numbers, and what it refuses is left out.
        start_ms, end_ms = max(start_ms, 0), min(end_ms, FOREVER)
        self._forget(start_ms, end_ms)
        self._waiting.append((partial(_erase, start_ms, end_ms), True))
        await self._write_down()
        try:
            await self._database.maintenance(lambda connection: connection.execute("VACUUM"))
        except StorageError as error:
            logger.warning("The rows are erased, but the file was not written anew: %s", error)

    @asynccontextmanager
    async def erased(self) -> AsyncIterator[None]:
        """While somebody else erases all of it: write nothing, and have nothing afterwards.
        If they fail, everything is as it was."""

        async with self._turn:
            yield
            self._waiting.clear()
            self._fives.clear()
            del self._pieces[:]
            self._hard.clear()
            self._said.clear()

    async def written(self) -> None:
        """Returns once everything is written, or could not be."""

        await self._try_to_write()

    # -- inside -----------------------------------------------------------------------

    def _write(self, change: Change) -> None:
        self._waiting.append((change, False))
        while len(self._waiting) > MOST:
            # A disk that has been full for a day. What was asked to go must still go.
            self._waiting.remove(next(change for change in self._waiting if not change[1]))
        if self._writer is None or self._writer.done():
            self._writer = asyncio.create_task(self._try_to_write(), name="cortex-estimate-rows")

    async def _try_to_write(self) -> None:
        """Nobody waits for this, and nobody who ends Cortex is held up by it."""

        try:
            await self._write_down()
        except Exception as error:
            logger.warning("The estimate could not be written down yet: %s", error)

    async def _write_down(self) -> None:
        async with self._turn:
            while self._waiting:
                changes, self._waiting = self._waiting, []
                try:
                    await self._database.transaction(
                        partial(_make, [change for change, _ in changes]),
                        firm=any(firm for _, firm in changes),
                    )
                except BaseException:
                    self._waiting = changes + self._waiting
                    raise

    def _set(self, start_ms: int, percent: int, aside: bool = False) -> None:
        day, place = divmod(start_ms // FIVE_MS, A_DAY)
        value = percent + ASIDE if aside else percent
        self._fives.setdefault(day, bytearray(A_DAY))[place] = value

    def _forget(self, start_ms: int, end_ms: int) -> None:
        for five_ms, *_ in self.fives(start_ms, end_ms):
            self._set(five_ms, 0)
        self._fives = {day: page for day, page in self._fives.items() if any(page)}
        gone = self.pieces(start_ms, end_ms)
        stay = [row for row in self.pieces(0, FOREVER) if row not in gone]
        self._pieces = array("q", [number for row in stay for number in row])
        self._hard = [row for row in self._hard if row[0] >= end_ms or row[1] <= start_ms]
        self._said = [row for row in self._said if row[0] >= end_ms or row[1] <= start_ms]


# -- on the disk ----------------------------------------------------------------------


def _read(connection: sqlite3.Connection) -> tuple[list[tuple[Any, ...]], ...]:
    """Every table in the order of time."""

    return tuple(
        [tuple(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY start_unix_ms")]
        for table in TABLES
    )


def _make(changes: Iterable[Change], connection: sqlite3.Connection) -> None:
    """One change after the other, with zeros over whatever goes.

    One that the database refuses is left out. It would be refused each time, and everything
    that waits behind it with it.
    """

    connection.execute("PRAGMA secure_delete=ON")
    try:
        for change in changes:
            connection.execute("SAVEPOINT change")
            try:
                change(connection)
            except (sqlite3.IntegrityError, OverflowError) as error:
                connection.execute("ROLLBACK TO change")
                logger.warning("A row of the estimate was refused and is left out: %s", error)
            connection.execute("RELEASE change")
    finally:
        connection.execute("PRAGMA secure_delete=FAST")


def _keep(
    fives: Iterable[tuple[int, int, bool]],
    pieces: Iterable[Piece],
    hard: Iterable[tuple[int, int, str, int, bool]],
    connection: sqlite3.Connection,
) -> None:
    connection.execute("DELETE FROM estimate_pieces WHERE open_until_unix_ms")
    connection.execute("DELETE FROM estimate_hard WHERE open")
    connection.executemany("INSERT OR REPLACE INTO estimate_fives VALUES (?, ?, ?)", fives)
    connection.executemany(
        "INSERT OR REPLACE INTO estimate_pieces VALUES (?, ?, ?, ?, ?, ?)", pieces
    )
    connection.executemany("INSERT OR REPLACE INTO estimate_hard VALUES (?, ?, ?, ?, ?)", hard)


def _say(row: tuple[int, int, str, int], connection: sqlite3.Connection) -> None:
    connection.execute("INSERT OR REPLACE INTO estimate_said VALUES (?, ?, ?, ?)", row)


def _unsay(name: tuple[int, int, str], connection: sqlite3.Connection) -> None:
    connection.execute(
        "DELETE FROM estimate_said WHERE start_unix_ms=? AND end_unix_ms=? AND answer=?", name
    )


def _erase(start_ms: int, end_ms: int, connection: sqlite3.Connection) -> None:
    connection.execute(
        "DELETE FROM estimate_fives WHERE start_unix_ms < ? AND start_unix_ms + ? > ?",
        (end_ms, FIVE_MS, start_ms),
    )
    for table in TABLES[1:]:
        connection.execute(
            f"DELETE FROM {table} WHERE start_unix_ms < ? AND end_unix_ms > ?",
            (end_ms, start_ms),
        )
