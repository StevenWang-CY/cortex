"""One thing that is written down as a whole, by the only one who owns it."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from cortex.libs.ports.store import Store
from cortex.storage.database import StorageError

logger = logging.getLogger(__name__)


class Record:
    """What an owner knows, on the disk.

    The owner is asked what to write when it is the turn of this write. So whatever is
    changed twice in a row ends up as it was changed last, in whatever order the writes
    began.
    """

    def __init__(self, store: Store, key: str, content: Callable[[], dict[str, Any]]) -> None:
        self._store = store
        self._key = key
        self._content = content
        self._turn = asyncio.Lock()
        self.written = True
        """Whether the disk has it as it is now. If not, it holds until Cortex is started again."""

    @property
    def under_way(self) -> bool:
        """Somebody writes it at this moment, or erases it."""

        return self._turn.locked()

    async def read(self) -> dict[str, Any]:
        """What was written last. Nothing if there is nothing, or if it is damaged."""

        try:
            return await self._store.get_json(self._key) or {}
        except StorageError as error:
            logger.warning("What was kept as %r cannot be read: %s", self._key, error)
            return {}

    async def write(self) -> bool:
        """Write down how it is now. Says whether that worked. If not, it is tried again by itself
        until it does."""

        async with self._turn:
            try:
                await self._store.set_json(self._key, self._content())
            except StorageError as error:
                self.written = False
                self._store.again(self.write, error)
            else:
                self.written = True
            return self.written

    async def surely(self) -> None:
        """The same for whoever cannot go on without. Raises if it is not on the disk."""

        if not await self.write():
            raise StorageError(f"what is kept as {self._key!r} is not on the disk as it is now")

    @asynccontextmanager
    async def held(self) -> AsyncIterator[None]:
        """Write nothing while somebody erases it. The owner forgets in here what was in it, or the
        next write would bring it back."""

        async with self._turn:
            yield


__all__ = ["Record"]
