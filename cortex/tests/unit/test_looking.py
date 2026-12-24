"""The camera is open for whoever has asked for it, and for nobody else and no longer."""

from __future__ import annotations

import asyncio
import random
from collections.abc import AsyncIterator, Coroutine
from typing import Any, Literal

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.realtime import Breath, CameraAct, LookView
from cortex.services.camera import Followed, Nothing, Reading, Value
from cortex.services.looking import LOOK_MS, REMEMBERED, Looking
from cortex.tests.support.clients import FakeClient
from cortex.tests.support.eyes import FOUND, NOT_ALLOWED, PlayedEyes

What = Literal["look", "breath"]


class World:
    def __init__(self) -> None:
        self.eyes = PlayedEyes()
        self.clock = FakeClock()
        self.paused = False
        self.notes: list[str] = []
        self.tasks: set[asyncio.Task[Any]] = set()
        self.looking = Looking(
            self.eyes, self.clock, paused=lambda: self.paused, note=self.notes.append,
            spawn=self.spawn,
        )  # fmt: skip
        self.window = FakeClient("window", "desktop")

    def spawn(self, work: Coroutine[Any, Any, object], name: str) -> object:
        task = asyncio.create_task(work, name=name)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    async def wants(self, what: What, window: FakeClient | None = None) -> None:
        await self.looking.press(window or self.window, CameraAct(what=what, on=True))
        await settled()

    async def has_enough_of(self, what: What, window: FakeClient | None = None) -> None:
        await self.looking.press(window or self.window, CameraAct(what=what, on=False))
        await settled()

    def pause(self) -> None:
        self.paused = True
        self.looking.pause()


    def loses(self, window: FakeClient) -> None:
        window.open = False
        self.looking.gone(window)


async def settled() -> None:
    for _ in range(10):
        await asyncio.sleep(0)


def looks(window: FakeClient) -> list[LookView]:
    return [LookView.model_validate(said) for said in window.told("LOOK_VIEW")]


def breaths(window: FakeClient) -> list[Breath]:
    return [Breath.model_validate(said) for said in window.told("BREATH")]


@pytest.fixture
async def world() -> AsyncIterator[World]:
    world = World()
    yield world
    await world.looking.close()
    await settled()
    assert not world.eyes.is_open and not world.tasks


# -- a look -----------------------------------------------------------------


async def test_a_look_says_until_when_it_goes_and_then_what_it_has_found(world: World) -> None:
    await world.wants("look")
    now = world.clock.unix_ms()
    assert looks(world.window) == [LookView(until=now + LOOK_MS)]
    world.clock.advance(wall_ms=61_000)
    world.eyes.finds()
    await settled()
    found = looks(world.window)[-1]
    assert (found.at, found.until, found.refused) == (now + 61_000, None, "")
    assert (found.pulse.value, found.pulse.sure, found.pulse.why) == (71.6, 0.97, "")
    assert (found.breathing.value, found.breathing.sure) == (14.2, 0.8)
    assert not world.eyes.is_open


async def test_what_could_not_be_read_has_a_reason_and_no_number(world: World) -> None:
    await world.wants("look")
    world.eyes.finds(Reading(Nothing("too dark"), Nothing("you moved")))
    await settled()
    found = looks(world.window)[-1]
    assert (found.pulse.value, found.pulse.why, found.breathing.why) == (None, "too dark", "you moved")
    assert found.at is not None, "it was looked"


async def test_as_long_as_macos_asks_nobody_is_told_that_the_camera_is_open(world: World) -> None:
    world.eyes.opens_by_itself = False
    await world.wants("look")
    assert looks(world.window) == []
    world.clock.advance(wall_ms=40_000)
    world.eyes.opens()
    assert looks(world.window) == [LookView(until=world.clock.unix_ms() + LOOK_MS)]


async def test_nobody_else_hears_of_it(world: World) -> None:
    other = FakeClient("other", "desktop")
    await world.wants("look")
    world.eyes.finds()
    await settled()
    assert other.heard == []


async def test_somebody_who_presses_twice_gets_one_look(world: World) -> None:
    await world.wants("look")
    await world.wants("look")
    assert world.eyes.uses == ["look"] and len(looks(world.window)) == 1


async def test_another_look_can_be_had_after_the_first(world: World) -> None:
    for _ in range(2):
        await world.wants("look")
        world.eyes.finds()
        await settled()
    assert world.eyes.uses == ["look", "look"]


@pytest.mark.parametrize("witnessed", [True, False])
async def test_whether_an_earlier_look_bears_this_one_out_is_said(
    world: World, witnessed: bool
) -> None:
    await world.wants("look")
    world.eyes.finds(Reading(Value(70.0, 0.95), Value(14.0, 0.8), witnessed=witnessed))
    await settled()
    assert looks(world.window)[-1].pulse.witnessed is witnessed


