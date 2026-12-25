"""When the camera is open while somebody works, and when not. The camera is a stand-in."""

from __future__ import annotations

import asyncio
import random
from collections.abc import AsyncIterator, Coroutine
from datetime import UTC, datetime
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.realtime import CameraAct
from cortex.services.camera import Outline, Seen
from cortex.services.looking import Looking
from cortex.services.watching import Standing, Watching
from cortex.tests.support.eyes import NOT_ALLOWED, PlayedEyes
from cortex.tests.support.programs import Window

TWO = round(datetime(2026, 12, 22, 14, tzinfo=UTC).timestamp() * 1000)


class Somebody:
    """At a Mac with a camera. A look comes every ten seconds, and the camera says something every
    five."""

    def __init__(self) -> None:
        self.clock = FakeClock(wall_unix_ms=TWO, mono_ns=10**15)
        self.eyes = PlayedEyes()
        self.eyes.now = lambda: self.now
        self.wanted, self.plays, self.paused = True, False, False
        self.touches, self.in_view, self.light = True, True, True
        self.looks_away = self.types_at_another = False
        self.touched: float = self.now
        self.heard: list[str] = []
        self.words: list[Seen] = []
        self.notes: list[str] = []
        self.opened: list[float] = []
        """Minutes after two at which it was open, one for every five seconds."""
        self.tasks: set[asyncio.Task[Any]] = set()
        self.looking = Looking(
            self.eyes, self.clock, paused=lambda: self.paused, note=self.notes.append,
            spawn=self.spawn,
        )  # fmt: skip
        self.watching = Watching(
            self.clock, self.looking, wanted=lambda: self.wanted and not self.paused,
            plays=lambda: self.plays, elsewhere=lambda: self.types_at_another,
            idle=lambda: self.now - self.touched,
            saw=lambda: self.heard.append("there"), left=lambda: self.heard.append("away"),
            hears=self.hears, closed=lambda: self.heard.append("closed"),
            note=self.notes.append, spawn=self.spawn,
        )  # fmt: skip

    def spawn(self, work: Coroutine[Any, Any, object], name: str) -> object:
        task = asyncio.create_task(work, name=name)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    def hears(self, seen: Seen) -> bool:
        self.words.append(seen)
        return self.looks_away and not self.touches

    @property
    def now(self) -> float:
        return self.clock.continuous_ns() / 1e9

    @property
    def minutes(self) -> float:
        return (self.clock.unix_ms() - TWO) / 60_000

    async def passes(self, minutes: float) -> None:
        for k in range(round(minutes * 12)):
            self.clock.advance(wall_ms=5_000, monotonic_ns=5 * 10**9)
            if self.touches:
                self.touched = self.now
            if self.eyes.is_open:
                self.opened.append(self.minutes)
                there = (1.0 if self.in_view else 0.0) if self.light else None
                self.eyes.sees(Seen(self.now, 5.0, there))
            if k % 2:
                self.watching.look()
            for _ in range(8):
                await asyncio.sleep(0)

    async def until_seen_to(self) -> None:
        for _ in range(8):
            await asyncio.sleep(0)


@pytest.fixture
async def they() -> AsyncIterator[Somebody]:
    they = Somebody()
    yield they
    they.wanted = False
    they.watching.changed()
    await they.looking.close()
    await they.until_seen_to()
    assert not they.eyes.is_open and not they.tasks


async def test_it_opens_with_the_first_touch_and_stays_open_while_they_are_there(they: Somebody) -> None:
    await they.passes(20)
    assert they.eyes.uses == ["work"] and they.eyes.is_open
    assert they.watching.stands() == Standing(on=True, closed="", since=TWO + 10_000)
    assert len(they.words) == 20 * 12 - 2 and they.heard == ["there"] * len(they.words)
    they.touches = False  # they read for half an hour
    await they.passes(30)
    assert they.eyes.is_open and set(they.heard) == {"there"}


async def test_without_the_switch_and_in_a_pause_it_stays_closed(they: Somebody) -> None:
    they.wanted = False
    await they.passes(5)
    assert not they.eyes.uses and they.watching.stands() == Standing(on=False, closed="off")
    they.wanted = True
    they.watching.changed()  # and nobody has to wait for the next look
    await they.until_seen_to()
    assert they.eyes.is_open
    they.paused = True
    they.looking.pause()
    they.watching.changed()
    await they.until_seen_to()
    assert not they.eyes.is_open
    await they.passes(5)
    assert they.eyes.uses == ["work"]


