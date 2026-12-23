"""Whether somebody may be spoken to now, and why not."""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.config.settings import InterventionConfig
from cortex.libs.ports.estimate import Reading
from cortex.libs.ports.spending import Spent, Verdict
from cortex.services.keeping.presence import Presence
from cortex.services.suggesting.gate import Gate, MacSurroundings
from cortex.tests.support.played import CHROME, CODE, KEYNOTE, PlayedMac, keys


class Room:
    """What goes on around somebody."""

    def __init__(self) -> None:
        self.calls = self.presents = self.types = False
        self.asked: list[str] = []

    def on_a_call(self) -> bool:
        self.asked.append("a call")
        return self.calls

    def presenting(self) -> bool:
        self.asked.append("what covers the display")
        return self.presents

    def at_work(self) -> bool:
        return self.types


class Limit:
    """Allows so many, and counts what was taken."""

    def __init__(self) -> None:
        self.left = 100
        self.why = "enough"
        self.kinds: list[str] = []
        self.meanwhile = lambda: None

    def may_speak(self) -> Verdict:
        return Verdict(True) if self.left > 0 else Verdict(False, self.why)

    async def speak(self, kind: str) -> Verdict:
        self.meanwhile()
        if self.left < 1:
            return Verdict(False, self.why)
        self.left -= 1
        self.kinds.append(kind)
        return Verdict(True)

    async def reserve(self, micros: int) -> bool:
        raise AssertionError("speaking costs nothing")

    async def settle(self, reserved: int, micros: int) -> None:
        raise AssertionError("speaking costs nothing")

    def spent(self) -> Spent:
        return Spent(0, None)


class Moment:
    """A gate that is open, and everything that can close it."""

    def __init__(self) -> None:
        self.clock = FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**12)
        self.settings = InterventionConfig()
        self.quiet = SimpleNamespace(on=False)
        self.limit = Limit()
        self.room = Room()
        self.reading: Reading | None = None
        self.gate = Gate(
            self.clock, self.settings, quiet=self.quiet, spending=self.limit,
            estimate=self, surroundings=self.room,
        )  # fmt: skip

    def now(self) -> Reading | None:
        return self.reading

    def wait(self, seconds: float) -> None:
        self.clock.advance(wall_ms=int(seconds * 1000), monotonic_ns=int(seconds * 1e9))


@pytest.fixture
def moment() -> Moment:
    return Moment()


async def test_nothing_speaks_against_it_at_first(moment: Moment) -> None:
    assert moment.gate.closed() is None
    assert moment.gate.closed(asked_for=True) is None
    assert await moment.gate.speak("error") is None


async def test_quiet_closes_it_for_everything(moment: Moment) -> None:
    moment.quiet.on = True
    for asked_for in (False, True):
        assert moment.gate.closed(asked_for=asked_for) == "it is to be quiet"
        assert await moment.gate.speak("error", asked_for=asked_for) == "it is to be quiet"
    assert moment.limit.kinds == []


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ("types", "their hands are at work"),
        ("calls", "they are on a call"),
        ("presents", "others see the display, or another program covers it"),
    ],
)
def test_what_goes_on_around_them_closes_it_for_everything(
    moment: Moment, change: str, why: str
) -> None:
    setattr(moment.room, change, True)
    assert moment.gate.closed() == why
    assert moment.gate.closed(asked_for=True) == why


# -- how it goes ------------------------------------------------------------


@dataclass
class How:
    deep: bool
    hard: bool


@pytest.mark.parametrize(
    ("reading", "alone"),
    [
        (How(deep=True, hard=False), True),
        (How(deep=True, hard=True), False),  # help is welcome
        (How(deep=False, hard=False), False),
        (None, False),  # nobody can tell
    ],
)
def test_whoever_is_deep_in_their_work_is_left_alone(
    moment: Moment, reading: Reading | None, alone: bool
) -> None:
    moment.reading = reading
    assert moment.gate.closed() == ("they are deep in their work" if alone else None)
    assert moment.gate.closed(asked_for=True) is None, "they asked to be told of a break"


# -- how often --------------------------------------------------------------


async def test_after_something_was_said_there_is_silence_for_a_while(moment: Moment) -> None:
    assert await moment.gate.speak("error") is None
    moment.wait(599)
    assert moment.gate.closed() == "something was said a moment ago"
    moment.wait(1)
    assert moment.gate.closed() is None
    moment.settings.cooldown_seconds = 900
    assert moment.gate.closed() == "something was said a moment ago"