async def test_the_camera_is_told_what_the_last_sure_looks_have_found(world: World) -> None:
    rates = (Value(70.0, 0.95), Nothing("you moved"), Value(84.0, 0.95))
    for rate in rates:
        await world.wants("look")
        world.eyes.finds(Reading(rate, Nothing("not sure")))
        await settled()
    await world.wants("look")
    assert world.eyes.earlier == (70.0, 84.0)
    world.eyes.finds()
    await settled()
    for number in range(REMEMBERED):
        await world.wants("look")
        world.eyes.finds(Reading(Value(100.0 + number, 0.95), Nothing("not sure")))
        await settled()
    await world.wants("look")
    assert world.eyes.earlier == tuple(100.0 + number for number in range(REMEMBERED))
    world.eyes.finds()
    await settled()
    world.looking.forget()
    await world.wants("look")
    assert world.eyes.earlier == ()


# -- somebody's own breath ---------------------------------------------------


async def test_a_breath_is_told_as_it_happens(world: World) -> None:
    await world.wants("breath")
    world.eyes.breathes((100.0, -1.0), (100.1, 0.2))
    world.eyes.breathes((100.2, None), pulse=70.0)
    first, second = breaths(world.window)
    assert [(point.at, point.height) for point in first.points] == [(100.0, -1.0), (100.1, 0.2)]
    assert (first.pulse, first.over) == (None, False)
    assert (second.points[0].height, second.pulse) == (None, 70.0)


async def test_the_end_is_told_with_the_pulse_before_and_after(world: World) -> None:
    await world.wants("breath")
    world.eyes.breathes((1.0, 0.0))
    world.eyes.breath = Followed(Value(75.0, 0.95), Value(68.0, 0.95))
    world.eyes.ends()
    await settled()
    last = breaths(world.window)[-1]
    assert (last.over, last.pulse_before, last.pulse_after, last.refused) == (True, 75.0, 68.0, "")


async def test_a_lid_that_is_closed_ends_it_with_a_word(world: World) -> None:
    await world.wants("breath")
    world.eyes.ends("The lid was closed.")
    await settled()
    last = breaths(world.window)[-1]
    assert (last.over, last.refused, last.pulse_before) == (True, "the lid was closed", None)


async def test_whoever_begins_to_breathe_does_not_look_any_more(world: World) -> None:
    await world.wants("look")
    await world.wants("breath")
    assert world.eyes.uses == ["look", "breath"]
    assert looks(world.window)[-1] == LookView(), "the camera is closed, and nothing came of it"
    world.eyes.breathes((1.0, 0.0))
    assert len(breaths(world.window)) == 1


async def test_nobody_who_has_the_camera_is_disturbed_by_another_window(world: World) -> None:
    other = FakeClient("other", "desktop")
    await world.wants("look")
    await world.wants("look", other)
    assert looks(other) == [LookView(refused="Cortex is just looking")]
    await world.wants("breath")
    await world.wants("look", other)
    await world.wants("breath", other)
    assert looks(other)[-1] == LookView(refused="the breathing screen has the camera")
    assert breaths(other) == [Breath(over=True, refused="the breathing screen has the camera")]
    assert world.eyes.uses == ["look", "breath"] and world.eyes.is_open


async def test_a_pause_that_begins_while_one_use_makes_room_for_another_ends_both(
    world: World,
) -> None:
    await world.wants("look")
    world.eyes.releases_after = 0.01
    world.spawn(world.looking.press(world.window, CameraAct(what="breath", on=True)), "on")
    await settled()
    world.pause()
    await asyncio.sleep(0.03)
    assert world.eyes.uses == ["look"] and not world.eyes.is_open
    assert breaths(world.window) == [Breath(over=True, refused="Cortex is paused")]


# -- it closes ---------------------------------------------------------------


@pytest.mark.parametrize("what", ["look", "breath"])
async def test_the_camera_closes_when_somebody_has_had_enough(world: World, what: What) -> None:
    await world.wants(what)
    assert world.eyes.is_open
    await world.has_enough_of(what)
    assert not world.eyes.is_open
    last = (looks if what == "look" else breaths)(world.window)[-1]
    assert last == (LookView() if what == "look" else Breath(over=True)), "nobody has done wrong"


@pytest.mark.parametrize("what", ["look", "breath"])
async def test_it_closes_with_the_window_that_has_asked(world: World, what: What) -> None:
    await world.wants(what)
    world.loses(world.window)
    await settled()
    assert not world.eyes.is_open and not world.eyes.is_at_work


async def test_it_does_not_even_open_for_a_window_that_is_gone(world: World) -> None:
    world.eyes.opens_by_itself = False
    await world.wants("look")
    world.loses(world.window)
    await settled()
    assert not world.eyes.is_at_work, "macOS may still ask, but nobody waits for the answer"