async def test_whoever_switches_it_off_while_it_is_about_to_open_never_sees_its_light(they: Somebody) -> None:
    they.watching.look()
    they.wanted = False
    they.watching.changed()  # before anything else has had its turn
    await they.until_seen_to()
    assert they.eyes.light is None and not they.eyes.uses
    they.wanted = True
    they.watching.changed()
    await they.until_seen_to()
    assert they.eyes.is_open


async def test_an_empty_chair_is_said_after_three_quarters_of_a_minute_and_then_it_closes(
    they: Somebody,
) -> None:
    await they.passes(10)
    they.touches = they.in_view = False
    they.heard.clear()
    await they.passes(0.7)
    assert not they.heard
    await they.passes(0.3)
    assert they.heard == ["away"] and they.eyes.is_open
    await they.passes(0.8)
    assert not they.eyes.is_open and they.watching.stands().closed == "away"
    await they.passes(30)
    assert they.eyes.uses == ["work"]
    assert they.heard == ["away", "closed"]
    they.touches = they.in_view = True
    await they.passes(0.2)
    assert they.eyes.is_open and they.heard[-1] == "closed"
    await they.passes(0.1)
    assert they.heard[-1] == "there"


async def test_whoever_bends_down_has_not_left(they: Somebody) -> None:
    await they.passes(5)
    they.touches = they.in_view = False
    await they.passes(0.6)
    they.in_view = True
    await they.passes(5)
    assert "away" not in they.heard and they.eyes.uses == ["work"]


async def test_on_the_battery_it_looks_one_minute_in_five_and_they_may_read_meanwhile(
    they: Somebody,
) -> None:
    they.eyes.battery = True
    await they.passes(5)
    they.touches = False
    await they.passes(55)
    share = len(they.opened) / (60 * 12)
    assert 0.19 < share < 0.24 and len(they.eyes.uses) == 12
    gaps = [b - a for a, b in zip(they.opened, they.opened[1:], strict=False) if b - a > 1]
    assert max(gaps) < 4.5  # five minutes without a word, and nobody would count as being there
    assert "away" not in they.heard
    they.eyes.battery = False
    await they.passes(10)
    assert they.eyes.is_open and len(they.eyes.uses) == 13


async def test_diagnostics_hears_of_it_when_it_begins_and_when_it_is_over(they: Somebody) -> None:
    they.eyes.battery = True
    await they.passes(60)
    assert they.notes == ["The camera is open while you work."]
    they.touches = they.in_view = False
    await they.passes(10)
    assert they.notes[0] == "The camera is open while you work."
    assert they.notes[1:] == ["The camera was open for fourteen minutes while you worked."]


async def test_whoever_pulls_the_plug_has_the_light_for_one_minute_in_five_from_then_on(they: Somebody) -> None:
    await they.passes(20)
    they.eyes.battery = True
    they.touches = False
    begun = they.minutes
    await they.passes(60)
    lit = [at for at in they.opened if at > begun]
    assert 0.19 < len(lit) / (60 * 12) < 0.24 and lit[12] - begun > 4, "and it closes within a minute"
    they.eyes.battery = False
    they.touches = True
    await they.passes(6)
    begun = they.minutes
    await they.passes(20)
    assert sum(at > begun for at in they.opened) == 20 * 12 and they.eyes.is_open


async def test_a_plug_that_is_put_in_during_the_minute_leaves_it_open(they: Somebody) -> None:
    they.eyes.battery = True
    await they.passes(5.5)
    assert they.eyes.uses == ["work", "work"] and they.eyes.is_open
    they.eyes.battery = False
    await they.passes(20)
    assert they.eyes.uses == ["work", "work"] and they.eyes.is_open


