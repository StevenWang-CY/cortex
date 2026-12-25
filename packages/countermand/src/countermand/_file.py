"""One SQLite file that one process has to itself."""

from __future__ import annotations

import os
import sqlite3
import sys
from functools import cache
from threading import RLock
from typing import IO, Any
from weakref import WeakSet

if sys.platform != "win32":
    import fcntl

_STAMP = int.from_bytes(b"cmnd")
"""Tells that a file is a ledger. SQLite has a place for such a number."""
_FORMAT = 1

_SETTINGS = (
    # An answer is given only after it is on the disk itself. macOS needs to be
    # told twice, because its fsync() stops at the drive's own cache.
    "synchronous = EXTRA",
    "fullfsync = ON",
)

_STATEMENT = RLock()
"""Held for one statement at a time. Nobody forks in the middle of one, because the
child would wait for its end for ever."""


class LedgerError(Exception):
    """The ledger cannot do what it was asked."""


class File:
    """The file, open. Threads may share it, and processes may not."""

    def __init__(self, path: str, tables: tuple[str, ...]) -> None:
        _see_to_forks()
        self.path = path
        self._process = os.getpid()
        self._lock = _claim(path)
        try:
            self._db = _open(path, tables)
        except BaseException:
            self._lock.close()
            raise
        with _STATEMENT:
            _FILES.add(self)

    def is_ours(self) -> bool:
        """Not so in a child that was forked after it was opened."""

        return os.getpid() == self._process

    def check(self) -> None:
        if not self.is_ours():
            raise LedgerError(f"{self.path} belongs to the process that opened it. Fork first")

    def run(self, statement: str, **values: str) -> list[Any]:
        """One statement. What it writes is on the disk when this returns."""

        self.check()
        with _STATEMENT:
            try:
                return self._db.execute(statement, values).fetchall()
            except sqlite3.Error as error:
                raise LedgerError(f"{self.path}: {error}") from error

    def close(self) -> None:
        with _STATEMENT:
            self._db.close()
            self._lock.close()


def _claim(path: str) -> IO[str]:
    """Make this the only process that has the file.

    SQLite's own lock would not do. It is gone as soon as this process has read the
    file in any other way, for example to copy it, and a forked child believes that
    it has it too.
    """

    if path in ("", ":memory:"):
        raise LedgerError("a ledger needs a file, or it forgets everything")
    if sys.platform == "win32":
        raise LedgerError("a ledger needs flock(), and Windows does not have it")
    try:
        lock = open(f"{path}.lock", "a")
    except OSError as error:
        raise LedgerError(f"{path} cannot be opened: {error}") from error
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        lock.close()
        why = "is in use. One process at a time" if isinstance(error, BlockingIOError) else error
        raise LedgerError(f"{path} {why}") from error
    return lock


def _open(path: str, tables: tuple[str, ...]) -> sqlite3.Connection:
    try:
        db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        try:
            _recognise(db, path, tables)
        except BaseException:
            db.close()
            raise
    except sqlite3.Error as error:
        raise LedgerError(f"{path} cannot be opened: {error}") from error
    return db


def _recognise(db: sqlite3.Connection, path: str, tables: tuple[str, ...]) -> None:
    """Go on with a ledger, or begin one in an empty file. Nothing else is touched."""

    ask = ("PRAGMA application_id", "PRAGMA user_version", "SELECT count(*) FROM sqlite_master")
    stamp, version, found = (db.execute(question).fetchone()[0] for question in ask)
    if stamp != _STAMP and (stamp or version or found):
        raise LedgerError(f"{path} belongs to another program")
    if stamp == _STAMP and version != _FORMAT:
        raise LedgerError(f"{path} was written by another version of the ledger")
    if db.execute("PRAGMA quick_check(1)").fetchone() != ("ok",):
        # A copy that was cut short would open, and have forgotten the end of it.
        raise LedgerError(f"{path} is damaged")
    for setting in _SETTINGS:
        db.execute(f"PRAGMA {setting}")
    if stamp != _STAMP:
        db.execute("BEGIN EXCLUSIVE")
        for table in tables:
            db.execute(table)
        db.execute(f"PRAGMA application_id = {_STAMP}")
        db.execute(f"PRAGMA user_version = {_FORMAT}")
        db.execute("COMMIT")


# -- forking -----------------------------------------------------------------------

_FILES: WeakSet[File] = WeakSet()


@cache
def _see_to_forks() -> None:
    """Once, and only for a process that opens a ledger. Nothing can take this back."""

    if sys.platform != "win32":
        os.register_at_fork(
            before=_STATEMENT.acquire,
            after_in_parent=_STATEMENT.release,
            after_in_child=_in_the_child,
        )


def _in_the_child() -> None:
    """Let go of the parent's locks, or its files are in use as long as the child lives."""

    for file in _FILES:
        file._lock.close()
    _STATEMENT.release()
