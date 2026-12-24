"""What the link has written down: records under their names, whatever is in them.

Several belong together. They are written all or not at all, because the next start goes on
from exactly what stands here.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Mapping, Sequence
from typing import Any

from cortex.storage.database import SQLiteDatabase


class LinkStore:
    def __init__(self, database: SQLiteDatabase) -> None:
        self._database = database

    async def load(self, *names: str) -> tuple[dict[str, Any], frozenset[str]]:
        """Every record by its name, or those that are asked for, and the names of those that are not
        what was written."""

        return await self._database.read(lambda connection: _read(connection, names))

    async def keep(self, records: Mapping[str, Any], *, firm: bool = False) -> None:
        """Write these, and remove those that are ``None``. ``firm`` is for what must survive a
        power cut in the next moment."""

        if records:
            await self._database.transaction(lambda c: _write(c, records), firm=firm)

    async def begin_anew(self, records: Mapping[str, Any]) -> None:
        """From now on these are all there are."""

        def replace(connection: sqlite3.Connection) -> None:
            connection.execute("DELETE FROM link_kept")
            _write(connection, records)

        await self._database.transaction(replace, firm=True)


def _read(
    connection: sqlite3.Connection, names: Sequence[str]
) -> tuple[dict[str, Any], frozenset[str]]:
    found: dict[str, Any] = {}
    damaged = set()
    these = f"WHERE name IN ({','.join('?' * len(names))}) " if names else ""
    for name, text, digest in connection.execute(
        f"SELECT name, value_json, value_sha256 FROM link_kept {these}ORDER BY name", names
    ):
        if _sha256(text) == digest:
            found[name] = json.loads(text)
        else:
            damaged.add(name)
    return found, frozenset(damaged)


def _write(connection: sqlite3.Connection, records: Mapping[str, Any]) -> None:
    for name, value in records.items():
        if value is None:
            connection.execute("DELETE FROM link_kept WHERE name=?", (name,))
            continue
        text = json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        connection.execute(
            "INSERT INTO link_kept(name, value_json, value_sha256) VALUES (?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET value_json=excluded.value_json, "
            "value_sha256=excluded.value_sha256",
            (name, text, _sha256(text)),
        )


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


__all__ = ["LinkStore"]
