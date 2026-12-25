"""What the four verbs do with the camera, by the numbers that ship: how long the light is on,
what is looked at and how often, and when it is enough. Time goes on with the pictures."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest

from cortex.services.camera import (
    Camera,
    Followed,
    Moment,
    Nothing,
    Outline,
    Reading,
    Refused,
    Seen,
    Value,
)
from cortex.services.camera import camera as camera_module
from cortex.services.camera.boxes import Box
from cortex.services.camera.session import Patience
from cortex.tests.unit.camera.double import (
    PACE,
    FakeFacts,
    FakeHardware,
    Person,
    Played,
    Scene,
    SkinFinder,
    Studio,
    somebody,
)
from cortex.tests.unit.camera.signals import alive

WATCHFUL = Patience(look=0.002)
"""As it ships, but the camera is looked after as often as a clock needs that goes so fast."""
ON_THE_WAY = 3.0
"""Seconds. A real camera sends fifteen pictures in each. This one sends them as fast as they are
worked on, so if the Mac has much to do, so many come while it is being told that it is enough."""


def played(
    show: Callable[[float, int], tuple[np.ndarray, np.ndarray]],
    *,
    facts: FakeFacts | None = None,
    finder: Callable[[], SkinFinder] = lambda: SkinFinder(tremble=0.3),
    scene: Scene | None = None,
) -> tuple[Camera, FakeHardware, Played]:
    clock = Played()
    mac = FakeHardware(scene or Scene(), picture=clock.pictures(show), finder=finder)
    return Camera(facts or FakeFacts(), clock, hardware=mac, patience=WATCHFUL), mac, clock


def lit(mac: FakeHardware) -> float:
    """For how many seconds the light was on the last time."""

    device = mac.devices[-1]
    assert not device.light
    return device.went - device.came


# -- there ----------------------------------------------------------------------------


async def test_somebody_behind_their_hand_for_a_moment_is_there() -> None:
    owner, _, _ = played(Studio(Person(here=lambda t: t > 0.21)).picture)
    assert await owner.there() == "there"


@pytest.mark.parametrize(
    ("light", "said", "looks"),
    [(1.0, "away", 3), (0.3, "cannot tell", None), (0.1, "cannot tell", 0)],
)
async def test_in_half_the_light_nobody_can_say_that_a_chair_is_empty(
    light: float, said: str, looks: int | None
) -> None:
    """And in a black picture nobody is even looked for."""

    finder = SkinFinder()
    owner, _, clock = played(
        somebody(Person(here=lambda t: False, light=lambda t: light)), finder=lambda: finder
    )
    glance = asyncio.create_task(owner.there())
    while not glance.done():
        await asyncio.sleep(0.01)
    assert glance.result() == said
    assert finder.asked > 3 if looks is None else finder.asked == looks


@pytest.mark.parametrize(("width", "said"), [(54.0, "away"), (68.0, "there")])
async def test_a_face_across_the_room_does_not_sit_at_this_mac(width: float, said: str) -> None:
    owner, _, _ = played(somebody(Person(width=width)))
    assert await owner.there() == said


@pytest.mark.parametrize("what", ["the lid", "a pause", "a fault"])
async def test_if_something_comes_in_between_nobody_can_tell(what: str) -> None:
    class Faulty(SkinFinder):
        def find(self, *planes: Any) -> list[Box]:
            if what == "a fault":
                raise MemoryError
            facts.is_paused = what == "a pause"
            return []

    facts = FakeFacts()
    scene = Scene(frames=2, then="lid") if what == "the lid" else Scene()
    owner, mac, _ = played(alive(light=lambda t: 0.3), facts=facts, finder=Faulty, scene=scene)
    assert await owner.there() == "cannot tell"
    assert lit(mac) < 1 + ON_THE_WAY


# -- look -----------------------------------------------------------------------------


async def test_a_look_takes_a_minute_and_three_seconds() -> None:
    owner, mac, _ = played(alive())
    said = await owner.look()
    assert isinstance(said.rate, Value) and said.rate.value == pytest.approx(66, abs=2)
    assert isinstance(said.breathing, Value) and said.breathing.value == pytest.approx(15, abs=0.5)
    assert 62 < lit(mac) < 64 + ON_THE_WAY


async def test_who_looks_at_the_other_display_for_a_moment_is_read_all_the_same() -> None:
    owner, mac, _ = played(alive(here=lambda t: not 30 <= t < 32))
    said = await owner.look()
    assert isinstance(said.rate, Value) and said.rate.value == pytest.approx(66, abs=2)
    assert 64 < lit(mac) < 67 + ON_THE_WAY


async def test_who_looks_away_again_and_again_is_not_looked_at_for_longer_than_a_look() -> None:
    """It has eight seconds more than a minute, for what comes in between."""

    owner, mac, _ = played(alive(here=lambda t: t % 12 < 8))
    assert isinstance((await owner.look()).rate, Value)
    assert 67 < lit(mac) < 68.5 + ON_THE_WAY


async def test_when_no_more_can_come_of_it_the_light_goes_out() -> None:
    """Somebody leaves after half of it, and what is left of the time is not enough."""

    for back in (37.0, 1e9):
        owner, mac, _ = played(alive(here=lambda t, back=back: not 30 <= t < back))
        assert (await owner.look()).rate == Nothing("too short")
        assert lit(mac) < 36 + ON_THE_WAY


async def test_a_look_at_nobody_is_over_after_ten_seconds() -> None:
    owner, mac, _ = played(somebody(Person(here=lambda t: False)))
    assert await owner.look() == Reading(Nothing("no face"), Nothing("no face"))
    assert 11 < lit(mac) < 13 + ON_THE_WAY


async def test_who_was_there_for_the_smaller_part_has_not_been_there() -> None:
    owner, _, _ = played(alive(here=lambda t: t < 6))
    assert (await owner.look()).rate == Nothing("no face")


# -- follow ----------------------------------------------------------------------------


async def test_following_ends_after_six_minutes() -> None:
    told: list[Moment] = []
    show = somebody()

    def later(t: float, k: int) -> tuple[np.ndarray, np.ndarray]:
        if k in (45, 90):  # most of the time goes by at once
            clock.advance(monotonic_ns=170 * 10**9)
        return show(t, k)

    owner, mac, clock = played(later)
    said = await owner.follow(told.append)
    assert said == Followed(Nothing("not sure"), Nothing("not sure"), ended="")
    assert 359 < lit(mac) < 360.5 + ON_THE_WAY


async def test_the_heart_of_who_breathes_slowly_is_read_at_its_mean() -> None:
    """Their shoulders are not in the picture, so only the breathing screen knows that they do.
    Read as usual, such a heart seems to beat ten times more often, and surely so."""

    low = alive(rate=64.0, swing=14.0, breath=10.0, where=lambda t: (320.0, 340.0), width=200.0)
    owner, _, _ = played(low, scene=Scene(frames=int(125 * PACE), then="lid"))
    said = await owner.follow(lambda _: None)
    assert isinstance(said.before, Value) and isinstance(said.after, Value)
    assert said.before.value == pytest.approx(64, abs=4) == said.after.value


async def test_a_pulse_is_read_every_ten_seconds() -> None:
    told: list[tuple[float, Value]] = []
    now = [0.0]

    def listen(moment: Moment) -> None:
        now[0] = moment.points[-1].at if moment.points else now[0]
        if moment.pulse is not None and (not told or told[-1][1] != moment.pulse):
            told.append((now[0], moment.pulse))

    owner, _, _ = played(alive(), scene=Scene(frames=int(125 * PACE), then="lid"))
    await owner.follow(listen)
    assert len(told) >= 3
    assert np.diff([at for at, _ in told]).min() > 9.5


# -- watch -----------------------------------------------------------------------------


async def watched(
    seconds: float, show: Callable[[float, int], tuple[np.ndarray, np.ndarray]], **more: Any
) -> tuple[list[Seen], FakeHardware]:
    """What is told of somebody who works for so long, until they close the lid."""

    told: list[Seen] = []
    owner, mac, _ = played(show, scene=Scene(frames=int(seconds * PACE), then="lid"), **more)
    assert await owner.watch(told.append) == "The lid was closed."
    assert not mac.light
    return told, mac


async def test_of_somebody_at_work_there_is_a_word_every_five_seconds() -> None:
    # The last comes four seconds before the lid. On a slow Mac some pictures wait to be worked on then.
    told, _ = await watched(96, alive())
    assert len(told) == 18
    assert [seen.seconds for seen in told[1:]] == pytest.approx([5.0] * 17, abs=0.6)
    assert np.diff([seen.at for seen in told]) == pytest.approx([5.0] * 17, abs=0.6)
    assert min(seen.there or 0.0 for seen in told) > 0.9 and not any(seen.crowded for seen in told)


async def test_the_pulse_of_the_last_minute_is_among_it_every_ten_seconds() -> None:
    told, _ = await watched(92, alive())
    pulses = [(k, seen.pulse) for k, seen in enumerate(told) if seen.pulse is not None]
    assert 4 <= len(pulses) <= 6 and pulses[0][0] >= 7  # not before there are forty seconds
    assert np.diff([k for k, _ in pulses]).min() >= 2
    assert all(pulse.value == pytest.approx(66, abs=3) for _, pulse in pulses)
    breaths = [seen.breathing.value for seen in told if seen.breathing is not None]
    assert breaths and breaths == pytest.approx([15.0] * len(breaths), abs=0.7)


async def test_it_is_told_which_way_somebody_looks() -> None:
    ahead, _ = await watched(14, somebody())
    aside, _ = await watched(14, somebody(), finder=lambda: SkinFinder(turned=(0.09, 0.0)))
    below, _ = await watched(14, somebody(), finder=lambda: SkinFinder(turned=(0.0, 0.07)))
    ways = [told[-1].way for told in (ahead, aside, below)]
    assert None not in ways
    (x, y), (x_aside, y_aside), (x_below, y_below) = [way for way in ways if way is not None]
    assert abs(x) < 0.02 and x_aside - x == pytest.approx(0.2, abs=0.02)
    assert y_below - y == pytest.approx(0.07 * 1.375 / 0.45, abs=0.03)
    assert y_aside == pytest.approx(y, abs=0.02) and x_below == pytest.approx(x, abs=0.02)


async def test_an_empty_chair_is_looked_at_once_a_second_and_who_comes_back_is_seen_at_once() -> None:
    finders: list[SkinFinder] = []

    def finder() -> SkinFinder:
        finders.append(SkinFinder(tremble=0.3))
        return finders[-1]

    away, _ = await watched(62, Studio(Person(here=lambda t: False)).picture, finder=finder)
    assert {seen.there for seen in away} == {0.0} and {seen.way for seen in away} == {None}
    assert finders[-1].asked < 10 * 4 + 50 * 1.2 + 4
    back, _ = await watched(62, Studio(Person(here=lambda t: t > 41)).picture, finder=finder)
    ends = np.array([seen.at - back[0].at + back[0].seconds + 2 for seen in back])
    there = np.array([seen.there for seen in back])
    assert there[ends < 40].max() == 0 and there[ends > 47.5].min() > 0.9
    assert there[(ends > 42) & (ends < 47.5)].max() > 0  # and nobody waits until it is surely so


async def test_whom_of_two_to_look_at_nobody_can_say_but_there_is_somebody() -> None:
    class Two(SkinFinder):
        def find(self, *planes: Any) -> list[Box]:
            return [box for box in super().find(*planes) for _ in range(2)]

    told, _ = await watched(20, somebody(), finder=Two)
    assert all(seen.crowded and seen.there == 1.0 for seen in told)
    assert all(seen.way is None and seen.pulse is None for seen in told)


async def test_in_the_dark_nobody_can_say_that_the_chair_is_empty() -> None:
    empty = Person(here=lambda t: False, light=lambda t: 0.3)
    told, _ = await watched(20, somebody(empty))
    assert {seen.there for seen in told} == {None}


async def test_the_points_of_a_face_are_shown_only_to_somebody_who_looks_at_them() -> None:
    owner, _, _ = played(alive(), scene=Scene(frames=int(20 * PACE), then="lid"))
    points: list[Outline] = []
    looks = [False]

    def tell(seen: Seen) -> None:
        assert bool(points) is looks[0]
        looks[0] = True

    await owner.watch(tell, show=points.append, shown=lambda: looks[0])
    assert 6 * 5 < len(points) < 6 * 14 and {len(face) for face in points} == {76}
    assert all(0 <= x < 640 and 0 <= y < 480 for face in points for x, y in face)


async def test_it_is_over_when_its_time_is_and_that_needs_no_reason() -> None:
    owner, mac, _ = played(somebody())
    assert await owner.watch(lambda _: None, 30) == ""
    assert 29 < lit(mac) < 31 + ON_THE_WAY


@pytest.mark.parametrize(("fact", "value", "why"), [
    ("saving", True, "Low Power Mode is on."),
    ("left", 0.25, "The battery is low."),
    ("calling", True, "You are on a call."),
    ("said", "not asked", "You haven’t allowed Cortex to use the camera."),
])
async def test_what_nobody_has_just_asked_for_is_not_worth_everything(
    fact: str, value: Any, why: str
) -> None:
    facts = FakeFacts()
    setattr(facts, fact, value)
    owner, mac, _ = played(somebody(), facts=facts)
    with pytest.raises(Refused, match=why):
        await owner.watch(lambda _: None)
    assert not mac.devices


async def test_it_ends_with_the_reason_that_comes_in_between() -> None:
    facts = FakeFacts()

    def tell(_: Seen) -> None:
        facts.saving = True

    owner, mac, _ = played(somebody(), facts=facts)
    assert await owner.watch(tell) == "Low Power Mode is on."
    assert lit(mac) < 9 + ON_THE_WAY


# -- as long as it is open -----------------------------------------------------------------


async def test_what_speaks_against_it_is_asked_every_second() -> None:
    class Counting(FakeFacts):
        asked = 0

        def paused(self) -> bool:
            Counting.asked += 1
            return False

    owner, mac, _ = played(alive(), facts=Counting())
    await owner.look(20)
    assert lit(mac) - 3 <= Counting.asked <= lit(mac) + 3


async def test_a_camera_that_another_program_uses_is_not_taken_for_our_own_for_long() -> None:
    facts = FakeFacts()
    owner, mac, clock = played(somebody(), facts=facts)
    assert await owner.there() == "there"
    facts.used = True
    clock.advance(monotonic_ns=2 * 10**9)
    assert await owner.there() == "there"  # macOS still says it of the glance before
    clock.advance(monotonic_ns=4 * 10**9)
    with pytest.raises(Refused, match="Another program is using the camera."):
        await owner.there()
    assert len(mac.devices) == 2


async def test_macos_lets_the_program_be_awake_as_long_as_it_works(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    held: list[str] = []

    class Awake:
        def __enter__(self) -> None:
            held.append("held")

        def __exit__(self, *_: object) -> None:
            held.pop()

    monkeypatch.setattr(camera_module, "awake", Awake)
    seen: list[bool] = []

    class Finder(SkinFinder):
        def find(self, *planes: Any) -> list[Box]:
            seen.append(bool(held))
            return super().find(*planes)

    owner, _, _ = played(alive(), finder=Finder, scene=Scene(frames=90, then="lid"))
    for wish in (
        owner.there(), owner.look(3), owner.follow(lambda _: None), owner.watch(lambda _: None),
    ):
        await wish
    # That the lid is closed is said at once, and not only when the last picture has been looked at.
    for _ in range(500):
        if held:
            await asyncio.sleep(0.01)
    assert len(seen) >= 3 and all(seen) and not held
