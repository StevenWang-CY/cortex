"""How undivided five minutes were, and when a piece of time with one thing is over."""

from __future__ import annotations

from math import log

import pytest

from cortex.services.estimate.focus import Piece, Sitting, follow, spent, undivided
from cortex.services.estimate.fronts import Front, Span
from cortex.services.estimate.numbers import MIDDLE


def spans(*parts: tuple[str, float], start: float = 0.0) -> list[Span]:
    found = []
    for thing, seconds in parts:
        found.append(Span(start, start + seconds, thing))
        start += seconds
    return found


# -- five minutes ---------------------------------------------------------------------


def test_one_thing_is_one_and_the_middle_of_real_work_is_a_half() -> None:
    assert undivided(spans(("parser", 300)), 300) == 1.0
    halves = 1 / (1 + log(2) / MIDDLE)
    assert undivided(spans(("parser", 150), ("mail", 150)), 300) == pytest.approx(halves)
    assert halves == pytest.approx(0.372, abs=0.001)


@pytest.mark.parametrize(
    ("parts", "h"),
    [
        # Worked out by the script that measured the middle.
        ((("a", 200), ("b", 60), ("a", 20), ("c", 20)), 0.729871),
        ((("a", 90), ("b", 45), ("c", 60), ("d", 105)), 1.335085),
        ((("a", 7), ("b", 270), ("c", 23)), 0.379410),
    ],
)
def test_recorded_results(parts: tuple[tuple[str, float], ...], h: float) -> None:
    assert undivided(spans(*parts), 300) == pytest.approx(1 / (1 + h / MIDDLE), abs=1e-5)


def test_how_often_somebody_changes_does_not_matter_only_for_how_long() -> None:
    often = [("parser", 10.0), ("mail", 5.0)] * 20
    once = [("parser", 200.0), ("mail", 100.0)]
    assert undivided(spans(*often), 300) == pytest.approx(undivided(spans(*once), 300))


def test_looking_at_no_screen_divides_the_time_like_anything_else() -> None:
    away = [Span(0, 240, "parser"), Span(240, 300, "", away=True)]
    assert undivided(away, 300) == undivided(spans(("parser", 240), ("mail", 60)), 300)
    # What does not say what it is counts for nothing, and that is something else.
    assert undivided([Span(0, 240, "parser"), Span(240, 300, "")], 300) == 1.0


def test_whoever_looks_at_no_screen_for_most_of_the_time_is_with_something_unknown() -> None:
    assert undivided([Span(0, 181, "parser"), Span(181, 300, "", away=True)], 300) is not None
    assert undivided([Span(0, 179, "parser"), Span(179, 300, "", away=True)], 300) is None


def test_only_the_last_five_minutes_count() -> None:
    parts = spans(("mail", 1000), ("parser", 300))
    assert undivided(parts, 1300) == 1.0
    assert undivided(parts, 1299) < 1.0


def test_three_of_the_five_minutes_have_to_be_known() -> None:
    assert undivided(spans(("parser", 179.9)), 300) is None
    assert undivided(spans(("parser", 180)), 300) == 1.0
    # What is not known is neither one thing nor many: the shares are those of the rest.
    known = [*spans(("parser", 100)), *spans(("mail", 100), start=200)]
    assert undivided(known, 300) == pytest.approx(1 / (1 + log(2) / MIDDLE))


def test_what_does_not_say_what_it_is_is_not_known() -> None:
    parts = spans(("parser", 100), ("", 100), ("mail", 100))
    assert undivided(parts, 300) == pytest.approx(1 / (1 + log(2) / MIDDLE))
    assert undivided(spans(("parser", 179), ("", 121)), 300) is None
    assert spent(parts, 300) == {"parser": 100, "": 100, "mail": 100}


# -- pieces ---------------------------------------------------------------------------


def pieces(*parts: tuple[str, float]) -> list[tuple[str, float, float, float]]:
    return [(p.thing, p.start, p.end, p.known) for p in follow((), spans(*parts))]


def test_a_look_of_a_minute_does_not_end_it_and_a_longer_one_does() -> None:
    assert pieces(("parser", 900), ("mail", 60), ("parser", 40)) == [("parser", 0, 1000, 1000)]
    assert pieces(("parser", 900), ("mail", 61), ("parser", 40)) == [
        ("parser", 0, 900, 900), ("mail", 900, 961, 61),
    ]


