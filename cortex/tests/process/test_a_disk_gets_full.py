"""A disk that gets full while Cortex runs. The daemon and the disk are real, the browser is played."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest

from cortex.tests.link.driver import until
from cortex.tests.process.macs import Mac
from cortex.tests.process.programs import FarBrowser
from cortex.tests.support.programs import Tab
from cortex.tests.support.small_disk import fill, only_on_a_mac, small_disk

pytestmark = only_on_a_mac

LETTER, PAGE = "https://letter.test/", "https://docs.test/one"
MINUTE = 60_000
SLOW = 120.0
"""Seconds. Whatever Cortex says there it has forced onto the disk before, and that is a file on another
one. An Intel Mac of GitHub's took half a minute only to make it, for what takes a second here."""


@pytest.fixture
def disk(tmp_path: Path) -> Iterator[Path]:
    with small_disk(tmp_path) as at:
        yield at


async def test_what_somebody_says_holds_and_a_change_waits_for_room(disk: Path) -> None:
    mac = Mac(disk, "Mac")
    try:
        await mac.begins()
        await mac.does(idle=5)
        browser = await FarBrowser(mac, Tab(1, "A letter", LETTER)).comes()
        await mac.does(works=12)
        assert await mac.does(offers=PAGE) is None
        await until(lambda: mac.card["phase"] == "proposed", within=SLOW)
        await mac.answers("do")
        await until(lambda: mac.card["phase"] == "done", within=SLOW)

        # There it takes longer than Cortex waits for a sign of life from whoever is connected.
        ballast = await asyncio.to_thread(fill, disk)
        await mac.answers("undo")
        await until(lambda: "Look whether the disk is full." in mac.card["text"], within=SLOW)
        assert mac.card["main"]["act"] == "undo" and browser.addresses == [LETTER, PAGE]
        await mac.names_a_goal("Write the thesis")
        await mac.comes_to(goal="Write the thesis", within=SLOW)
        await mac.does(works=12)
        await mac.pauses(60)
        await until(lambda: "or until Cortex is started again" in mac.quieted, within=SLOW)

        ballast.unlink()
        await mac.answers("undo")
        await until(lambda: browser.addresses == [LETTER], within=SLOW)
        await until(lambda: "Paused" in mac.quieted and "started again" not in mac.quieted, within=SLOW)
        mac.is_killed()
        await mac.begins()
        there = await mac.tells()
        assert (there["paused"], there["goal"]) == (True, "Write the thesis")
        days = (await mac.does(knows=None))["days"].values()
        assert sum(end - start for day in days for start, end in day["stays"]) > 23.5 * MINUTE
    finally:
        mac.is_killed()