@pytest.mark.parametrize("what", ["look", "breath"])
async def test_what_a_window_asked_for_last_is_heard_only_after_it_has_left(
    world: World, what: What
) -> None:
    world.loses(world.window)
    await world.wants(what)
    assert world.eyes.uses == []


async def test_other_windows_and_other_wishes_do_not_close_it(world: World) -> None:
    other = FakeClient("other", "desktop")
    await world.wants("look")
    await world.has_enough_of("breath")
    await world.has_enough_of("look", other)
    world.loses(other)
    await settled()
    assert world.eyes.is_open


@pytest.mark.parametrize("what", ["look", "breath"])
async def test_a_pause_closes_it_at_once_and_says_why(world: World, what: What) -> None:
    await world.wants(what)
    before = asyncio.get_running_loop().time()
    world.pause()
    while world.eyes.is_open:
        await asyncio.sleep(0)
    assert asyncio.get_running_loop().time() - before < 0.5
    await settled()
    last = (looks if what == "look" else breaths)(world.window)[-1]
    assert last.refused == "Cortex is paused"


@pytest.mark.parametrize("what", ["look", "breath"])
async def test_while_cortex_is_paused_it_is_not_opened(world: World, what: What) -> None:
    world.pause()
    await world.wants(what)
    assert world.eyes.uses == []
    last = (looks if what == "look" else breaths)(world.window)[-1]
    assert last.refused == "Cortex is paused"


async def test_once_cortex_ends_nobody_opens_it_any_more(world: World) -> None:
    await world.looking.close()
    await world.wants("look")
    await world.wants("breath")
    assert world.eyes.uses == []
    assert looks(world.window)[-1].refused == breaths(world.window)[-1].refused == "Cortex has stopped"


async def test_it_is_closed_before_cortex_ends(world: World) -> None:
    await world.wants("look")
    world.eyes.releases_after = 0.05
    await world.looking.close()
    assert not world.eyes.is_open


# -- it is not allowed -------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "why", "by_macos"),
    [
        (NOT_ALLOWED, "macOS doesn’t let Cortex use the camera", True),
        ("You are on a call.", "you are on a call", False),
        ("This Mac is too warm.", "this Mac is too warm", False),
        ("Cortex can’t tell whether it may use the camera.",
         "Cortex can’t tell whether it may use the camera", False),
    ],
)  # fmt: skip
async def test_whoever_is_refused_hears_why_and_whether_it_can_be_changed(
    world: World, said: str, why: str, by_macos: bool
) -> None:
    world.eyes.opens_by_itself = False
    await world.wants("look")
    world.eyes.refuses(said)
    await settled()
    assert looks(world.window) == [LookView(refused=why, by_macos=by_macos)]
    await world.wants("breath")
    world.eyes.refuses(said)
    await settled()
    assert breaths(world.window) == [Breath(over=True, refused=why, by_macos=by_macos)]


# -- what is told about it ----------------------------------------------------


async def test_it_is_noted_how_long_the_camera_was_open_and_why(world: World) -> None:
    await world.wants("look")
    world.eyes.finds()
    await settled()
    await world.wants("breath")
    world.eyes.breathes((1.0, 0.0))
    world.eyes.ends()
    await settled()
    assert world.notes == [
        "The camera was open for one second: somebody asked for a look.",
        "The camera was open for one second: somebody wanted to see their breath.",
    ]


@pytest.mark.parametrize("how", ["has enough", "pause", "goes", "end"])
@pytest.mark.parametrize("what", ["look", "breath"])
async def test_it_is_noted_whoever_ends_it(world: World, what: What, how: str) -> None:
    """For a breath also before there was anything to see of it."""

    await world.wants(what)
    match how:
        case "has enough":
            await world.has_enough_of(what)
        case "pause":
            world.pause()
        case "goes":
            world.loses(world.window)
        case "end":
            await world.looking.close()
    await settled()
    [note] = world.notes
    assert note.startswith("The camera was open for one second: somebody ")


async def test_a_glance_that_has_to_give_way_is_noted_as_well(world: World) -> None:
    world.eyes.somebody = None
    glance = asyncio.create_task(world.looking.is_somebody_there())
    await settled()
    await world.wants("look")
    assert await glance == "cannot tell"
    why = "Cortex wanted to know whether you are there."
    assert world.notes == [f"The camera was open for one second: {why}"]


async def test_whoever_had_enough_before_it_was_open_is_not_told_that_it_is(world: World) -> None:
    """macOS takes one or two seconds to open it, and opens it all the same."""

    world.eyes.opens_by_itself = False
    await world.wants("look")
    light = world.eyes.light
    assert light is not None
    await world.has_enough_of("look")
    light.on()
    light.off(1.2)
    [last] = looks(world.window)
    assert last.until is None and world.notes == [
        "The camera was open for one second: somebody asked for a look."
    ]


