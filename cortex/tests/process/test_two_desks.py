"""Two Macs and a relay, each a process of its own, from the first code to the last goodbye.

Everything goes the way it goes for a person: the page is pressed over HTTP, and what it shows
comes through the socket. Then each of the three is killed in the middle of it.
"""

from __future__ import annotations

import asyncio
import signal
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from cortex.tests.link.driver import until
from cortex.tests.process.macs import Mac, macs_at_a_relay
from cortex.tests.support.linked import Patient


@pytest.fixture
async def linked(tmp_path: Path) -> AsyncIterator[tuple[Mac, Mac, Patient]]:
    """Linked by a code that was shown on the one, typed in on the other, and a yes."""

    async with macs_at_a_relay(tmp_path, "Mac Studio", "MacBook") as (relay, (studio, book)):
        yield studio, book, relay


async def test_two_macs_are_one_desk(linked: tuple[Mac, Mac, Patient]) -> None:
    studio, book, _ = linked

    # Paused here is paused there, and what was said here is known there.
    await studio.pauses(30)
    await until(lambda: "From Mac Studio" in book.quieted)
    await book.resumes()
    await studio.comes_to(paused=False)
    await book.names_a_goal("Write the thesis")
    await studio.comes_to(goal="Write the thesis")

    # Only the one they are at says anything, also if both would like to in the same moment.
    await studio.does(idle=12)
    await studio.comes_to(may=True)
    said = await asyncio.gather(*(mac.does(speaks=True) for mac in (studio, book)))
    assert said == [[True, ""], [False, "elsewhere"]]
    await book.does(idle=0)
    await book.comes_to(holds=True)
    await asyncio.gather(studio.does(passes=61), book.does(passes=61))
    await book.comes_to(may=True)
    said = await asyncio.gather(*(mac.does(speaks=True) for mac in (studio, book)))
    assert said == [[False, "elsewhere"], [True, ""]]
    # Two in an hour were allowed, on both of them together.
    assert (await book.does(speaks=True))[1] == "enough"
    await studio.comes_to(marks=2)

    # Whoever quits has a last word, and hands the right to speak over at once.
    await studio.does(idle=11)
    await book.names_a_goal("Sleep on it")
    assert await book.ends() == 0
    await studio.comes_to(within=10, holds=True, goal="Sleep on it")
    # They come back to it, and it gets the right back, for they were at the other one before that.
    await book.begins()
    await book.does(idle=0)
    await book.comes_to(holds=True)

    # The lid is closed for longer than the right to speak lasts, and nobody has said so.
    await book.does(sleeps=100)
    assert (await book.does(speaks=True))[0] is False
    await book.says("MAC_NEWS", what="is awake")
    await book.comes_to(connected=True)
    await until(lambda: book.told.get("MAC_NEWS") == {"what": "is awake"})

    await studio.presses("unlink", mac=studio.page["macs"][1]["id"])
    await until(lambda: book.page["trouble"] and book.page["trouble"]["title"] == "This Mac was unlinked.")
    await until(lambda: len(studio.page["macs"]) == 1)
    assert await asyncio.gather(studio.ends(), book.ends()) == [0, 0]
    assert [(mac.home / "keys").read_text() for mac in (studio, book)] == ["{}", "{}"]


async def test_each_of_the_three_is_killed_and_nothing_is_lost(
    linked: tuple[Mac, Mac, Patient],
) -> None:
    studio, book, relay = linked

    # The relay, while both have something to say.
    relay.end(signal.SIGKILL)
    await studio.names_a_goal("Write the thesis")
    await until(lambda: studio.page["state"] == "apart")
    assert (await studio.comes_to(goal="Write the thesis"))["unsent"] > 0
    # The one with something to tell, and it still knows it afterwards.
    studio.is_killed()
    await asyncio.gather(relay.start(), studio.begins())
    await book.comes_to(goal="Write the thesis")
    await studio.comes_to(connected=True, unsent=0)

    # The one that may speak just now. Its right to that outlives it, so nobody else has it.
    await studio.does(idle=0)
    await studio.comes_to(may=True)
    assert await studio.does(speaks=True) == [True, ""]
    studio.is_killed()
    await book.does(idle=40)
    assert (await book.does(speaks=True))[0] is False
    await book.pauses(30)
    await book.comes_to(paused=True, unsent=0)
    await studio.begins()
    await studio.comes_to(paused=True)
    assert (await studio.tells())["marks"] == 1, "what it had said counts"

    # And both at once, with the relay.
    studio.is_killed()
    book.is_killed()
    relay.end(signal.SIGKILL)
    await asyncio.gather(relay.start(), studio.begins(), book.begins())
    for mac in (studio, book):
        await mac.comes_to(connected=True, paused=True, goal="Write the thesis", unsent=0, marks=1)
