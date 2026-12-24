"""Where something is written down that has to outlive this process."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, Protocol


class Store(Protocol):
    """Whole records, each under a name."""

    async def get_json(self, key: str) -> dict[str, Any] | None: ...

    async def set_json(self, key: str, value: dict[str, Any]) -> None: ...

    def again(self, write: Callable[[], Awaitable[object]], why: Exception) -> None:
        """This could not be written. Have it tried once more when there may be room."""


class Shelf(Store, Protocol):
    """A store that can also say what is in it, and let go of it."""

    async def keys(self, prefix: str) -> list[str]:
        """The names that begin like this, in order."""

    async def delete(self, key: str) -> None:
        """Without a word if there is nothing under that name."""


__all__ = ["Shelf", "Store"]
