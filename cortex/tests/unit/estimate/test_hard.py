"""What can be pointed at, in words, and for how long somebody's own word holds."""

from __future__ import annotations

from itertools import permutations

import pytest

from cortex.services.estimate import FailedAttempts, Said, SameError, called, words
from cortex.services.estimate.hard import Sign, fact_of, their_word

HOUR = 3_600_000


# -- what can be pointed at -----------------------------------------------------------


def test_it_is_said_as_everything_else_is() -> None:
    assert words(SameError(27)) == "the same error for twenty-seven minutes"
    assert words(SameError(83)) == "the same error for one hour twenty-five"
    assert words(FailedAttempts(4)) == "four failed attempts"
    assert words(FailedAttempts(1)) == "one failed attempt"


def test_beside_its_times_nobody_says_how_long_it_was() -> None:
    assert called(SameError(27)) == "the same error"
    assert called(FailedAttempts(4)) == "four failed attempts", "nobody can see that number"


def test_a_quarter_of_an_hour_or_three_attempts_are_worth_a_line() -> None:
    assert [SameError(minutes).worth_a_line for minutes in (8, 14, 15, 90)] == [False, False, True, True]
    assert [FailedAttempts(count).worth_a_line for count in (2, 3, 9)] == [False, True, True]


def test_a_fact_is_its_kind_and_its_number() -> None:
    for fact in (SameError(27), FailedAttempts(4)):
        assert fact_of(fact.kind, fact.number) == fact


# -- for how long ---------------------------------------------------------------------


def test_a_stretch_begins_with_the_thing_itself_or_with_them() -> None:
    assert Sign.begins(100, 50, 700, SameError(9)) == Sign(100, 700, SameError(9))
    # They were seen some seconds after the look that saw it first.
    assert Sign.begins(100, 110, 700, SameError(9)) == Sign(110, 700, SameError(9))
    # Nobody was seen yet at all.
    assert Sign.begins(640, None, 700, FailedAttempts(3)).own == FailedAttempts(3)
    assert Sign.begins(640, None, 700, FailedAttempts(3)).start == 700


@pytest.mark.parametrize("fact", [SameError, FailedAttempts])
@pytest.mark.parametrize("began", [1000, None])
def test_after_a_break_only_what_is_new_belongs_to_it(fact: type, began: float | None) -> None:
    sign = Sign.begins(100, began, 1010, fact(18))
    assert sign.start == (began or 1010) and sign.own == fact(0) and sign.fact == fact(18)
    sign = sign.goes_on(1100, fact(19))
    assert sign.own == fact(1) and not sign.own.worth_a_line
    assert sign.goes_on(2000, fact(33)).own == fact(15)


def test_whoever_counts_may_begin_anew() -> None:
    sign = Sign.begins(100, 50, 700, FailedAttempts(4)).goes_on(800, FailedAttempts(2))
    assert sign == Sign(100, 800, FailedAttempts(4))


# -- what somebody said ---------------------------------------------------------------


@pytest.mark.parametrize("sign", [1, -1])
def test_it_holds_for_two_hours_by_a_clock_that_may_have_been_set(sign: int) -> None:
    said = Said(9 * HOUR, 10 * HOUR, "hard", 10 * HOUR)
    assert their_word([said], 10 * HOUR + sign * (2 * HOUR - 1)) == said
    assert their_word([said], 10 * HOUR + sign * 2 * HOUR) is None


def test_it_counts_from_the_time_it_was_about() -> None:
    assert their_word([Said(9 * HOUR, 10 * HOUR, "hard", 17 * HOUR)], 17 * HOUR) is None


def test_the_word_about_the_latest_time_counts_and_of_several_the_last() -> None:
    now = 12 * HOUR
    hard = Said(11 * HOUR, 12 * HOUR, "hard", 5)
    said = [
        # Said later, but about an earlier time.
        Said(9 * HOUR, 10 * HOUR, "easy", 6),
        Said(11 * HOUR, 12 * HOUR, "easy", 4),
        # That says nothing about how hard it was.
        Said(11 * HOUR, 12 * HOUR, "not one thing", 7),
    ]
    for order in permutations([hard, *said]):
        assert their_word(order, now) == hard
    for easy in (Said(11 * HOUR, 12 * HOUR, "easy", 8), Said(12 * HOUR - 9, 12 * HOUR + 1, "easy", 3)):
        for order in permutations([hard, *said, easy]):
            assert their_word(order, now) is None


def test_whoever_said_nothing_has_said_nothing() -> None:
    assert their_word([], HOUR) is None
