"""How often Cortex wakes the Mac up, with everything running and everybody connected.

Nothing is measured here: every timer that fires in a minute of played time is counted.
What each of them costs is another question.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from cortex.tests.support.daemon import Wire, running
from cortex.tests.support.eyes import PlayedEyes
from cortex.tests.support.played import PlayedMac
from cortex.tests.support.played_time import PlayedTime, in_played_time
from cortex.tests.support.programs import Browser, Editor, Tab, Window

pytestmark = pytest.mark.to_the_moment

MINUTE = 60.0
DOCS = Tab(1, "str.split", "https://docs.python.org/3/library/stdtypes.html", "documentation")


def writes(mac: PlayedMac) -> None:
    mac.is_written_on(60)


def has_left(mac: PlayedMac) -> None:
    mac.was_left(20 * MINUTE)


def has_locked_it(mac: PlayedMac) -> None:
    mac.locked = True


@pytest.mark.parametrize(
    ("somebody", "seen", "a_minute"),
    [(writes, False, 10), (writes, True, 15), (has_left, False, 5), (has_locked_it, False, 5)],
)
def test_so_often_the_mac_wakes_up_for_cortex(
    tmp_path: Path, somebody: Callable[[PlayedMac], None], seen: bool, a_minute: int
) -> None:
    """``seen``: the day stands open beside the work, and others may begin to see it too."""

    async def story(time: PlayedTime) -> None:
        mac = PlayedMac(time.clock)
        async with running(tmp_path, clock=time.clock, mac=mac, eyes=PlayedEyes()) as daemon:
            wire = Wire(daemon)
            surfaces = [
                await surface.comes(wire)
                for surface in (Window(), Browser(time.clock, DOCS), Editor(time.clock, "/a.py"))
            ]
            somebody(mac)
            if seen:
                surfaces[0].say("PAGE_WATCH", page="today", on=True)
            await time.passes(2 * MINUTE)
            woke = await time.passes(10 * MINUTE)
            assert len(woke) <= 10 * a_minute, [round(at % MINUTE, 3) for at in woke[:40]]
            for surface in surfaces:
                await surface.goes()

    in_played_time(story)