async def test_whoever_comes_and_goes_on_the_battery_has_the_light_no_more_often(they: Somebody) -> None:
    they.eyes.battery = True
    said = set()
    for _ in range(12):
        they.touches = they.in_view = True
        await they.passes(2)
        said.add(they.watching.stands().closed)
        they.touches = they.in_view = False
        await they.passes(2)
    assert 8 <= len(they.eyes.uses) <= 10 and len(they.opened) <= 10 * 14, "in forty-eight minutes"
    assert said == {"", "rests"}, "and nobody who is there reads that it opens in a moment"


async def test_whoever_is_with_something_else_counts_as_gone_after_five_minutes(they: Somebody) -> None:
    """With a phone, a book, or somebody else. Until then nothing is said of them."""

    await they.passes(10)
    they.touches, they.looks_away = False, True
    they.heard.clear()
    await they.passes(4.8)
    assert they.heard == [] and they.eyes.is_open
    await they.passes(0.4)
    assert they.heard == ["away", "closed"] and not they.eyes.is_open
    assert they.watching.stands().closed == "away"
    await they.passes(20)
    assert they.eyes.uses == ["work"], "a face alone does not open it"
    they.touches = True
    await they.passes(0.3)
    assert they.eyes.is_open and they.heard[-1] == "there"


async def test_a_short_look_at_something_else_changes_nothing(they: Somebody) -> None:
    await they.passes(5)
    they.touches = False
    for _ in range(10):
        they.looks_away = True
        await they.passes(3)
        they.looks_away = False
        await they.passes(0.5)
    assert "away" not in they.heard and they.eyes.uses == ["work"]


async def test_on_the_battery_as_well_it_opens_no_more_for_whoever_is_with_something_else(
    they: Somebody,
) -> None:
    they.eyes.battery = True
    await they.passes(6)
    they.touches, they.looks_away = False, True
    before = len(they.eyes.uses)
    they.heard.clear()
    await they.passes(40)
    assert len(they.eyes.uses) <= before + 1 and not they.eyes.is_open
    assert "there" not in they.heard and they.heard[-2:] == ["away", "closed"]


async def test_whoever_types_at_another_mac_is_there_and_not_here(they: Somebody) -> None:
    """The two stand on one desk, so the camera sees them all the while."""

    await they.passes(10)
    they.touches, they.types_at_another = False, True
    they.heard.clear()
    await they.passes(4.8)
    assert they.heard == []
    await they.passes(20)
    assert they.heard == ["away", "closed"] and not they.eyes.is_open
    they.touches = True  # what the others say of it may come a moment later
    await they.passes(0.3)
    assert they.eyes.is_open and they.heard[-1] == "there"


async def test_on_the_battery_it_says_as_well_that_it_cannot_see_them(they: Somebody) -> None:
    they.eyes.battery, they.in_view = True, False
    await they.passes(20)
    assert they.watching.stands().closed == "rests"
    await they.passes(6)
    assert they.watching.stands().closed == "unseen" and "away" not in they.heard
    opened = len(they.eyes.uses)
    await they.passes(14)
    assert len(they.eyes.uses) == opened, "and it lets them be for a while"
    they.light = False
    await they.passes(30)
    assert they.watching.stands().closed == "dark"


@pytest.mark.parametrize("seed", range(40))
async def test_whatever_they_do_the_light_is_out_when_it_has_to_be(they: Somebody, seed: int) -> None:
    """By chance they come and go, type and read, take their phone, sit down at another Mac, watch a
    film, pull the plug or press Pause."""

    dice, with_us, opened = random.Random(seed), they.now, list[float]()
    acts: dict[str, dict[str, bool]] = {
        "types": {"touches": True, "in_view": True, "looks_away": False, "types_at_another": False},
        "reads": {"touches": False, "looks_away": False}, "phone": {"touches": False, "looks_away": True},
        "another": {"touches": False, "types_at_another": True}, "leaves": {"touches": False, "in_view": False},
        "film": {"plays": True}, "its end": {"plays": False}, "dark": {"light": False}, "day": {"light": True},
        "pause": {"paused": True}, "go on": {"paused": False}, "off": {"wanted": False}, "on": {"wanted": True},
    }  # fmt: skip
    for _ in range(50):
        for name, value in acts[dice.choice([*acts, "types", "reads", "phone", "go on", "on"])].items():
            setattr(they, name, value)
        if dice.random() < 0.15:
            they.eyes.battery, opened = not they.eyes.battery, []
        for _ in range(dice.choice([1, 6, 40, 120])):
            before = len(they.eyes.uses)
            await they.passes(1 / 6)
            opened += [they.now] * (len(they.eyes.uses) - before)
            if they.touches or (they.in_view and they.light and not (they.looks_away or they.types_at_another)):
                with_us = they.now
            if they.eyes.is_open:
                assert they.wanted and not they.paused and not they.plays
                # Or it was opened just now, to see whether they are still there.
                assert not they.light or they.now - with_us < 360 or they.now - opened[-1] < 70
            if they.eyes.battery and len(opened) > 2:
                assert opened[-1] - opened[-2] >= 290 and (not they.eyes.is_open or they.now - opened[-1] <= 80)


