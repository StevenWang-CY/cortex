"""Small records under a name, each of them one row.

With each goes a digest of its text. One that somebody has edited, or that was damaged, is not
believed.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Awaitable, Callable
from typing import Any

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.storage.database import SQLiteDatabase, StorageCorruptionError

LEARNED = "cortex"
"""The namespace for what Cortex has learned of somebody. It goes when they erase that."""
LASTING = "lasting"
"""The namespace for what outlives that: settings, a pause, what was used of the limits, and what
is still to be erased, here and in the programs."""
CONSENT = "consent_ladder_state"
"""The name among what was learned under which stands what is switched off."""
GOALS = "goals"
"""The one under which stand the goals."""
DAYS = "day:"
"""How the names begin under which each day stands."""
SAID, BREAKS, ONWARD, ASKED = "what_was_said", "breaks", "onward", "question"
"""And those for what Cortex has said, which breaks it has offered, where somebody left off, and when
they were asked how it was."""
DIGESTS = "digests"
"""The one under which lies the key for the digests of what somebody was with. Whoever gets
a copy of everything does not get this."""
OLD_STORE = "store.json"
"""The file in which versions up to 0.6 kept such records, in the folder for settings."""


class SQLiteKeyValueStore:
    """The records of one namespace. The others are not seen from here."""

    def __init__(
        self, database: SQLiteDatabase, *, key_prefix: str = LEARNED, clock: Clock = SYSTEM_CLOCK
    ) -> None:
        self._database = database
        self._namespace = key_prefix
        self._clock = clock

    async def get_json(self, key: str) -> dict[str, Any] | None:
        """Raises ``StorageCorruptionError`` if it is not what was written."""

        await self._database.start()
        return await self._database.read(
            lambda connection: read_json(connection, self._namespace, key)
        )

    async def set_json(self, key: str, value: dict[str, Any], *, firm: bool = False) -> None:
        """``firm`` is for what must survive a power cut in the next moment."""

        await self._database.start()
        now = self._clock.unix_ms()
        await self._database.transaction(
            lambda connection: write_json(connection, self._namespace, key, value, now), firm=firm
        )

    def again(self, write: Callable[[], Awaitable[object]], why: Exception) -> None:
        self._database.unwritten.add(write, why)

    async def keys(self, prefix: str = "") -> list[str]:
        """The names in this namespace that begin like this, in order."""

        await self._database.start()
        return await self._database.read(
            lambda connection: [
                str(name)
                for (name,) in connection.execute(
                    "SELECT key FROM key_values WHERE namespace=? AND substr(key, 1, ?)=? "
                    "ORDER BY key",
                    (self._namespace, len(prefix), prefix),
                )
            ]
        )

    async def delete(self, key: str) -> None:
        """Without a word if there is nothing under that name."""

        await self._database.start()
        await self._database.transaction(
            lambda connection: connection.execute(
                "DELETE FROM key_values WHERE namespace=? AND key=?", (self._namespace, key)
            )
        )


class Firmly:
    """The same store for whoever acts on what they have written in the next moment."""

    def __init__(self, store: SQLiteKeyValueStore) -> None:
        self._store = store

    async def get_json(self, key: str) -> dict[str, Any] | None:
        return await self._store.get_json(key)

    async def set_json(self, key: str, value: dict[str, Any]) -> None:
        await self._store.set_json(key, value, firm=True)

    def again(self, write: Callable[[], Awaitable[object]], why: Exception) -> None:
        self._store.again(write, why)


def read_json(connection: sqlite3.Connection, namespace: str, key: str) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT value_json, value_sha256 FROM key_values "
        "WHERE namespace=? AND key=? AND value_kind='json'",
        (namespace, key),
    ).fetchone()
    if row is None:
        return None
    text, digest = map(str, row)
    if _sha256(text) != digest:
        raise StorageCorruptionError(f"{key!r} is not what was written")
    value = json.loads(text)
    if not isinstance(value, dict):
        raise StorageCorruptionError(f"{key!r} is no record")
    return value


def write_json(
    connection: sqlite3.Connection, namespace: str, key: str, value: dict[str, Any], now: int
) -> None:
    text = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    connection.execute(
        "INSERT INTO key_values(namespace, key, value_kind, value_json, value_sha256, "
        "updated_at_unix_ms) VALUES (?, ?, 'json', ?, ?, ?) "
        "ON CONFLICT(namespace, key) DO UPDATE SET value_kind='json', "
        "value_json=excluded.value_json, value_sha256=excluded.value_sha256, "
        "expires_at_unix_ms=NULL, updated_at_unix_ms=excluded.updated_at_unix_ms",
        (namespace, key, text, _sha256(text), now),
    )


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


__all__ = [
    "ASKED", "BREAKS", "CONSENT", "DAYS", "DIGESTS", "GOALS", "LASTING", "LEARNED", "OLD_STORE", "Firmly",
    "SQLiteKeyValueStore", "read_json", "write_json",
]  # fmt: skip
