"""Which failure it is, found out from errors that macOS and SQLite really raise."""

from __future__ import annotations

import asyncio
import errno
import os
import shutil
import sqlite3
import stat
import sys
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from cortex.apps.desktop_shell.app import trouble
from cortex.apps.desktop_shell.app.engine import Ended, Slow
from cortex.apps.desktop_shell.app.trouble import put_aside, where, which
from cortex.apps.desktop_shell.views.now import Trouble
from cortex.libs.utils.daemon_process import PortTaken
from cortex.storage.database import SQLiteDatabase, StorageError


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Path]:
    """One that was used before."""

    file = tmp_path / "Cortex" / "Data" / "cortex.sqlite3"
    assert opening(file) is None
    yield file
    for folder in (tmp_path / "Cortex", file.parent):
        if folder.exists():
            _lock(folder, False)
            folder.chmod(0o700)


def _lock(folder: Path, locked: bool) -> None:
    """What "Locked" does in the Finder."""

    if sys.platform == "darwin":
        os.chflags(folder, stat.UF_IMMUTABLE if locked else 0)


def opening(file: Path) -> BaseException | None:
    """What it is like to open it at the start of Cortex."""

    async def story() -> None:
        store = SQLiteDatabase(file, busy_timeout_ms=50)
        try:
            await store.start()
        finally:
            await store.close()

    try:
        asyncio.run(story())
    except Exception as error:
        return error
    return None


def found(file: Path) -> Trouble:
    error = opening(file)
    assert error is not None
    return which(error, file)


# -- the folder ---------------------------------------------------------------


on_a_mac = pytest.mark.skipif(sys.platform != "darwin", reason="there it can be locked")


@on_a_mac
def test_a_folder_that_somebody_has_locked(database: Path) -> None:
    _lock(database.parent, True)
    assert found(database) == Trouble("rights", str(database.parent))


def test_a_folder_that_has_lost_its_rights_is_mended(database: Path) -> None:
    """It belongs to this account, so nobody has to be told."""

    database.parent.chmod(0o500)
    assert opening(database) is None


def test_a_folder_that_nobody_may_look_into(database: Path) -> None:
    database.parent.chmod(0)
    assert found(database).kind == "rights"


def test_a_folder_that_cannot_be_made(database: Path) -> None:
    """The very first start of an account that may not write there."""

    shutil.rmtree(database.parent)
    database.parent.parent.chmod(0o500)
    assert found(database) == Trouble("rights", str(database.parent.parent)), "the one that is there"


def test_a_file_that_nobody_may_read(database: Path) -> None:
    database.chmod(0)
    assert found(database).kind == "rights"


def test_the_folder_is_named_as_a_person_writes_it(
    database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(database.parents[2]))
    assert which(PermissionError(errno.EACCES, "Permission denied"), database).what == "~/Cortex/Data"


# -- the disk -----------------------------------------------------------------


def _could_not_be_opened(file: Path) -> BaseException:
    """What SQLite says on a full disk, as on one that it may not use: no more than that."""

    try:
        sqlite3.connect(file.parent / "nowhere" / "cortex.sqlite3")
    except sqlite3.OperationalError as error:
        assert error.sqlite_errorcode == sqlite3.SQLITE_CANTOPEN
        told = StorageError(f"SQLite startup failed: {error}")
        told.__cause__ = error
        return told
    raise AssertionError


@pytest.mark.parametrize("raised", [
    _could_not_be_opened,
    lambda _: OSError(errno.ENOSPC, "No space left on device"),
    lambda _: OSError(errno.EDQUOT, "Disc quota exceeded"),
])  # fmt: skip
def test_a_full_disk(
    database: Path, monkeypatch: pytest.MonkeyPatch, raised: Callable[[Path], BaseException]
) -> None:
    """The real one is in ``cortex/tests/whole``."""

    monkeypatch.setattr(trouble.shutil, "disk_usage", lambda _: SimpleNamespace(free=4096))
    assert which(raised(database), database) == Trouble("full")


def test_a_disk_that_only_can_be_read(database: Path) -> None:
    assert which(OSError(errno.EROFS, "Read-only file system"), database).kind == "rights"


# -- the file -----------------------------------------------------------------


def test_a_file_that_is_no_database(database: Path) -> None:
    database.write_bytes(os.urandom(40_000))
    assert found(database) == Trouble("unreadable")


def test_half_a_database(database: Path) -> None:
    whole = database.read_bytes()
    database.write_bytes(whole[: len(whole) // 2])
    assert found(database).kind == "unreadable"


def test_something_else_where_the_file_should_be(database: Path) -> None:
    database.unlink()
    database.mkdir()
    assert found(database).kind == "unreadable"


def test_a_database_from_a_newer_cortex(database: Path) -> None:
    with sqlite3.connect(database) as newer:
        newer.execute("PRAGMA user_version=99")
    newer.close()
    assert found(database).kind == "newer"


def test_another_program_has_it(database: Path) -> None:
    other = sqlite3.connect(database, isolation_level=None)
    other.execute("BEGIN EXCLUSIVE")
    assert found(database) == Trouble("taken")
    other.close()


# -- the rest -----------------------------------------------------------------


def test_what_is_not_about_the_disk(database: Path) -> None:
    assert which(PortTaken(9472, 4711), database) == Trouble("already")
    assert which(PortTaken(9472, None), database) == Trouble("taken", "port 9472")
    assert which(Slow(), database, log=False) == Trouble("slow", log=False)
    assert which(ImportError("no module named so"), database) == Trouble("unknown")
    assert which(StorageError("something else"), database) == Trouble("unknown")


def test_one_that_had_begun_has_stopped_whatever_it_was(database: Path) -> None:
    for error in (Ended(), OSError(errno.ENOSPC, "No space left on device")):
        assert which(error, database, begun_until="11:31") == Trouble("stopped", "11:31")


def test_what_somebody_sees_in_the_finder(database: Path) -> None:
    assert where("unreadable", database) == database
    assert where("rights", database) == database.parent
    shutil.rmtree(database.parent)
    assert where("rights", database) == where("unreadable", database) == database.parent.parent


# -- to begin with an empty one -------------------------------------------------


def test_the_old_one_stays_under_another_name(database: Path) -> None:
    database.write_bytes(b"nobody can read this")
    unfinished = database.with_name("cortex.sqlite3-journal")
    unfinished.write_bytes(b"nor this")
    new = put_aside(database, datetime(2026, 12, 24, 11, 31, 5))
    assert new.name == "cortex.unreadable.2026-12-24-113105.sqlite3"
    assert new.read_bytes() == b"nobody can read this"
    assert not unfinished.exists() and new.with_name(f"{new.name}-journal").read_bytes() == b"nor this"
    assert opening(database) is None, "and there is an empty one"