async def test_whatever_somebody_asks_for_goes_first(they: Somebody) -> None:
    window = Window()
    await they.passes(3)
    await they.looking.press(window, CameraAct(what="look", on=True))  # type: ignore[arg-type]
    await they.until_seen_to()
    assert they.eyes.uses == ["work", "look"] and they.eyes.is_open
    await they.passes(0)
    they.watching.look()
    await they.until_seen_to()
    assert they.eyes.uses == ["work", "look"]  # and it waits
    they.eyes.finds()
    await they.passes(0.5)
    assert they.eyes.uses == ["work", "look", "work"]
    assert [note for note in they.notes if "while you work" in note] == [they.notes[0]]


async def test_nobody_wants_its_light_beside_a_film(they: Somebody) -> None:
    await they.passes(3)
    they.plays = True
    await they.passes(10)
    assert not they.eyes.is_open and they.watching.stands().closed == "film"
    for _ in range(3):
        they.plays = False
        await they.passes(0.4)
        assert not they.eyes.is_open, "they have only stopped it for a moment"
        they.plays = True
        await they.passes(5)
    they.plays = False
    await they.passes(0.7)
    assert they.eyes.is_open


async def test_whoever_was_not_seen_for_minutes_is_given_a_moment_once_it_opens(they: Somebody) -> None:
    """A film is over, and they reach for their cup just as it opens."""

    await they.passes(5)
    they.plays, they.touches = True, False
    await they.passes(7)
    they.plays = they.in_view = False
    await they.passes(0.8)
    assert they.eyes.is_open and len(they.eyes.uses) == 2
    they.in_view = True
    await they.passes(5)
    assert they.eyes.is_open and len(they.eyes.uses) == 2 and "away" not in they.heard


async def test_after_a_refusal_it_tries_again_after_a_minute_and_says_why(they: Somebody) -> None:
    await they.passes(3)
    they.eyes.is_over("You are on a call.")
    await they.until_seen_to()
    assert they.watching.stands() == Standing(on=True, closed="refused", why="You are on a call.")
    await they.passes(0.8)
    assert they.eyes.uses == ["work"]
    await they.passes(0.5)
    assert they.eyes.uses == ["work", "work"]
    they.eyes.allowed = "refused"
    they.eyes.is_over("The lid was closed.")
    await they.passes(5)
    assert they.watching.stands().why == NOT_ALLOWED and not they.eyes.is_open


@pytest.mark.parametrize("what", ["unseen", "dark"])
async def test_a_camera_that_does_not_see_them_is_closed(they: Somebody, what: str) -> None:
    if what == "dark":
        they.light = False
    they.in_view = False
    await they.passes(15)
    assert they.watching.stands().closed == what and not they.eyes.is_open
    assert len(they.eyes.uses) == 1 and "away" not in they.heard  # they work all the same
    await they.passes(12)
    assert len(they.eyes.uses) == 2
    they.watching.changed()  # another camera was chosen
    they.in_view = they.light = True
    await they.passes(1)
    assert they.eyes.is_open and they.heard[-1] == "there"


async def test_the_points_go_to_whoever_looks_at_them_and_to_nobody_else(they: Somebody) -> None:
    await they.passes(1)
    points: list[Outline] = []
    they.eyes.draws(((1, 2),))
    they.watching.show = points.append
    they.eyes.draws(((3, 4),))
    they.watching.show = None
    they.eyes.draws(((5, 6),))
    assert points == [((3, 4),)]