async def test_only_so_often_in_any_hour(moment: Moment) -> None:
    moment.limit.left = 1
    assert await moment.gate.speak("error") is None
    moment.wait(600)
    assert moment.gate.closed() == "enough was said in the last hour"
    assert await moment.gate.speak("error") == "enough was said in the last hour"
    assert moment.limit.kinds == ["error"]


async def test_a_break_that_is_due_waits_for_no_limit_and_uses_none_up(moment: Moment) -> None:
    """Somebody has asked to be told of it. A suggestion keeps its distance to it all the same."""

    moment.limit.left = 1
    assert await moment.gate.speak("error") is None
    assert moment.gate.closed(asked_for=True) is None
    moment.wait(600)
    assert await moment.gate.speak("break", asked_for=True) is None
    assert moment.limit.kinds == ["error"]
    moment.limit.left = 1
    assert moment.gate.closed() == "something was said a moment ago"


def test_asking_whether_it_is_closed_takes_nothing(moment: Moment) -> None:
    for _ in range(5):
        moment.gate.closed()
    assert moment.limit.left == 100


async def test_a_refusal_in_the_last_moment_holds(moment: Moment) -> None:
    """Another Mac may have spoken since, or a pause was pressed while it was written down."""

    def another_mac_speaks() -> None:
        moment.limit.left, moment.limit.why = 0, "elsewhere"

    moment.limit.meanwhile = another_mac_speaks
    assert await moment.gate.speak("error") == "elsewhere"
    moment.limit.left = 100
    moment.limit.meanwhile = lambda: setattr(moment.quiet, "on", True)
    assert await moment.gate.speak("error") == "it is to be quiet"


async def test_the_dear_questions_come_last(moment: Moment) -> None:
    """While something waits to be said it is asked every second."""

    moment.room.types = True
    moment.gate.closed()
    moment.room.types, moment.limit.left = False, 0
    moment.gate.closed()
    assert moment.room.asked == []


# -- what the Mac tells -----------------------------------------------------


@pytest.fixture
def mac() -> PlayedMac:
    return PlayedMac(FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**12))


def surroundings(mac: PlayedMac) -> MacSurroundings:
    return MacSurroundings(mac, Presence(mac.clock, mac).since_hands)


@pytest.mark.parametrize("words", [30, 60, 100])
def test_whoever_types_is_left_alone_and_three_seconds_later_no_more(
    mac: PlayedMac, words: float
) -> None:
    """For ten minutes, with the pauses that hands make. It is asked every second."""

    room, presses = surroundings(mac), keys(words)
    last, following, spoken_to = 0.0, next(presses), 0
    for second in range(1, 601):
        mac.wait(1)
        while following <= second:
            last, following = following, next(presses)
        mac.was_left(second - last)
        spoken_to += not room.at_work()
    assert spoken_to == 0
    mac.is_typed_on()
    mac.wait(2.9)
    assert room.at_work()
    mac.wait(0.2)
    assert not room.at_work()


def test_a_pointer_that_only_moves_keeps_nobody_from_speaking(mac: PlayedMac) -> None:
    room = surroundings(mac)
    mac.was_left(60)
    mac.is_bumped()
    assert not room.at_work()


def test_nobody_is_at_work_if_nobody_can_tell(mac: PlayedMac) -> None:
    mac.tells = False
    assert not surroundings(mac).at_work()


def test_slides_are_not_disturbed_and_an_editor_in_full_screen_is_work(mac: PlayedMac) -> None:
    mac.covered = True
    for front, presenting in ((KEYNOTE, True), (CODE, False), (CHROME, False)):
        mac.front = front
        assert surroundings(mac).presenting() is presenting, front
    mac.front, mac.covered = KEYNOTE, False
    assert not surroundings(mac).presenting()


def test_nobody_else_gets_to_see_a_suggestion(mac: PlayedMac) -> None:
    mac.mirrored = True
    assert surroundings(mac).presenting()


@pytest.mark.parametrize(
    ("calls", "seen", "watched"), [(False, False, False), (True, False, True), (False, True, True)]
)
def test_a_screen_may_be_watched_during_a_call_and_on_a_second_display(
    mac: PlayedMac, calls: bool, seen: bool, watched: bool
) -> None:
    mac.on_a_call, mac.mirrored = calls, seen
    assert surroundings(mac).watched() is watched
    assert surroundings(mac).on_a_call() is calls
