"""What was measured and what the person said, read together."""

from __future__ import annotations

from itertools import permutations

from cortex.services.estimate.hard import FailedAttempts, Said, SameError
from cortex.services.estimate.told import Five, Hard, Piece, Told, tell

FIVE = 300_000


def five(place: int) -> Five:
    return Five(place * FIVE, 0.8)


FIVES = [five(place) for place in range(12)]
PIECE = Piece(2 * FIVE, 8 * FIVE, 1700)
HARD = Hard(3 * FIVE, 5 * FIVE, SameError(16))


def told(*said: tuple[int, int, str]) -> Told:
    """With these words, said one after the other."""

    words = [Said(start, end, answer, at) for at, (start, end, answer) in enumerate(said)]
    return tell(FIVES, [PIECE], [HARD], words)


def test_five_minutes_end_five_minutes_later() -> None:
    assert Five(FIVE, 0.8).end_ms == 2 * FIVE


def test_without_a_word_it_is_what_was_measured() -> None:
    assert told() == Told(tuple(FIVES), (PIECE,), (HARD,))


def test_not_one_thing_takes_the_weight_and_the_piece_away() -> None:
    said = told((2 * FIVE, 8 * FIVE, "not one thing"))
    assert said.fives == (*FIVES[:2], *FIVES[8:])
    assert said.pieces == ()
    assert said.hard == (HARD,)


def test_it_takes_a_piece_that_only_reaches_into_it() -> None:
    said = told((7 * FIVE + 1, 9 * FIVE, "not one thing"))
    assert said.pieces == ()
    assert said.fives == (*FIVES[:7], *FIVES[9:])
    beside = told((8 * FIVE, 9 * FIVE, "not one thing"))
    assert beside.pieces == (PIECE,) and beside.fives == (*FIVES[:8], *FIVES[9:])


def test_hard_makes_a_stretch_hard_and_keeps_the_fact_that_is_there() -> None:
    assert told((9 * FIVE, 10 * FIVE, "hard")).hard == (HARD, Hard(9 * FIVE, 10 * FIVE, None))
    assert told((4 * FIVE, 10 * FIVE, "hard")).hard == (
        Hard(3 * FIVE, 10 * FIVE, SameError(16)),
    )


def test_easy_takes_the_line_away() -> None:
    said = told((4 * FIVE, 5 * FIVE, "easy"))
    assert said.hard == ()
    assert (said.fives, said.pieces) == (tuple(FIVES), (PIECE,))
    assert told((5 * FIVE, 6 * FIVE, "easy")).hard == (HARD,)


def test_the_last_word_counts_in_whatever_order_they_are_read() -> None:
    when = 3 * FIVE, 5 * FIVE
    assert told((*when, "easy"), (*when, "hard")).hard == (Hard(*when, None),)
    assert told((*when, "hard"), (*when, "easy")).hard == ()
    said = Said(*when, "easy", 7), Said(*when, "hard", 3)
    assert tell((), (), [HARD], said) == tell((), (), [HARD], said[::-1]) == ((), (), ())


def test_hard_stretches_that_overlap_are_one_with_the_fact_of_the_longest() -> None:
    parts = [
        Hard(0, 10, SameError(15)), Hard(5, 40, FailedAttempts(4)), Hard(35, 50, SameError(20)),
        Hard(50, 60, FailedAttempts(3)),
    ]
    for order in permutations(parts):
        assert tell((), (), order, ()).hard == (
            Hard(0, 50, FailedAttempts(4)), Hard(50, 60, FailedAttempts(3)),
        )


def test_it_comes_in_the_order_of_time() -> None:
    pieces = [Piece(900, 950, 1), Piece(100, 200, 1)]
    assert tell(FIVES[::-1], pieces, (), ()) == Told(tuple(FIVES), tuple(sorted(pieces)), ())
