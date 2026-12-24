"""The clock of this Mac is months ahead for a while. Nothing goes because it seems to be old.

After a repair or an empty battery it can be, or when somebody tries something with the date.
"""

from __future__ import annotations

import asyncio
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from cortex.services.runtime_daemon import CortexDaemon
from cortex.tests.support.daemon import Wire, running
from cortex.tests.support.http import asking
from cortex.tests.support.played import PlayedMac
from cortex.tests.support.played_time import PlayedTime, in_played_time
from cortex.tests.support.programs import Editor

HOUR = 3600.0
DAY_MS = 86_400_000
FAR = 200


class Story:
    """Three days of work, and then whatever a test does with the clock."""

    def __init__(self, time: PlayedTime, folder: Path) -> None:
        self.time, self.folder = time, folder
        self.mac = PlayedMac(time.clock)
        self.mac.was_left(HOUR)

    @asynccontextmanager
    async def cortex(self) -> AsyncIterator[CortexDaemon]:
        async with running(self.folder, clock=self.time.clock, mac=self.mac) as daemon:
            yield daemon

    async def three_days(self) -> None:
        async with self.cortex():
            for _ in range(3):
                until = self.time() + 20 * 60
                while self.time() < until:
                    self.mac.is_typed_on()
                    await asyncio.sleep(9)
                await asyncio.sleep(10 * 60)
                self.time.clock.sleep(DAY_MS)

    async def is_left(self, daemon: CortexDaemon) -> tuple[int, int]:
        """So many days with a line, and so many sessions."""

        days = {day: page for day, page in (await daemon.parts.day.all()).items() if page.stays}
        found = [len((await daemon.parts.sessions.of(day)).reports) for day in days]
        return len(days), sum(found)


def test_what_somebody_did_outlives_a_clock_that_is_months_ahead(tmp_path: Path) -> None:
    async def story(time: PlayedTime) -> None:
        here = Story(time, tmp_path)
        await here.three_days()
        time.clock.jump_wall(FAR * DAY_MS)
        async with here.cortex():
            await time.passes(1 * HOUR)
        time.clock.jump_wall(-FAR * DAY_MS)
        async with here.cortex() as daemon:
            await time.passes(1 * HOUR)
            assert await here.is_left(daemon) == (3, 3)

    in_played_time(story, within=40)


def test_the_clock_jumps_while_cortex_runs(tmp_path: Path) -> None:
    async def story(time: PlayedTime) -> None:
        here = Story(time, tmp_path)
        await here.three_days()
        async with here.cortex() as daemon:
            await time.passes(1 * HOUR)
            time.clock.sleep(DAY_MS)  # The daily round is due.
            time.clock.jump_wall(FAR * DAY_MS)
            await time.passes(2 * HOUR)
            time.clock.jump_wall(-FAR * DAY_MS)
            await time.passes(1 * HOUR)
            assert await here.is_left(daemon) == (3, 3)

    in_played_time(story, within=40)


def test_a_program_that_was_away_still_hears_that_it_has_to_forget(tmp_path: Path) -> None:
    async def story(time: PlayedTime) -> None:
        here, editor = Story(time, tmp_path), Editor(time.clock, "/a.py")
        async with here.cortex() as daemon:
            await editor.comes(Wire(daemon))
            await editor.goes()
            async with asking(daemon) as http:
                asked = {"scopes": ["all"], "confirmation": "DELETE CORTEX DATA"}
                assert (await http.post("/storage/delete", json=asked)).status_code == 200
            await time.passes(1 * HOUR)
        time.clock.jump_wall(FAR * DAY_MS)
        async with here.cortex():
            await time.passes(1 * HOUR)
        time.clock.jump_wall(-FAR * DAY_MS)
        async with here.cortex() as daemon:
            await editor.comes(Wire(daemon))
            await editor.hears("FORGET_EVERYTHING")
            await editor.goes()

    in_played_time(story, within=40)


def test_what_is_really_old_goes_once_the_clock_has_stood_there(tmp_path: Path) -> None:
    """For a day in which Cortex runs, or for a start on another day."""

    async def story(time: PlayedTime) -> None:
        here = Story(time, tmp_path / "one")
        await here.three_days()
        time.clock.sleep(FAR * DAY_MS)
        shutil.copytree(tmp_path / "one", tmp_path / "two")
        async with here.cortex() as daemon:
            await time.passes(2 * HOUR)
            assert await here.is_left(daemon) == (3, 3), "nobody is sure yet"
            time.clock.sleep(DAY_MS)
            await time.passes(2 * HOUR)
            assert await here.is_left(daemon) == (0, 0)

        here.folder = tmp_path / "two"
        async with here.cortex() as daemon:
            await time.passes(1 * HOUR)
        async with here.cortex() as daemon:
            await time.passes(1 * HOUR)
            assert await here.is_left(daemon) == (3, 3), "that is the same day"
        time.clock.sleep(DAY_MS)
        async with here.cortex() as daemon:
            await time.passes(1 * HOUR)
            assert await here.is_left(daemon) == (0, 0)

    in_played_time(story, within=50)
