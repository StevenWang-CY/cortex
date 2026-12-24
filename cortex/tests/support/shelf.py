"""A store for the tests of whoever keeps something."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from cortex.storage.database import StorageError

Write = Callable[[], Awaitable[object]]


class Room:
    """Somewhere to write that can be full for a while."""

    def __init__(self) -> None:
        self.broken = False
        """Nothing can be read or written."""
        self.waiting: dict[Write, None] = {}
        """Who could not write, and wants to try again."""

    def again(self, write: Write, why: Exception) -> None:
        self.waiting[write] = None

    async def works_again(self) -> None:
        """There is room, and whoever waited for that tries once more."""

        self.broken, waiting, self.waiting = False, self.waiting, {}
        for write in waiting:
            await write()


class Shelf(Room):
    """Keeps records as the database does, as text, and outlives whoever wrote them."""

    def __init__(self) -> None:
        super().__init__()
        self.written: dict[str, str] = {}

    async def get_json(self, key: str) -> dict[str, Any] | None:
        self._works()
        kept = self.written.get(key)
        return None if kept is None else json.loads(kept)

    async def set_json(self, key: str, value: dict[str, Any]) -> None:
        self._works()
        self.written[key] = json.dumps(value)

    async def keys(self, prefix: str) -> list[str]:
        self._works()
        return sorted(key for key in self.written if key.startswith(prefix))

    async def delete(self, key: str) -> None:
        self._works()
        self.written.pop(key, None)

    def _works(self) -> None:
        if self.broken:
            raise StorageError("the disk is full")
