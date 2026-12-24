"""The disk is full for a while. What somebody chooses then holds, says how long, and is not lost.

Nobody has to press anything again once there is room.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from cortex.services.runtime_daemon import CortexDaemon
from cortex.storage.database import StorageCapacityError
from cortex.storage.unwritten import AGAIN, Unwritten
from cortex.tests.support.daemon import Wire, running
from cortex.tests.support.played import PlayedMac
from cortex.tests.support.played_time import PlayedTime, in_played_time
from cortex.tests.support.programs import Window

MINUTE = 60.0


class Disk:
    """That of this daemon, which can be full."""

    def __init__(self, daemon: CortexDaemon, monkeypatch: pytest.MonkeyPatch) -> None:
        self._database, self._patch = daemon.home.database, monkeypatch
        self._writes = self._database.transaction

    def is_full(self) -> None:
        async def refuses(*_: Any, **__: Any) -> None:
            raise StorageCapacityError("the disk is full")

        self._patch.setattr(self._database, "transaction", refuses)

    def has_room(self) -> None:
        self._patch.setattr(self._database, "transaction", self._writes)


def test_what_is_chosen_while_it_is_full_is_there_after_the_next_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def story(time: PlayedTime) -> None:
        mac, window = PlayedMac(time.clock), Window()
        async with running(tmp_path, clock=time.clock, mac=mac) as daemon:
            await window.comes(Wire(daemon))
            disk = Disk(daemon, monkeypatch)
            disk.is_full()
            window.say("GOAL_SET", title="finish the parser")
            await time.passes(1)
            assert window.day.title == "finish the parser"
            assert window.day.detail == "It holds only until Cortex is started again."
            window.say("SETTINGS_SYNC", change={"suggestions": False})
            window.say("PAUSE_ACT", kind="pause", minutes=600)
            await time.passes(2 * MINUTE)
            assert window.day.quieted.title.endswith(", or until Cortex is started again")
            told = len(window.told("SETTINGS_SYNC"))
            assert "settings" in window.told("SETTINGS_SYNC")[-1]["troubles"]
            await time.passes(5 * MINUTE)
            assert len(window.told("SETTINGS_SYNC")) == told, "it is said once"

            disk.has_room()
            await time.passes(MINUTE)
            assert window.told("SETTINGS_SYNC")[-1]["troubles"] == {}
            assert "until Cortex is started again" not in window.day.quieted.title
            await window.goes()
            # It is killed: nothing of the end is written.
            monkeypatch.setattr(daemon.parts, "write_down", _nothing)
        async with running(tmp_path, clock=time.clock, mac=mac) as daemon:
            await window.comes(Wire(daemon))
            assert daemon.parts.quiet.paused
            assert daemon.parts.goals.title == "finish the parser"
            assert window.told("SETTINGS_SYNC")[-1]["settings"]["suggestions"] is False
            await window.goes()

    in_played_time(story, within=30)


async def _nothing() -> None:
    return None


def test_the_end_is_an_opportunity_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def story(time: PlayedTime) -> None:
        window = Window()
        async with running(tmp_path, clock=time.clock, mac=PlayedMac(time.clock)) as daemon:
            await window.comes(Wire(daemon))
            disk = Disk(daemon, monkeypatch)
            disk.is_full()
            window.say("PAUSE_ACT", kind="pause")
            await time.passes(1)
            disk.has_room()
            await window.goes()
        async with running(tmp_path, clock=time.clock, mac=PlayedMac(time.clock)) as daemon:
            assert daemon.parts.quiet.paused

    in_played_time(story, within=30)


# -- trying again ------------------------------------------------------------


class Writer:
    """Somebody who cannot write for so many times."""

    def __init__(self, unwritten: Unwritten, fails: int) -> None:
        self._unwritten, self._fails = unwritten, fails
        self.tried = 0

    async def write(self) -> None:
        self.tried += 1
        if self.tried <= self._fails:
            self._unwritten.add(self.write, StorageCapacityError("the disk is full"))


def test_everybody_is_asked_again_until_it_works_and_then_nobody_wakes_up(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def story(time: PlayedTime) -> None:
        unwritten, told = Unwritten(), []
        unwritten.changed = lambda: told.append(time())
        running = asyncio.create_task(unwritten.run())
        assert await time.passes(3600) == []
        one, two = Writer(unwritten, 1), Writer(unwritten, 4)
        await one.write()
        await two.write()
        assert len(told) == 1
        await time.passes(6 * AGAIN)
        assert (one.tried, two.tried) == (2, 5)
        assert len(told) == 2, "when it began, and when all of it was written"
        assert caplog.text.count("the disk is full") == 2, "once for each, however often it fails"
        caplog.clear()
        await Writer(unwritten, 1).write()
        await time.passes(2 * AGAIN)
        assert caplog.text.count("the disk is full") == 1, "that is another time"
        assert await time.passes(3600) == []
        running.cancel()

    in_played_time(story)


async def test_one_that_fails_for_another_reason_keeps_nobody_from_it() -> None:
    unwritten = Unwritten()

    async def stumbles() -> None:
        raise RuntimeError("something else")

    good = Writer(unwritten, 1)
    unwritten.add(stumbles, StorageCapacityError("the disk is full"))
    await good.write()
    await unwritten.try_again()
    assert good.tried == 2
