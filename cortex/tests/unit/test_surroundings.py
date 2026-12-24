"""What the Mac tells of the moment: hands, voice, calls, and who else sees the screen."""

from __future__ import annotations

from math import inf

import pytest

from cortex.application.clock import FakeClock
from cortex.services.context_engine.known import KnownPrograms
from cortex.services.keeping.presence import Presence
from cortex.services.suggesting.gate import AT_WORK
from cortex.services.suggesting.moment import AT_REST
from cortex.services.surroundings import A_CALL, LONG, Surroundings
from cortex.tests.support.played import CHROME, CODE, KEYNOTE, ZOOM, PlayedMac, keys

AN_AGENT = "com.example.agent"
"""A program that nobody knows, to which somebody speaks."""


@pytest.fixture
def mac() -> PlayedMac:
    mac = PlayedMac(FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**12))
    mac.was_left(600)
    return mac


def around(mac: PlayedMac) -> Surroundings:
    return Surroundings(
        mac, mac.clock, KnownPrograms(mac.about), Presence(mac.clock, mac).since_hands
    )


def passes(mac: PlayedMac, room: Surroundings, seconds: float) -> list[bool]:
    """Whether they are on a call, asked at every look."""

    found = []
    for _ in range(round(seconds / 10)):
        mac.wait(10)
        found.append(room.on_a_call())
    return found


# -- hands and the display -----------------------------------------------------


@pytest.mark.parametrize("words", [30, 60, 100])
def test_whoever_types_is_left_alone_and_three_seconds_later_no_more(
    mac: PlayedMac, words: float
) -> None:
    """For ten minutes, with the pauses that hands make. It is asked every second."""

    room, presses = around(mac), keys(words)
    last, following, spoken_to = 0.0, next(presses), 0
    for second in range(1, 601):
        mac.wait(1)
        while following <= second:
            last, following = following, next(presses)
        mac.was_left(second - last)
        spoken_to += room.hands() >= AT_WORK
    assert spoken_to == 0
    mac.is_typed_on()
    mac.wait(2.9)
    assert room.hands() < AT_WORK
    mac.wait(0.2)
    assert room.hands() >= AT_WORK


def test_a_pointer_that_only_moves_keeps_nobody_from_speaking(mac: PlayedMac) -> None:
    room = around(mac)
    mac.was_left(60)
    mac.is_bumped()
    assert room.hands() == 60


def test_nobody_is_at_work_if_nobody_can_tell(mac: PlayedMac) -> None:
    mac.tells = False
    assert around(mac).hands() == inf


def test_slides_are_not_disturbed_and_an_editor_in_full_screen_is_work(mac: PlayedMac) -> None:
    mac.covered = True
    for front, presenting in ((KEYNOTE, True), (CODE, False), (CHROME, False)):
        mac.front = front
        assert around(mac).presenting() is presenting, front
    mac.front, mac.plays = CHROME, True
    assert around(mac).presenting(), "a film"
    mac.front, mac.covered = KEYNOTE, False
    assert not around(mac).presenting()


@pytest.mark.parametrize(("front", "watches"), [
    (CHROME, True), (KEYNOTE, True),
    ("com.cortex.daemon", False), ("com.apple.ScreenSaver.Engine", False),
])
def test_whatever_plays_in_front_of_them_is_watched_but_for_what_is_no_film(
    mac: PlayedMac, front: str, watches: bool
) -> None:
    """Five minutes of breathing are a break, and a screen saver comes when nobody is there."""

    room, mac.front = around(mac), front
    mac.kept_awake = True
    assert not room.plays_for_them(), "a tool that keeps the whole Mac awake"
    mac.plays = True
    assert room.plays_for_them() is watches
    mac.on_a_call = True
    assert not room.plays_for_them(), "a call has a rule of its own"


def test_nobody_else_gets_to_see_a_suggestion(mac: PlayedMac) -> None:
    mac.mirrored = True
    assert around(mac).presenting()


# -- who listens to them ---------------------------------------------------------


@pytest.mark.parametrize(
    "program", [ZOOM, f"{ZOOM}.helper", CHROME, f"{CHROME}.helper", "com.apple.WebKit.GPU"]
)
def test_a_program_for_calls_and_a_browser_are_a_call_at_once(mac: PlayedMac, program: str) -> None:
    room = around(mac)
    assert not (room.on_a_call() or room.watched() or room.listens())
    mac.listening = frozenset({program})
    assert room.on_a_call() and room.watched() and room.listens()


@pytest.mark.parametrize("who", [frozenset({AN_AGENT}), frozenset({""}), None])
def test_what_nobody_knows_is_a_call_only_after_a_minute(
    mac: PlayedMac, who: frozenset[str] | None
) -> None:
    """Somebody speaks to an agent for half a minute, and their goal is not hidden for that. But
    nobody speaks to them meanwhile."""

    room = around(mac)
    for _ in range(3):
        mac.listening = who
        assert room.listens() and not any(passes(mac, room, A_CALL - 20))
        mac.listening = frozenset()
        assert not (room.listens() or any(passes(mac, room, 30)))
    mac.listening = who
    found = passes(mac, room, 2 * A_CALL)
    assert found.index(True) == round(A_CALL / 10) and all(found[round(A_CALL / 10) :])


def test_whoever_has_just_spoken_is_no_freer_than_whoever_has_just_typed(mac: PlayedMac) -> None:
    room = around(mac)
    mac.listening = frozenset({AN_AGENT})
    passes(mac, room, 40)
    mac.listening = frozenset()
    mac.wait(1)
    assert room.hands() == 0
    mac.wait(AT_REST)
    assert room.hands() == AT_REST


@pytest.mark.parametrize(("lasted", "free"), [(LONG - 60, False), (LONG + 60, True)])
def test_the_end_of_a_long_call_is_a_good_moment_and_that_of_a_short_one_is_none(
    mac: PlayedMac, lasted: float, free: bool
) -> None:
    room, mac.on_a_call = around(mac), True
    passes(mac, room, lasted)
    mac.on_a_call = False
    assert (room.hands() >= AT_REST) is free


def test_others_may_see_the_screen_during_a_call_and_on_a_second_display(mac: PlayedMac) -> None:
    mac.mirrored = True
    room = around(mac)
    assert room.watched() and not room.on_a_call()


def test_whoever_only_listens_on_a_call_is_there_until_nobody_can_believe_it(mac: PlayedMac) -> None:
    room = around(mac)
    assert room.is_there(400.0) == 400.0
    mac.on_a_call = True
    assert room.is_there(400.0) == 0.0
    assert room.is_there(None) is None, "the screen is locked"
    assert room.is_there(7_200.0) == 7_200.0, "they have gone, and the call has not"
