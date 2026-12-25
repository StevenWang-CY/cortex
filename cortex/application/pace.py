"""When to look again, so that the Mac wakes up once for everybody who wants to look.

Whoever looks every ten seconds and whoever looks every thirty would soon wake it at moments
of their own. So a pause ends when the clock of the event loop can be divided by it. All who
look every thirty seconds then do so together, and at a moment at which those who look every
ten do so as well.
"""

from __future__ import annotations

import asyncio


def next_look(every: float, now: float) -> float:
    """The next time that can be divided by ``every``. One that is nearer than half of it is
    too near: whoever asks has only just looked."""

    since = now % every
    return now - since + (every if since <= every / 2 else 2 * every)


async def look_again(every: float, news: asyncio.Event | None = None) -> bool:
    """Come back at that time, or as soon as there is ``news``. Says whether there was."""

    return await wait_until(next_look(every, asyncio.get_running_loop().time()), news)


async def wait_until(at: float, news: asyncio.Event | None = None) -> bool:
    """The same at a certain time on the clock of the event loop."""

    try:
        async with asyncio.timeout_at(at):
            await (news or asyncio.Event()).wait()
    except TimeoutError:
        return False
    return True


__all__ = ["look_again", "next_look", "wait_until"]
