"""When something is said that could wait: what is about the task in the middle of it but
not in the middle of a line, and everything else once they have finished with something."""

from __future__ import annotations

import pytest

from cortex.services.suggesting.moment import AT_REST, HURRY, PATIENCE, About, Good, Moment


class Person:
    """Somebody at a Mac, second by second, while something waits to be said."""

    def __init__(self, about: About, *, waits_since: float = 0.0, hard: bool = False) -> None:
        self.moment = Moment()
        self.about = about
        self.now = 0.0
        self.typed = 0.0
        self.waits_since = waits_since
        self.hard = hard
        self.why: Good | None = None
        """What made the moment a good one, once there was one."""

    def goes_on(self, seconds: int, front: str = "editor", *, typing: bool = True) -> float | None:
        """When it was said, if it was said during this time."""

        for _ in range(seconds):
            self.now += 1
            self.typed = self.now if typing else self.typed
            self.moment.in_front(front, self.now)
            self.why = self.moment.good(
                self.now, self.about,
                waits_since=self.waits_since, hands=self.now - self.typed, hard=self.hard,
            )  # fmt: skip
            if self.why is not None:
                return self.now
        return None


# -- about the task ---------------------------------------------------------


def test_what_is_about_the_task_is_said_when_a_step_is_over() -> None:
    person = Person("the task")
    assert person.goes_on(100) is None
    person.moment.step(person.now)
    assert person.goes_on(5, typing=False) == 102, "not on the very key that saved it"
    assert person.why == "a step was over"


def test_it_is_said_when_their_hands_come_to_rest() -> None:
    person = Person("the task")
    person.goes_on(60)
    assert person.goes_on(20, typing=False) == 60 + AT_REST
    assert person.why == "hands at rest"


def test_it_is_not_said_because_they_turned_to_something_else() -> None:
    """Help with an error helps while they have it in mind, not over their mail."""

    person = Person("the task")
    person.goes_on(100)
    person.goes_on(1, "mail")
    assert person.goes_on(8, "mail", typing=False) is None


def test_whoever_saves_and_types_on_is_in_the_middle_of_the_next_line() -> None:
    person = Person("the task")
    person.goes_on(100)
    person.moment.step(person.now)
    assert person.goes_on(12) is None
    assert person.goes_on(5, typing=False) is None, "that was too long ago"


# -- everything else --------------------------------------------------------


def test_the_rest_is_said_when_they_have_finished_with_something() -> None:
    person = Person("the rest")
    assert person.goes_on(100) is None
    assert person.goes_on(1, "browser") is None, "they pressed a key to get there"
    assert person.goes_on(20, "browser", typing=False) == 103
    assert person.why == "something was finished"


def test_a_hand_that_rests_to_think_is_no_moment_for_a_break() -> None:
    person = Person("the rest")
    person.goes_on(60)
    person.moment.step(person.now)
    assert person.goes_on(120, typing=False) is None


def test_to_and_fro_between_two_windows_finishes_nothing() -> None:
    person = Person("the rest")
    for turn in range(10):
        front = ("editor", "browser")[turn % 2]
        assert person.goes_on(6, front) is None
        assert person.goes_on(6, front, typing=False) is None


def test_a_call_that_has_ended_is_a_good_moment() -> None:
    person = Person("the rest")
    person.goes_on(60)
    person.moment.finished(person.now)
    assert person.goes_on(10, typing=False) == 62


# -- both -------------------------------------------------------------------


@pytest.mark.parametrize("about", ["the task", "the rest"])
@pytest.mark.parametrize(("hard", "patience"), [(False, PATIENCE), (True, HURRY)])
def test_it_does_not_wait_for_ever(about: About, hard: bool, patience: float) -> None:
    person = Person(about, hard=hard)
    assert person.goes_on(int(patience) + 60) is None, "not in the middle of a word"
    assert person.goes_on(20, typing=False) == patience + 62
    assert person.why == "waited long enough"


def test_what_was_noticed_later_waits_anew() -> None:
    person = Person("the rest", waits_since=200.0)
    assert person.goes_on(200 + int(PATIENCE), typing=False) == 200 + PATIENCE


@pytest.mark.parametrize("about", ["the task", "the rest"])
def test_a_moment_that_has_yet_to_come_is_none(about: About) -> None:
    """Nobody reports from the future; a mistake there must not let anything through."""

    moment = Moment()
    moment.finished(500.0)
    moment.step(500.0)
    assert moment.good(100.0, about, waits_since=90.0, hands=5.0) is None
