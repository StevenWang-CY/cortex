"""What two linked Macs promise while something around them goes wrong: the relay, the network, a clock.

Time really passes here, and every byte goes through a network that a test can spoil. What there is of
that in ``tests/link`` and ``tests/simulation`` is wider. It lacks what only these can show: a process
that hangs and holds its sockets open, and letters of which only a part arrives.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from cortex.tests.link.driver import DOOR_KEY, until
from cortex.tests.process.macs import Mac, agree, macs_at_a_relay
from cortex.tests.process.way import Way
from cortex.tests.support.linked import Patient

A_DAY = 24 * 3_600.0


@asynccontextmanager
async def one_at_a_time(macs: Sequence[Mac]) -> AsyncIterator[set[Mac]]:
    """Meanwhile somebody looks again and again whether two of them believe that they may speak. Gives
    those that have been seen to believe it, for who looks at nobody sees no mistake either."""

    seen: set[Mac] = set()

    async def look() -> None:
        while True:
            first = [mac for mac in macs if (await mac.tells())["holds"]]
            if len(first) > 1:
                # They were asked one after the other, and it may have changed hands in between.
                again = [mac for mac in reversed(first) if (await mac.tells())["holds"]]
                assert len(again) < 2, f"{[mac.name for mac in again]} may both speak"
            seen.update(first)
            await asyncio.sleep(0.01)

    async with asyncio.TaskGroup() as tasks:
        looking = tasks.create_task(look())
        yield seen
        looking.cancel()
    assert seen


async def test_a_relay_that_hangs_costs_nothing_but_time_and_reads_nothing(tmp_path: Path) -> None:
    async with macs_at_a_relay(tmp_path, "Mac Studio", "MacBook") as (relay, macs):
        studio, book = macs
        await studio.does(idle=0)
        await studio.comes_to(may=True)
        ways = [mac.way for mac in macs if mac.way is not None]
        visits = [way.visits for way in ways]
        async with one_at_a_time(macs):
            with relay.stands_still():
                await studio.pauses(30)
                await book.names_a_goal("Umbrella")
                await until(lambda: "Paused" in studio.quieted)
                await asyncio.sleep(4)
                assert not book.quieted and (await studio.tells())["goal"] == ""
            began = time.monotonic()
            await until(lambda: "From Mac Studio" in book.quieted, within=5)
            await studio.comes_to(goal="Umbrella", within=5)
        assert time.monotonic() - began < 5
        assert [way.visits for way in ways] == visits, "nobody has dialled anew"

        # Neither on the way nor there can anybody read what it is about.
        await agree(*macs)
        there = b"".join(file.read_bytes() for file in relay.folder.rglob("*") if file.is_file())
        read = there + b"".join(bytes(way.heard) for way in ways)
        assert len(read) > 10_000
        for word in ("Umbrella", "MacBook", "Mac Studio"):
            assert word.encode() not in read
        for mac in macs:
            keys = [key for key in _words((mac.home / "keys").read_text()) if key != DOOR_KEY]
            assert keys and not [key for key in keys if key.encode() in read]


def _words(kept: str) -> list[str]:
    """Every word in there that is long enough for a key."""

    found: list[str] = []

    def look(value: object) -> None:
        if isinstance(value, str) and value[:1] in "{[":
            look(json.loads(value))
        elif isinstance(value, str) and len(value) >= 40:
            found.append(value)
        elif isinstance(value, dict | list):
            for part in value.values() if isinstance(value, dict) else value:
                look(part)

    look(json.loads(kept))
    return found


def _breaks_again_and_again(way: Way) -> None:
    way.breaks_after = 6_000


def _is_slow(way: Way) -> None:
    way.late = 0.25


@pytest.mark.parametrize("spoils", [_breaks_again_and_again, _is_slow])
async def test_whatever_the_network_does_one_speaks_at_a_time_and_in_the_end_all_know_the_same(
    tmp_path: Path, spoils: Callable[[Way], None]
) -> None:
    async with macs_at_a_relay(tmp_path, "Mac Studio", "MacBook") as (relay, macs):
        ways = [mac.way for mac in macs if mac.way is not None]
        for way in ways:
            spoils(way)
            way.breaks()
        end, turn = time.monotonic() + 60, 0
        async with one_at_a_time(macs) as seen:
            while len(seen) < 2 or turn < 3:
                assert time.monotonic() < end, "with this network they never get to speak"
                # They walk from one to the other, and that takes a moment.
                here, there = macs[turn % 2], macs[1 - turn % 2]
                relay.passes(15)
                await there.does(passes=15, idle=15)
                await here.does(passes=15, idle=0)
                await here.names_a_goal(f"Goal {turn}")
                await here.comes_to(goal=f"Goal {turn}")
                with contextlib.suppress(AssertionError):
                    await here.comes_to(holds=True, within=3)
                turn += 1
        for way in ways:
            way.heals()
            way.breaks()
        await agree(*macs)
        for mac in macs:
            await mac.comes_to(goal=f"Goal {turn - 1}")
            await until(lambda mac=mac: mac.page["state"] == "connected")
            assert mac.page["trouble"] is None


async def test_with_a_clock_that_is_a_day_off_pauses_arrive_and_the_rest_waits(tmp_path: Path) -> None:
    async with macs_at_a_relay(tmp_path, "Mac Studio", "MacBook") as (_, (studio, book)):
        for days in (1, -1):
            await _is_set(book, days * A_DAY)
            await until(lambda: book.page["trouble"])
            assert "disagree about the time" in book.page["trouble"]["title"]
            await studio.pauses(30)
            await until(lambda: "From Mac Studio" in book.quieted)
            await book.resumes()
            await until(lambda: not studio.quieted)
            await book.names_a_goal(f"Read {days}")
            await book.comes_to(goal=f"Read {days}")
            assert (await studio.tells())["goal"] != f"Read {days}"
            await _is_set(book, -days * A_DAY)
            await studio.comes_to(goal=f"Read {days}")
            await until(lambda: book.page["trouble"] is None)
        await agree(studio, book)


class _Watchful(Patient):
    looks_around = 0.5


async def test_whoever_sets_the_clock_of_the_relay_holds_up_no_pause_and_frees_no_limit(
    tmp_path: Path,
) -> None:
    """It is the clock of all that wait there. Both Macs say that something is wrong with the time, for
    neither can tell whose clock it is."""

    async with macs_at_a_relay(tmp_path, "Mac Studio", "MacBook", kind=_Watchful) as (relay, macs):
        studio, book = macs
        await studio.does(idle=0)
        for _ in range(2):  # So many are allowed in an hour.
            await studio.comes_to(may=True)
            assert (await studio.does(speaks=True))[0]
        async with one_at_a_time(macs):
            for hours in (3, -3, 24 * 40):
                relay.is_set(hours * 3_600)
                for mac in macs:
                    await until(lambda mac=mac: mac.page["trouble"])
                    assert "disagree about the time" in mac.page["trouble"]["title"]
                await studio.pauses(30)
                await until(lambda: "From Mac Studio" in book.quieted)
                await book.resumes()
                await until(lambda: not studio.quieted)
                await studio.names_a_goal(f"Read {hours}")
                await studio.comes_to(goal=f"Read {hours}")
                await studio.does(idle=20)
                await book.does(idle=0)
                assert (await book.tells())["goal"] != f"Read {hours}", "that waits"
                assert not [mac for mac in macs if (await mac.does(speaks=True))[0]]
                relay.is_set(0)
                await book.comes_to(goal=f"Read {hours}")
                await until(lambda: not any(mac.page["trouble"] for mac in macs))
        await agree(*macs)


async def _is_set(mac: Mac, seconds: float) -> None:
    await mac.does(is_set=seconds)
    await mac.says("MAC_NEWS", what="clock was set")
