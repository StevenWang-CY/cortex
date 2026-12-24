"""Which failure it is that keeps Cortex from being there. No Qt, and no words: what is said about
each, and what helps, stands in ``views/now.py``.

An error does not always know that itself. If SQLite cannot open its file, the disk may be full,
the folder may not be used, or it is something else. So the disk is asked.
"""

from __future__ import annotations

import errno
import logging
import os
import shutil
import sqlite3
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Final

from cortex.apps.desktop_shell.app.engine import Slow
from cortex.apps.desktop_shell.views.now import Kind, Trouble
from cortex.libs.utils.daemon_process import PortTaken
from cortex.storage.database import (
    StorageBusyError,
    StorageCapacityError,
    StorageCorruptionError,
    StorageError,
    StorageNewerError,
    StorageReadOnlyError,
)

logger = logging.getLogger(__name__)

_NO_ROOM: Final = frozenset({errno.ENOSPC, errno.EDQUOT})
_NO_RIGHTS: Final = frozenset({errno.EACCES, errno.EPERM, errno.EROFS})
_A_START: Final = 1 << 20
"""Bytes. With less room than this SQLite cannot even begin a change."""
_KINDS: Final[tuple[tuple[type[BaseException], Kind], ...]] = (
    (StorageNewerError, "newer"),
    (StorageCorruptionError, "unreadable"),
    (StorageCapacityError, "full"),
    (StorageReadOnlyError, "rights"),
    (StorageBusyError, "taken"),
)


def which(error: BaseException, database: Path, *, begun_until: str = "", log: bool = True) -> Trouble:
    """``begun_until`` is the time on the clock now, if it had begun: whatever ends it, it writes
    the day down first. ``log`` says whether there is one that somebody could read."""

    if begun_until:
        return Trouble("stopped", begun_until, log)
    if isinstance(error, Slow):
        return Trouble("slow", log=log)
    if isinstance(error, PortTaken):
        return Trouble("already", log=log) if error.cortex else Trouble("taken", f"port {error.port}", log)
    kind = _kind_of(error, database)
    return Trouble(kind, _as_written(where(kind, database)) if kind == "rights" else "", log)


def _kind_of(error: BaseException, database: Path) -> Kind:
    about_the_disk = False
    for one in _with_its_causes(error):
        number = getattr(one, "errno", None)
        if number in _NO_ROOM:
            return "full"
        if number in _NO_RIGHTS:
            return "rights"
        for made, kind in _KINDS:
            if isinstance(one, made):
                return kind
        about_the_disk |= isinstance(one, OSError | StorageError | sqlite3.Error)
    return (_ask_the_disk(database) if about_the_disk else None) or "unknown"


def _with_its_causes(error: BaseException) -> Iterator[BaseException]:
    one: BaseException | None = error
    while one is not None:
        yield one
        one = one.__cause__ or one.__context__


def _ask_the_disk(database: Path) -> Kind | None:
    """What is wrong with the place where the database is, or should be."""

    there = _nearest(database.parent)
    try:
        room = shutil.disk_usage(there).free
    except OSError:
        return "rights"
    if room < _A_START:
        return "full"
    if not os.access(there, os.R_OK | os.W_OK | os.X_OK):
        return "rights"
    if os.path.lexists(database):
        if not os.path.isfile(database):
            return "unreadable"
        if not os.access(database, os.R_OK | os.W_OK):
            return "rights"
    return None


def _nearest(folder: Path) -> Path:
    """This folder, or if nobody can see it the one in which it should be."""

    return next((one for one in (folder, *folder.parents) if os.path.isdir(one)), folder)


def _as_written(folder: Path) -> str:
    try:
        return f"~/{folder.relative_to(Path.home())}"
    except ValueError:
        return str(folder)


# -- what helps --------------------------------------------------------------


def where(kind: Kind, database: Path) -> Path:
    """What somebody wants to see in the Finder then: the folder without rights, or the file."""

    return _nearest(database.parent) if kind == "rights" or not os.path.lexists(database) else database


def put_aside(database: Path, now: datetime) -> Path:
    """Give a database that nobody can read another name, so that Cortex begins with an empty one.
    It lies with the copies of earlier ones then, and goes when somebody has everything erased."""

    aside = database.parent / "migration-backups"
    aside.mkdir(mode=0o700, exist_ok=True)
    new = aside / f"{database.stem}.unreadable.{now:%Y-%m-%d-%H%M%S}{database.suffix}"
    database.rename(new)
    # What SQLite had not finished belongs to that file. The next one would take it for its own.
    for rest in ("-journal", "-wal", "-shm"):
        with_it = database.with_name(database.name + rest)
        if with_it.exists():
            with_it.rename(new.with_name(new.name + rest))
    logger.info("The database was put aside, as %s", new.name)
    return new


__all__ = ["put_aside", "where", "which"]