def test_several_things_on_the_way_are_one_look() -> None:
    parts = ("parser", 900.0), ("mail", 30.0), ("news", 31.0), ("parser", 100.0)
    assert [piece[0] for piece in pieces(*parts)] == ["parser", "mail", "news", "parser"]
    parts = ("parser", 900.0), ("mail", 30.0), ("news", 30.0), ("parser", 100.0)
    assert pieces(*parts) == [("parser", 0, 1060, 1060)]


def test_all_looks_together_are_no_more_than_a_tenth_of_it() -> None:
    parts = [("parser", 270.0), ("mail", 30.0)] * 4 + [("parser", 270.0)]
    assert pieces(*parts) == [("parser", 0, 1470, 1470)]
    parts = [("parser", 265.0), ("mail", 35.0)] * 4 + [("parser", 270.0)]
    assert len(pieces(*parts)) > 1


def test_a_young_piece_is_not_ended_by_its_first_look() -> None:
    assert pieces(("parser", 20), ("mail", 50), ("parser", 300)) == [("parser", 0, 370, 370)]
    assert pieces(("parser", 20), ("mail", 50), ("parser", 30), ("mail", 11), ("parser", 9)) == [
        ("parser", 0, 100, 100), ("mail", 100, 111, 11),
    ]


def test_a_piece_ends_when_they_were_last_with_it() -> None:
    [piece] = follow((), spans(("parser", 900), ("mail", 40)))
    assert (piece.end, piece.known) == (900, 900)
    assert piece.looks == (Span(900, 940, "mail"),)


def test_time_that_is_not_known_belongs_to_its_span_only() -> None:
    known = [*spans(("parser", 400)), *spans(("parser", 300), start=600)]
    assert follow((), known) == (Piece("parser", 0, 900, 700),)


def test_it_is_deep_after_ten_minutes_and_not_while_they_look_elsewhere() -> None:
    for parts, deep in (
        ([("parser", 599)], False), ([("parser", 600)], True),
        ([("parser", 700), ("mail", 5)], False), ([("parser", 700), ("mail", 5), ("parser", 1)], True),
        ([("", 5000)], False),
    ):
        assert follow((), spans(*parts))[-1].is_deep is deep


def test_it_is_kept_from_a_quarter_of_an_hour_on_if_somebody_can_tell_what_it_was() -> None:
    for thing, seconds, kept in (("parser", 899, False), ("parser", 900, True), ("", 900, False)):
        assert follow((), spans((thing, seconds)))[-1].is_kept is kept


def test_it_does_not_matter_in_how_many_parts_it_is_told() -> None:
    whole = [("parser", 700.0), ("mail", 55.0), ("parser", 100.0), ("news", 100.0)]
    parts = [(thing, seconds / 5) for thing, seconds in whole for _ in range(5)]
    assert pieces(*parts) == pytest.approx(pieces(*whole))


# -- a sitting ------------------------------------------------------------------------


def test_only_five_minutes_of_what_was_in_front_are_remembered() -> None:
    sitting, at = Sitting(), 0.0
    for number in range(500):
        sitting = sitting.after(Front(f"page {number}", "work", ((at, at + 3),)))
        at += 3
        assert len(sitting.recent) <= 100
        assert len(sitting.pieces[-1].looks) <= 20


def test_five_minutes_are_an_aside_if_that_is_known_of_most_of_them() -> None:
    for parts, aside in (
        ([("parser", "work", 150), ("mail", "aside", 150)], False),
        ([("parser", "work", 149), ("mail", "aside", 151)], True),
        # With what does not say what it is nobody can tell.
        ([("parser", "work", 50), ("", "aside", 100), ("mail", "aside", 150)], False),
        ([("parser", "work", 50), ("", "aside", 99), ("mail", "aside", 151)], True),
        ([("", "aside", 20), ("film", "aside", 21)], True),
        # One site has pages of both kinds: a chat, and the documentation of it.
        ([("chat.com", "aside", 149), ("chat.com", "help", 151)], False),
        ([("chat.com", "help", 149), ("chat.com", "aside", 151)], True),
    ):
        sitting, at = Sitting(), 0.0
        for thing, role, seconds in parts:
            sitting = sitting.after(Front(thing, role, ((at, at + seconds),)))
            at += seconds
        assert sitting.is_aside(300) is aside
