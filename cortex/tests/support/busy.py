"""A Mac that has much to do: what a disk, a thread or another Mac has answered comes a little late.

``pytest --busy 25`` holds each such answer back for up to so many milliseconds, by chance, and
``--busy-seed`` chooses the chances. Whatever else is said in that time comes first. So this finds
what goes wrong once in a while on a real Mac: something told during an ``await`` is written over by
what comes back from it, or an answer from before the news is taken for the latest. A test that asks
for one exact moment, or counts how often the Mac wakes up, is marked ``to_the_moment`` and left out.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from typing import Any

from cortex.link.connection import Line
from cortex.storage.database import SQLiteDatabase

Answer = Callable[..., Awaitable[Any]]
held_back = 0
"""So many answers at this moment, for whoever waits until nothing is on its way."""


def begins(most: float, seed: int) -> None:
    """From here on, for as long as this process runs. ``most`` is in seconds."""

    chance = random.Random(seed)

    def late(answer: Answer) -> Answer:
        async def comes(*args: Any, **kwargs: Any) -> Any:
            global held_back
            it = await answer(*args, **kwargs)
            if chance.random() < 0.5:
                held_back += 1
                try:
                    await asyncio.sleep(chance.random() * most)
                finally:
                    held_back -= 1
            return it

        return comes

    for owner, name in ((SQLiteDatabase, "_submit_raw"), (asyncio, "to_thread"), (Line, "hear")):
        setattr(owner, name, late(getattr(owner, name)))


__all__ = ["begins"]
