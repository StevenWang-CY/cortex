"""Files that somebody has had erased, until they are really gone.

Which ones they are is written down in the transaction that erases the rows. From then on they
count as gone, whether they are or not: nothing is taken over from them, and none of them goes
into a copy. One that cannot be removed, because somebody has locked it or because the power
goes first, is tried again at the next start.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import Iterable, Mapping
from pathlib import Path

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.storage.database import SQLiteDatabase, StorageCorruptionError, StorageError
from cortex.storage.key_value_store import LASTING, read_json, write_json

logger = logging.getLogger(__name__)

_NAME = "files_to_remove"

_Noted = Mapping[str, int]
"""When each of them was written last, by its name. Whatever is written under the same name later
is another file, and stays."""


class Leftovers:
    """``storage_root`` is the folder where everything is stored, and ``settings_root`` the one for
    what was set. It remembers nothing itself: all of it is in one row."""

    def __init__(
        self,
        database: SQLiteDatabase,
        *,
        storage_root: Path,
        settings_root: Path | None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._database = database
        self._folders = {"storage": storage_root} | (
            {"settings": settings_root} if settings_root is not None else {}
        )
        self._clock = clock

    def note(self, connection: sqlite3.Connection, files: Iterable[Path]) -> None:
        """These are to go. Call it in the transaction that erases what is in them."""

        found = {self._name(file): stamp for file in files if (stamp := _stamp(file)) is not None}
        if found:
            self._write(connection, {**_read(connection), **found})

    async def there(self) -> frozenset[Path]:
        """Those that could not be removed so far. Whoever reads such files leaves them out."""

        noted = await self._database.read(_read)
        return frozenset(await asyncio.to_thread(self._still_there, noted) if noted else ())

    async def remove(self) -> tuple[int, int]:
        """Remove them. Returns how many are gone now, and how many are still there."""

        noted = await self._database.read(_read)
        if not noted:
            return 0, 0
        removed, stay = await asyncio.to_thread(self._remove, noted)

        def forget_the_rest(connection: sqlite3.Connection) -> None:
            # Somebody may have had more erased meanwhile.
            now = _read(connection).items()
            self._write(connection, {n: s for n, s in now if n in stay or noted.get(n) != s})

        try:
            await self._database.transaction(forget_the_rest)
        except StorageError as error:
            logger.warning("The files that are gone are looked for once more: %s", error)
        return removed, len(stay)

    # -- in another thread -------------------------------------------------------

    def _remove(self, noted: _Noted) -> tuple[int, set[str]]:
        removed, stay = 0, set()
        for name, stamp in noted.items():
            file = self._file(name)
            if file is None or _stamp(file) != stamp:
                continue
            try:
                file.unlink()
                removed += 1
            except OSError as error:
                stay.add(name)
                logger.warning("%s could not be removed (%s)", file.name, type(error).__name__)
        return removed, stay

    def _still_there(self, noted: _Noted) -> list[Path]:
        files = ((self._file(name), stamp) for name, stamp in noted.items())
        return [file for file, stamp in files if file is not None and _stamp(file) == stamp]

    # -- names -------------------------------------------------------------------

    def _name(self, file: Path) -> str:
        """Without the folder of whoever sits here, which may be another one some day."""

        for folder, path in self._folders.items():
            if file.is_relative_to(path):
                return f"{folder}/{file.relative_to(path)}"
        raise ValueError(f"{file.name} is in no folder of Cortex")

    def _file(self, name: str) -> Path | None:
        folder, _, rest = name.partition("/")
        return self._folders[folder] / rest if folder in self._folders else None

    def _write(self, connection: sqlite3.Connection, noted: _Noted) -> None:
        if noted:
            write_json(connection, LASTING, _NAME, dict(noted), self._clock.unix_ms())
        else:
            connection.execute(
                "DELETE FROM key_values WHERE namespace=? AND key=?", (LASTING, _NAME)
            )


def _read(connection: sqlite3.Connection) -> dict[str, int]:
    try:
        return read_json(connection, LASTING, _NAME) or {}
    except StorageCorruptionError as error:
        logger.warning("Which files are still to go cannot be read: %s", error)
        return {}


def _stamp(file: Path) -> int | None:
    """Of a link that of the link: what it leads to is not ours. ``None`` if there is no file."""

    if not (file.is_symlink() or file.is_file()):
        return None
    try:
        return file.lstat().st_mtime_ns
    except OSError:
        return None


__all__ = ["Leftovers"]
