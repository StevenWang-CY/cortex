"""When it is worth a glance whether somebody is there, and what follows from it."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Coroutine
from datetime import UTC, datetime
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.services.camera.cameras import Found
from cortex.services.following import Glances
from cortex.services.looking import Looking
from cortex.tests.support.eyes import NOT_ALLOWED, PlayedEyes

TWO = round(datetime(2026, 12, 22, 14, tzinfo=UTC).timestamp() * 1000)


class Reader:
    """Somebody whose hands are still. A look comes every ten seconds."""

    def __init__(self) -> None:
        self.clock = FakeClock(wall_unix_ms=TWO, mono_ns=10**15)
        self.eyes = PlayedEyes()
        self.wanted, self.worth, self.plays, self.paused = True, True, False, False
        self.watches = False
        """What plays is in front of them."""
        self.chosen = ""
        self.morning = TWO - 10 * 3_600_000
        """When their day began."""
        self.heard: list[str] = []
        self.notes: list[str] = []
        self.tasks: set[asyncio.Task[Any]] = set()
        self.touched = self.now
        looking = Looking(
            self.eyes, self.clock, paused=lambda: self.paused, note=self.notes.append,
            spawn=self.spawn,
        )  # fmt: skip
        self.glances = Glances(
            self.clock, looking, began=lambda: self.morning, wanted=lambda: self.wanted,
            chosen=lambda: self.chosen, worth_it=lambda: self.worth, plays=lambda: self.plays,
            watches=lambda: self.watches,
            is_there=lambda: self.heard.append("there"),
            has_left=lambda: self.heard.append("away"), spawn=self.spawn,
        )  # fmt: skip

    def spawn(self, work: Coroutine[Any, Any, object], name: str) -> object:
        task = asyncio.create_task(work, name=name)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    @property
    def now(self) -> float:
        return self.clock.continuous_ns() / 1e9

    def touches(self) -> None:
        self.touched = self.now

    async def is_still(self, minutes: float) -> None:
        for _ in range(round(minutes * 6)):
            self.clock.advance(wall_ms=10_000, monotonic_ns=10 * 10**9)
            self.glances.watch(self.now - self.touched)
            self.glances.look(self.now - self.touched)
            while self.tasks:
                await asyncio.gather(*self.tasks)

    @property
    def idle(self) -> float | None:
        return self.glances.idle(self.now - self.touched)


async def test_what_the_camera_sees_while_it_is_open_counts_like_a_glance(reader: Reader) -> None:
    reader.wanted = False
    await reader.is_still(4)
    reader.glances.saw()
    assert reader.idle == 0 and reader.heard == ["there"]
    await reader.is_still(1)
    assert reader.idle == 60
    reader.glances.saw_nobody(reader.now - reader.touched)
    assert reader.idle is None and reader.heard == ["there", "away"]
    reader.glances.saw()  # they are back, and have touched nothing yet
    assert reader.idle == 0
    assert not reader.eyes.uses


@pytest.fixture
async def reader() -> AsyncIterator[Reader]:
    reader = Reader()
    yield reader
    assert not reader.eyes.is_open and not reader.tasks


async def test_there_is_a_glance_before_nobody_would_be_there_and_not_sooner(
    reader: Reader,
) -> None:
    """Whoever reads a page for two minutes has no light in their face: until the fifth minute nothing
    depends on it."""

    await reader.is_still(4.5)
    assert reader.eyes.uses == []
    await reader.is_still(0.2)
    assert reader.heard == ["there"]
    await reader.is_still(4.5)
    assert reader.heard == ["there"]
    await reader.is_still(0.2)
    assert reader.heard == ["there"] * 2, "before the next five minutes are over"
    await reader.is_still(54)
    assert reader.heard == ["there"] * 2, "twice an hour is enough"
    await reader.is_still(3)
    assert reader.heard == ["there"] * 3


@pytest.mark.parametrize("why", ["not wanted", "nothing depends on it", "a film", "paused"])
async def test_the_camera_stays_closed(reader: Reader, why: str) -> None:
    match why:
        case "not wanted":
            reader.wanted = False
        case "nothing depends on it":
            reader.worth = False
        case "a film":
            reader.plays = True
        case "paused":
            reader.paused = True
    await reader.is_still(30)
    assert (reader.eyes.uses, reader.heard, reader.notes) == ([], [], [])


async def test_whoever_works_is_never_looked_at(reader: Reader) -> None:
    for _ in range(60):
        reader.touches()
        await reader.is_still(4.5)
    assert reader.eyes.uses == []


async def test_who_was_seen_is_there_and_who_was_not_is_gone_until_the_next_touch(
    reader: Reader,
) -> None:
    await reader.is_still(6)
    assert reader.idle == 80, "seconds since the glance"
    reader.eyes.somebody = "away"
    await reader.is_still(4)
    assert (reader.heard, reader.idle) == (["there", "away"], None)
    await reader.is_still(60)
    assert reader.heard == ["there", "away"], "nobody looks at an empty chair again"
    reader.touches()
    assert reader.idle == 0
    await reader.is_still(0.5)
    assert reader.idle == 30


async def test_whoever_watches_something_is_there_for_half_an_hour(reader: Reader) -> None:
    """It takes no light, and nobody has to have switched anything on. The other Macs hear nothing of
    it: a film goes on by itself."""

    reader.wanted, reader.plays, reader.watches = False, True, True
    for minutes in range(1, 32):
        await reader.is_still(1)
        assert reader.idle is not None and reader.idle < 300, minutes
        assert reader.glances.only_watches(minutes * 60) is (minutes >= 5), "a break takes as long"
        assert reader.glances.for_the_others(minutes * 60) == minutes * 60
    await reader.is_still(9)
    assert reader.idle is not None and reader.idle > 600, "nobody has switched it off"
    assert not reader.glances.only_watches(40 * 60)
    reader.touches()
    await reader.is_still(6)
    assert reader.idle is not None and reader.idle < 300, "somebody is back"
    assert reader.eyes.uses == [] and reader.heard == []


async def test_for_the_other_macs_a_face_is_worth_a_touch_of_half_a_minute_ago(reader: Reader) -> None:
    """Whoever types at the Mac beside this one is before this camera as well, and is there."""

    await reader.is_still(6)
    assert reader.idle == 80, "seconds since the glance"
    assert reader.glances.for_the_others(6 * 60) == 80 + 30
    reader.glances.saw()
    assert (reader.idle, reader.glances.for_the_others(6 * 60)) == (0, 30)
    reader.touches()
    assert reader.glances.for_the_others(0) == 0, "a touch is one"
    reader.glances.saw_nobody(0)
    assert reader.glances.for_the_others(0) is None


async def test_a_film_that_was_there_before_the_last_touch_is_over(reader: Reader) -> None:
    reader.wanted, reader.watches = False, True
    await reader.is_still(4.5)
    reader.watches = False
    reader.touches()
    await reader.is_still(5)
    assert not reader.glances.only_watches(5 * 60)
    assert reader.idle == 300


async def test_after_a_film_the_camera_has_time(reader: Reader) -> None:
    """They were there when it was last looked at, and that is good for five minutes."""

    reader.plays = reader.watches = True
    await reader.is_still(8.5)
    reader.plays = reader.watches = False
    await reader.is_still(4)
    assert reader.eyes.uses == []
    await reader.is_still(0.4)
    assert reader.heard == ["there"]


async def test_if_it_cannot_tell_nobody_asks_again_right_away(reader: Reader) -> None:
    reader.eyes.somebody = "cannot tell"
    await reader.is_still(10)
    assert (len(reader.eyes.uses), reader.heard) == (2, [])
    assert len(reader.notes) == 2, "nothing came of it, and the light was on all the same"
    assert reader.idle == 600 and reader.glances.told().times == 2
    await reader.is_still(50)
    assert len(reader.eyes.uses) == 2, "twice an hour is enough, also in a dark room"


async def test_a_camera_that_stays_closed_does_not_count(reader: Reader) -> None:
    reader.eyes.allowed = "refused"
    await reader.is_still(20)
    assert reader.glances.told().times == 0 and reader.heard == []


async def test_the_page_says_how_often_it_has_looked_today(reader: Reader) -> None:
    await reader.is_still(10)
    told = reader.glances.told()
    assert (told.on, told.times, told.last) == (True, 2, TWO + 560_000)
    assert reader.notes == [
        "The camera was open for one second, to see whether you were there."
    ] * 2  # fmt: skip
    reader.morning = reader.clock.unix_ms() + 1
    assert (reader.glances.told().times, reader.glances.told().last) == (0, None)


async def test_once_everything_is_erased_nobody_reads_how_often_it_has_looked(
    reader: Reader,
) -> None:
    await reader.is_still(10)
    reader.glances.forget()
    assert (reader.glances.told().times, reader.glances.told().last) == (0, None)
    reader.touches()
    await reader.is_still(10)
    assert len(reader.eyes.uses) == 2, "and it may not look more often because of that"


async def test_it_knows_which_cameras_there_are_and_what_macos_allows(reader: Reader) -> None:
    assert reader.glances.told().cameras is None, "nobody has asked yet"
    desk = Found("desk", "Studio Display Camera", False)
    reader.eyes.known.append(desk)
    reader.eyes.allowed = "refused"
    await reader.glances.look_up()
    told = reader.glances.told()
    assert (told.asked, told.allowed, told.used) == (True, False, "built-in")
    assert told.cameras == [("built-in", "MacBook Pro Camera"), ("desk", "Studio Display Camera")]
    reader.chosen = "desk"
    assert reader.glances.told().used == "desk"
    reader.eyes.known.remove(desk)
    await reader.glances.look_up()
    assert reader.glances.told().used == "built-in", "the other one was left at the desk"


async def test_a_mac_without_a_camera_of_its_own_uses_none_until_somebody_chooses(
    reader: Reader,
) -> None:
    reader.eyes.known[:] = [Found("desk", "Studio Display Camera", False)]
    await reader.glances.look_up()
    assert (reader.glances.told().used, reader.glances.told().cameras) == (
        "", [("desk", "Studio Display Camera")]
    )  # fmt: skip
    reader.chosen = "desk"
    assert reader.glances.told().used == "desk"
    reader.eyes.known.clear()
    await reader.glances.look_up()
    assert (reader.glances.told().used, reader.glances.told().cameras) == ("", [])


@pytest.mark.parametrize("allows", [True, False])
async def test_macos_asks_when_it_is_switched_on_and_not_later(
    reader: Reader, allows: bool
) -> None:
    reader.eyes.allowed, reader.eyes.opens_by_itself = "not asked", False
    switching = asyncio.create_task(reader.glances.switched_on())
    while not reader.eyes.is_at_work:
        await asyncio.sleep(0)
    if allows:
        reader.eyes.allowed = "granted"
        reader.eyes.opens()
    else:
        reader.eyes.allowed = "refused"
        reader.eyes.refuses(NOT_ALLOWED)
    await switching
    assert (reader.glances.told().allowed, len(reader.notes)) == (allows, int(allows))
    reader.eyes.uses.clear()
    await reader.glances.switched_on()
    assert reader.eyes.uses == [], "it has asked, and once is enough"