async def test_a_camera_that_was_not_opened_is_not_worth_a_word(world: World) -> None:
    world.eyes.opens_by_itself = False
    await world.wants("look")
    world.eyes.refuses("You are on a call.")
    await settled()
    assert world.notes == []


async def test_nothing_that_was_measured_is_noted(world: World) -> None:
    await world.wants("look")
    world.eyes.finds(FOUND)
    await settled()
    assert "71" not in "".join(world.notes) and "14" not in "".join(world.notes)


# -- everything at once -------------------------------------------------------


@pytest.mark.parametrize("seed", range(20))
async def test_whatever_happens_the_camera_is_never_open_for_nobody(seed: int) -> None:
    """Two windows, and everything that can happen to them, in any order."""

    chance, world = random.Random(seed), World()
    windows = [FakeClient("one", "desktop"), FakeClient("two", "desktop")]
    for _ in range(300):
        place = chance.randrange(2)
        window = windows[place]
        what: What = chance.choice(["look", "breath"])
        world.eyes.opens_by_itself = chance.random() < 0.7
        match chance.randrange(9):
            case 0 | 1 | 2:
                world.spawn(world.looking.press(window, CameraAct(what=what, on=True)), "on")
            case 3:
                world.spawn(world.looking.press(window, CameraAct(what=what, on=False)), "off")
            case 4:
                world.loses(window)
                windows[place] = FakeClient(window.id, "desktop")
            case 5:
                world.pause()
            case 6:
                world.paused = False
            case 7 if world.eyes.is_at_work and world.eyes.is_open:
                world.eyes.finds() if world.eyes.uses[-1] == "look" else world.eyes.ends()
            case 8 if world.eyes.is_at_work and not world.eyes.is_open:
                world.eyes.opens()
        if chance.random() < 0.6:
            await settled()
            assert not (world.paused and world.eyes.is_open)
        assert not world.eyes.is_open or any(w.open for w in windows)
    for window in windows:
        world.loses(window)
    await settled()
    assert not world.eyes.is_open and not world.eyes.is_at_work and not world.tasks


# -- a glance ---------------------------------------------------------------


@pytest.mark.parametrize("seen", ["there", "away", "cannot tell"])
async def test_a_glance_says_what_it_has_seen(world: World, seen: Any) -> None:
    world.eyes.somebody = seen
    assert await world.looking.is_somebody_there() == seen
    assert world.window.heard == [], "no window has asked for it"


@pytest.mark.parametrize("why", ["paused", "a look", "ended", "not allowed"])
async def test_nobody_looks_while_the_camera_is_not_to_be_had(world: World, why: str) -> None:
    match why:
        case "paused":
            world.paused = True
        case "a look":
            await world.wants("look")
        case "ended":
            await world.looking.close()
        case "not allowed":
            world.eyes.allowed = "refused"
    before = list(world.eyes.uses)
    assert await world.looking.is_somebody_there() is None
    assert world.eyes.uses == before


@pytest.mark.parametrize("what", ["look", "breath"])
async def test_a_glance_gives_way_to_whoever_asks_for_the_camera(world: World, what: What) -> None:
    world.eyes.somebody = None
    glance = asyncio.create_task(world.looking.is_somebody_there())
    await settled()
    assert world.eyes.uses == ["glance"] and world.eyes.is_open
    await world.wants(what)
    assert await glance == "cannot tell"
    assert world.eyes.uses == ["glance", what] and world.eyes.is_open


async def test_a_pause_and_the_end_close_the_camera_in_a_glance_too(world: World) -> None:
    world.eyes.somebody = None
    glance = asyncio.create_task(world.looking.is_somebody_there())
    await settled()
    world.pause()
    assert await glance == "cannot tell"
    world.paused = False
    glance = asyncio.create_task(world.looking.is_somebody_there())
    await settled()
    await world.looking.close()
    assert await glance == "cannot tell"


async def test_macos_is_to_ask_at_a_moment_that_somebody_has_chosen(world: World) -> None:
    world.eyes.opens_by_itself = False
    asking = asyncio.create_task(world.looking.have_it_allowed())
    await settled()
    assert world.eyes.uses == ["look"] and not world.eyes.is_open, "macOS asks"
    world.eyes.opens()
    await asking
    assert not world.eyes.is_open, "that was all"
    assert world.notes == [
        "The camera was open for one second: macOS has asked whether Cortex may use it."
    ]
    asking = asyncio.create_task(world.looking.have_it_allowed())
    await settled()
    world.eyes.refuses(NOT_ALLOWED)
    await asking
    assert len(world.notes) == 1
