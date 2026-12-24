"""Whether somebody may be spoken to now, and why not."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.ports.spending import Spent, Verdict
from cortex.services.suggesting.gate import Gate


class Room:
    """What goes on around somebody."""

    def __init__(self) -> None:
        self.calls = self.presents = False
        self.since_hands = 60.0
        self.asked: list[str] = []

    def listens(self) -> bool:
        self.asked.append("a call")
        return self.calls

    def presenting(self) -> bool:
        self.asked.append("what covers the display")
        return self.presents

    def hands(self) -> float:
        return self.since_hands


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
        self.quiet = SimpleNamespace(on=False)
        self.limit = Limit()
        self.room = Room()
        self.spoke: float | None = None
        """Seconds since something was said on any of their Macs, as the line of the day knows."""
        self.gate = Gate(
            self.clock, quiet=self.quiet, spending=self.limit, spoke=lambda: self.spoke,
            surroundings=self.room,
        )  # fmt: skip

    def why(self, *, asked_for: bool = False) -> str | None:
        closed = self.gate.closed(asked_for=asked_for)
        return None if closed is None else closed.why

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
        assert moment.why(asked_for=asked_for) == "it is to be quiet"
        assert await moment.gate.speak("error", asked_for=asked_for) == "it is to be quiet"
    assert moment.limit.kinds == []


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"since_hands": 1.0}, "their hands are at work"),
        ({"calls": True}, "a microphone listens to them"),
        ({"presents": True}, "others see the display, or another program covers it"),
    ],
)
def test_what_goes_on_around_them_closes_it_for_everything(
    moment: Moment, change: dict[str, object], why: str
) -> None:
    for what, value in change.items():
        setattr(moment.room, what, value)
    assert moment.why() == moment.why(asked_for=True) == why


def test_it_says_when_it_may_be_open_again_if_it_knows(moment: Moment) -> None:
    """Whoever waits asks again then, and does not wake the Mac before."""

    moment.room.since_hands = 1.2
    closed = moment.gate.closed()
    assert closed is not None and closed.soon == pytest.approx(1.8)
    moment.quiet.on = True
    closed = moment.gate.closed()
    assert closed is not None and closed.soon is None


@pytest.mark.parametrize("change", ["quiet", "spoke", "limit"])
def test_what_holds_for_long_is_said_before_what_is_over_in_a_moment(
    moment: Moment, change: str
) -> None:
    moment.room.since_hands = 0.0
    match change:
        case "quiet":
            moment.quiet.on = True
        case "spoke":
            moment.spoke = 5.0
        case "limit":
            moment.limit.left = 0
    closed = moment.gate.closed()
    assert closed is not None and closed.soon is None


# -- how often --------------------------------------------------------------


async def test_after_something_was_said_there_is_silence_for_a_while(moment: Moment) -> None:
    assert await moment.gate.speak("error") is None
    moment.wait(599)
    assert moment.why() == "something was said a moment ago"
    moment.wait(1)
    assert moment.why() is None


def test_what_was_said_on_another_mac_or_before_a_restart_counts_as_well(moment: Moment) -> None:
    moment.spoke = 599.0
    assert moment.why() == "something was said a moment ago"
    moment.spoke = 600.0
    assert moment.why() is None


async def test_only_so_often_in_any_hour(moment: Moment) -> None:
    moment.limit.left = 1
    assert await moment.gate.speak("error") is None
    moment.wait(600)
    assert moment.why() == "enough was said in the last hour"
    assert await moment.gate.speak("error") == "enough was said in the last hour"
    assert moment.limit.kinds == ["error"]


async def test_a_break_that_cortex_offers_counts_like_everything_it_says_of_itself(
    moment: Moment,
) -> None:
    """The page says how often it speaks at most, and that is true."""

    moment.limit.left = 1
    assert await moment.gate.speak("break") is None
    assert moment.limit.kinds == ["break"]
    moment.wait(600)
    for kind in ("break", "error"):
        assert await moment.gate.speak(kind) == "enough was said in the last hour"


async def test_a_break_that_somebody_has_asked_for_waits_for_nothing_and_takes_nothing(
    moment: Moment,
) -> None:
    moment.limit.left = 1
    assert await moment.gate.speak("error") is None
    assert moment.why(asked_for=True) is None, "they want to be told just then"
    assert await moment.gate.speak("break", asked_for=True) is None
    assert moment.limit.kinds == ["error"]
    moment.limit.left = 1
    assert moment.why() == "something was said a moment ago", "but the next one keeps its distance"
    moment.limit.left, moment.limit.why = 0, "elsewhere"
    assert moment.why(asked_for=True) == "they are at another of their Macs"


async def test_the_next_card_does_not_come_as_soon_as_the_last_has_gone(moment: Moment) -> None:
    assert await moment.gate.speak("error") is None
    for _ in range(9):
        moment.wait(60)
        moment.gate.is_shown()
    moment.wait(599)
    assert moment.why() == "something was said a moment ago"
    moment.wait(1)
    assert moment.why() is None


def test_asking_whether_it_is_closed_takes_nothing(moment: Moment) -> None:
    for _ in range(5):
        moment.gate.closed()
    assert moment.limit.left == 100


async def test_a_refusal_in_the_last_moment_holds(moment: Moment) -> None:
    """Another Mac may have spoken since, or a pause was pressed while it was written down."""

    def another_mac_speaks() -> None:
        moment.limit.left, moment.limit.why = 0, "elsewhere"

    moment.limit.meanwhile = another_mac_speaks
    assert await moment.gate.speak("error") == "they are at another of their Macs"
    moment.limit.left = 100
    moment.limit.meanwhile = lambda: setattr(moment.quiet, "on", True)
    assert await moment.gate.speak("error") == "it is to be quiet"


async def test_the_dear_questions_come_last(moment: Moment) -> None:
    """While something waits to be said it is asked every second."""

    moment.room.since_hands = 0.0
    moment.gate.closed()
    moment.room.since_hands, moment.limit.left = 60.0, 0
    moment.gate.closed()
    assert moment.room.asked == []
