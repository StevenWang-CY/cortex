"""Cortex is killed while somebody works, starts again, and they work on as if nothing had been."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

from cortex.application.clock import FakeClock
from cortex.tests.support.daemon import running
from cortex.tests.support.mac import Mac
from cortex.tests.support.played import PlayedMac
from cortex.tests.support.played_time import PlayedTime, in_played_time

MINUTE = 60.0
QUARTER = MINUTE / 4
PERIODS = round(1.3 * 5 * MINUTE / QUARTER)
"""A little more than the time between two moments at which a stay and a session are written."""


def test_a_stay_has_one_session_whenever_cortex_was_killed(tmp_path: Path) -> None:
    async def works(time: PlayedTime) -> list[tuple[Path, int]]:
        """Returns what was on the disk every quarter of a minute, at first and after half an hour,
        and when that was."""

        mac, left = PlayedMac(time.clock), []

        async def types() -> None:
            while True:
                mac.is_typed_on()
                await asyncio.sleep(7)

        typing = asyncio.create_task(types())
        async with running(tmp_path / "storage", clock=time.clock, mac=mac) as daemon:
            began.append(time.clock.unix_ms())
            # Something is written every few minutes. One of them is to be killed just before that.
            await time.passes(12)
            for number in range(2 * PERIODS):
                if number == PERIODS:
                    await time.passes(24 * MINUTE)
                await time.passes(QUARTER)
                there = tmp_path / f"killed {number}"
                # In the thread that writes, so nothing is half written.
                await daemon.home.database.read(
                    lambda _, there=there: shutil.copytree(tmp_path / "storage", there)
                )
                left.append((there, time.clock.unix_ms()))
        typing.cancel()
        return left

    began: list[int] = []
    left = in_played_time(works, within=40)

    async def goes_on(there: Path, at: int) -> tuple[int, int, int]:
        """How many stays and sessions there are then, and how many minutes of them."""

        mac = Mac(there, clock=FakeClock(wall_unix_ms=at + 5_000, mono_ns=10**12))
        await mac.begins()
        await mac.passes(10 * MINUTE)
        mac.parts.sessions.look()
        days = await mac.parts.day.all()
        found = [report for day in days for report in (await mac.parts.sessions.of(day)).reports]
        await mac.ends()
        kept = sum(report.duration_seconds for report in found)
        return sum(len(page.stays) for page in days.values()), len(found), round(kept / MINUTE)

    async def each() -> list[tuple[int, int, int]]:
        return [await goes_on(*one) for one in left]

    came_of_it = asyncio.run(each())
    assert [(stays, sessions) for stays, sessions, _ in came_of_it] == [(1, 1)] * len(left)
    for (_, at), (_, _, minutes) in zip(left[PERIODS:], came_of_it[PERIODS:], strict=True):
        assert abs(minutes - ((at - began[0]) / 60_000 + 10)) <= 1.1, "nothing of it is missing"
