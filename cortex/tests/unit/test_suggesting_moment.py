"""When something is said that could also be said a little later."""

from __future__ import annotations

import pytest

from cortex.application.clock import FakeClock
from cortex.services.suggesting.moment import AT_REST, SETTLED, Moment

BUSY = SETTLED / 2


class Somebody:
    """Whose hands are at the keys, and rest."""

    def __init__(self) -> None:
        self.clock = FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**15)
        self.moment = Moment(self.clock)
        self.touched = self.clock.continuous_ns()

    def types(self) -> None:
        self.touched = self.clock.continuous_ns()

    def waits(self, seconds: float) -> None:
        self.clock.advance(wall_ms=round(seconds * 1000), monotonic_ns=round(seconds * 1e9))

    def is_good(self, *, the_task: bool = True) -> str | None:
        hands = (self.clock.continuous_ns() - self.touched) / 1e9
        return self.moment.good(hands=hands, the_task=the_task)


@pytest.mark.parametrize("the_task", [True, False])
def test_hands_that_have_rested_for_ten_seconds_are_a_good_moment_for_everything(
    the_task: bool,
) -> None:
    she = Somebody()
    she.waits(AT_REST - 0.1)
    assert she.is_good(the_task=the_task) is None
    she.waits(0.1)
    assert she.is_good(the_task=the_task) == "hands at rest"
    she.types()
    assert she.is_good(the_task=the_task) is None


def test_whoever_never_rests_is_not_spoken_to_however_long_it_waits() -> None:
    she = Somebody()
    for _ in range(600):
        she.waits(6)
        assert she.is_good() is None
        she.types()


def test_help_with_the_task_comes_as_soon_as_a_step_is_over() -> None:
    she = Somebody()
    she.waits(1)
    she.moment.step()
    she.waits(SETTLED - 1.1)
    assert she.is_good() is None, "it may have been in the middle of a word"
    she.waits(0.1)
    assert she.is_good() == "a step was over"
    assert she.is_good(the_task=False) is None, "a break has nothing to do with it"


def test_whoever_goes_on_after_a_step_is_in_the_middle_of_the_next() -> None:
    she = Somebody()
    she.moment.step()
    she.waits(1)
    she.types()
    she.waits(AT_REST - 0.1)
    assert she.is_good() is None
    she.waits(0.1)
    assert she.is_good() == "hands at rest"


def test_a_run_that_ends_while_they_write_elsewhere_is_no_moment() -> None:
    she = Somebody()
    for second in range(20):
        she.types()
        if second == 10:
            she.moment.step(failed=True)
        she.waits(BUSY)
        assert she.is_good() is None


def test_when_something_failed_last_is_known_until_everything_is_forgotten() -> None:
    she = Somebody()
    she.moment.step()
    assert she.moment.failed is None
    she.waits(5)
    she.moment.step(failed=True)
    failed = she.moment.failed
    assert failed == she.clock.continuous_ns() / 1e9
    she.waits(5)
    she.moment.step()
    assert she.moment.failed == failed
    she.moment.forget()
    assert she.moment.failed is None and she.is_good(the_task=True) == "hands at rest"
