"""What went to Claude, kept in the database for a week.

It is there so that somebody can read afterwards what they have not read before. So a row is
written before its request leaves, and firmly: whatever happens to this Mac in the next moment, it
says that something may have gone.
"""

from __future__ import annotations

import logging
import sqlite3
from functools import partial
from typing import Final

from cortex.application.clock import Clock
from cortex.libs.ports.went import UNKNOWN, Question, Went
from cortex.storage.database import SQLiteDatabase, StorageError

logger = logging.getLogger(__name__)

TABLE: Final = "claude_requests"
KEPT_DAYS: Final = 7
"""Whatever is older is not shown any more. :mod:`cortex.storage.maintenance` has it swept away."""
MOST: Final = 50
"""So many rows at once. An older one goes for a newer one."""
_WEEK_MS: Final = KEPT_DAYS * 86_400_000
_APART_MS: Final = 60_000
"""A clock is set right by less than that all the time."""


class WentStore:
    """One row for each question, also if it was sent twice."""

    def __init__(self, database: SQLiteDatabase, clock: Clock) -> None:
        self._database = database
        self._clock = clock
        self._on_the_way: set[str] = set()
        """Those that this process has sent, and whose end it does not know yet."""

    # -- writing -------------------------------------------------------------

    async def goes(self, name: str, question: Question, micros: int) -> None:
        row = (
            name, self._clock.unix_ms(), question.receiver, question.model, question.words,
            int(question.read), micros,
        )  # fmt: skip
        self._on_the_way.add(name)
        try:
            await self._database.transaction(partial(_add, row), firm=True)
        except BaseException:
            self._on_the_way.discard(name)
            raise

    async def ends(
        self, name: str, came: str, *, answer: str = "", micros: int = 0, at_most: bool = False
    ) -> bool:
        said = "UPDATE claude_requests SET came=?, answer=?, micros=?, at_most=? WHERE name=?"
        row = came, answer, micros, int(at_most), name
        try:
            found = await self._database.transaction(
                lambda connection: connection.execute(said, row).rowcount
            )
        finally:
            if came:
                self._on_the_way.discard(name)
        return found == 1

    async def stays(self, name: str) -> None:
        try:
            await self._database.transaction(lambda connection: remove(connection, "name=?", name))
        finally:
            self._on_the_way.discard(name)

    # -- reading -------------------------------------------------------------

    async def of_the_week(self) -> list[Went]:
        """The latest first."""

        now = self._clock.unix_ms()
        rows = await self._database.read(partial(_since, now - _WEEK_MS))
        if rows and rows[0]["at_unix_ms"] > now + _APART_MS:
            await self._database.transaction(lambda connection: sweep(connection, now))
            rows = await self._database.read(partial(_since, now - _WEEK_MS))
        return [self._went(row) for row in rows]

    def _went(self, row: sqlite3.Row) -> Went:
        question = Question(
            row["receiver"], row["model"], row["words"], read=bool(row["was_read"])
        )
        came = row["came"] or ("" if row["name"] in self._on_the_way else UNKNOWN)
        return Went(
            row["name"], row["at_unix_ms"], question, came, row["answer"], row["micros"],
            at_most=bool(row["at_most"]),
        )  # fmt: skip

    # -- erasing -------------------------------------------------------------

    async def forget(self, before: int | None = None) -> None:
        """All of it, or what went before that moment. Raises if it is still there afterwards.

        What is on its way does not bring its row back: one that is gone cannot be completed. The
        file is written anew at last, because SQLite leaves copies of rows behind where it has
        moved them. On a disk without room for that, something may stay in a corner of it.
        """

        which = ("1",) if before is None else ("at_unix_ms < ?", before)
        await self._database.transaction(lambda connection: remove(connection, *which), firm=True)
        try:
            await self._database.maintenance(lambda connection: connection.execute("VACUUM"))
        except StorageError as error:
            logger.warning("The rows are erased, but the file was not written anew: %s", error)


def remove(connection: sqlite3.Connection, which: str, *values: str | int) -> int:
    """Delete these rows, with zeros over what was in them. The words of a request take whole pages of
    the file, and would stay there until something else needs the room. Returns how many went."""

    connection.execute("PRAGMA secure_delete=ON")
    try:
        gone = connection.execute(f"DELETE FROM {TABLE} WHERE {which}", values)
        return max(0, gone.rowcount)
    finally:
        connection.execute("PRAGMA secure_delete=FAST")


def sweep(connection: sqlite3.Connection, now: int) -> int:
    """Let go of what is older than a week. Returns how many went.

    A row that says it is from tomorrow was written by a clock that was wrong. Nobody can tell when it
    was, so its week begins now, as if it had gone at this moment. Otherwise it would stay until then.
    """

    connection.execute(f"UPDATE {TABLE} SET at_unix_ms=? WHERE at_unix_ms > ?", (now, now + _APART_MS))
    return remove(connection, "at_unix_ms <= ?", now - _WEEK_MS)


def _add(row: tuple[str | int, ...], connection: sqlite3.Connection) -> None:
    connection.execute(
        "INSERT INTO claude_requests(name, at_unix_ms, receiver, model, words, was_read, micros)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        row,
    )
    latest = f"SELECT rowid FROM {TABLE} ORDER BY rowid DESC LIMIT ?"
    remove(connection, f"rowid NOT IN ({latest})", MOST)


def _since(moment: int, connection: sqlite3.Connection) -> list[sqlite3.Row]:
    return connection.execute(
        "SELECT * FROM claude_requests WHERE at_unix_ms > ? ORDER BY at_unix_ms DESC, rowid DESC",
        (moment,),
    ).fetchall()


__all__ = ["KEPT_DAYS", "MOST", "TABLE", "WentStore", "remove", "sweep"]
