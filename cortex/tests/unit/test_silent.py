"""In which programs somebody was that do not say what is in them."""

from __future__ import annotations

import pytest

from cortex.application.clock import FakeClock
from cortex.services.context_engine.known import KnownPrograms
from cortex.services.following import Silent
from cortex.services.presentation.facts import Stay
from cortex.services.presentation.words import MINUTE_MS
from cortex.tests.support.played import CHROME

SAFARI, COMET = "com.apple.Safari", "ai.perplexity.comet"


class Somebody:
    """At a Mac, with one program after the other in front of them."""

    def __init__(self) -> None:
        self.clock = FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**15)
        self.began = self.now
        self.line: list[Stay] = []
        self.connected: set[str] = set()
        self.silent = Silent(
            self.clock, KnownPrograms(lambda _: ("Comet", "pages")), here="here",
            stays=lambda: self.line, began=lambda: self.began,
            could_say=self.connected.__contains__,
        )  # fmt: skip

    @property
    def now(self) -> int:
        return self.clock.unix_ms()

    def is_in(self, program: str, minutes: float, *, at: str = "here") -> None:
        """An empty program is one that does speak. ``at`` says at which Mac they are meanwhile, and
        is empty if they are at none."""

        start = self.now
        self.silent.turn(program)
        self.clock.advance(
            wall_ms=round(minutes * MINUTE_MS), monotonic_ns=round(minutes * MINUTE_MS) * 1_000_000
        )
        if at:
            self.line.append(Stay(at, start, self.now))


@pytest.fixture
def somebody() -> Somebody:
    return Somebody()


def test_most_of_it_is_more_than_half_of_the_time_in_which_they_were_there(
    somebody: Somebody,
) -> None:
    somebody.is_in(SAFARI, 20)
    somebody.is_in(SAFARI, 200, at="")
    somebody.is_in("", 19)
    assert somebody.silent.most_since(somebody.began) == "Safari"
    somebody.is_in("", 2)
    assert somebody.silent.most_since(somebody.began) == ""


def test_a_part_of_the_day_can_have_been_silent_that_was_not_most_of_it(somebody: Somebody) -> None:
    somebody.is_in("", 60)
    then = somebody.now
    somebody.is_in(SAFARI, 8)
    somebody.is_in("", 10)
    somebody.is_in(SAFARI, 7)
    assert somebody.silent.most_since(then) == "Safari"
    assert somebody.silent.most_since(somebody.began) == ""


def test_whoever_is_at_another_mac_is_in_no_program_of_this_one(somebody: Somebody) -> None:
    somebody.is_in(SAFARI, 30)
    somebody.is_in(SAFARI, 40, at="the other")
    assert somebody.silent.most_since(somebody.began) == ""


def test_what_could_be_connected_is_named_until_it_is(somebody: Somebody) -> None:
    somebody.is_in(SAFARI, 5)
    somebody.is_in(COMET, 5)
    assert somebody.silent.not_connected() == [], "nothing can be done about these"
    somebody.is_in(CHROME, 0.3)
    somebody.is_in("", 5)
    assert somebody.silent.not_connected() == [], "they have only passed by"
    somebody.is_in(CHROME, 1)
    assert somebody.silent.not_connected() == ["Chrome"]
    somebody.connected.add(CHROME)
    assert somebody.silent.not_connected() == []


def test_yesterday_and_what_was_forgotten_say_nothing_about_today(somebody: Somebody) -> None:
    for over in (lambda: setattr(somebody, "began", somebody.now), somebody.silent.forget):
        somebody.is_in(CHROME, 20)
        assert somebody.silent.not_connected() == ["Chrome"]
        over()
        assert somebody.silent.not_connected() == []
        assert somebody.silent.most_since(somebody.began) == ""


def test_a_day_that_is_over_is_let_go_of(somebody: Somebody) -> None:
    before = somebody.began
    somebody.is_in(CHROME, 20)
    somebody.began = somebody.now
    somebody.is_in("", 1)
    somebody.began = before
    assert somebody.silent.not_connected() == []
