"""What belongs to what, one rule after the other, and when it is known that anybody is there."""

from __future__ import annotations

import pytest

from cortex.services.estimate import focus
from cortex.services.estimate.focus import Sitting
from cortex.services.estimate.fronts import MANY, Front, InFront, Role, Watch

Fronts = tuple[str, Role, float]


def sitting(*fronts: Fronts) -> Sitting:
    """If these were in front one after the other."""

    found, at = Sitting(), 0.0
    for thing, role, seconds in fronts:
        found = found.after(Front(thing, role, ((at, at + seconds),)))
        at += seconds
    return found


@pytest.fixture
def _all_of_it_is_recent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(focus, "WINDOW", 1e9)


def spent(*fronts: Fronts) -> list[tuple[str, float]]:
    """How long was spent with what."""

    return [(span.thing, span.seconds) for span in sitting(*fronts).recent]


# -- what belongs to what -------------------------------------------------------------

recent = pytest.mark.usefixtures("_all_of_it_is_recent")


@recent
def test_work_and_what_is_beside_it_are_things_of_their_own() -> None:
    assert spent(("parser", "work", 50), ("letter", "work", 40), ("mail", "aside", 30)) == [
        ("parser", 50), ("letter", 40), ("mail", 30),
    ]


@recent
@pytest.mark.parametrize("role", ["tool", "help"])
def test_tools_and_pages_belong_to_the_work_before_them(role: Role) -> None:
    assert spent(("parser", "work", 50), ("other", role, 90), ("parser", "work", 10)) == [
        ("parser", 150),
    ]


@recent
def test_mail_in_between_does_not_take_them_over() -> None:
    assert spent(("parser", "work", 50), ("mail", "aside", 20), ("terminal", "tool", 30)) == [
        ("parser", 50), ("mail", 20), ("parser", 30),
    ]


@recent
def test_looking_at_no_screen_is_neither_work_nor_an_aside_and_takes_nothing_over() -> None:
    fronts: tuple[Fronts, ...] = (("parser", "work", 50), ("", "away", 100), ("terminal", "tool", 30))
    assert spent(*fronts) == [("parser", 50), ("", 100), ("parser", 30)]
    assert [(span.aside, span.away) for span in sitting(*fronts).recent] == [
        (False, False), (False, True), (False, False),
    ]


@recent
def test_a_tool_belongs_to_it_for_however_long() -> None:
    assert spent(("parser", "work", 50), ("terminal", "tool", 5000)) == [("parser", 5050)]


@recent
def test_a_page_belongs_to_it_for_ten_minutes_and_then_never_did() -> None:
    assert spent(("parser", "work", 50), ("docs", "help", 600)) == [("parser", 650)]
    assert spent(("parser", "work", 50), ("docs", "help", 601)) == [("parser", 50), ("docs", 601)]


@recent
def test_ten_minutes_in_one_go_are_ten_minutes_away_from_the_work() -> None:
    go = ("docs", "help", 300.0), ("search", "help", 290.0)
    assert spent(("parser", "work", 5), *go, ("paper", "help", 9)) == [("parser", 604)]
    # With the page after that it is a thing of its own, and mail is no way back.
    assert spent(("parser", "work", 5), *go, ("mail", "aside", 9), ("paper", "help", 11)) == [
        ("parser", 595), ("mail", 9), ("docs", 11),
    ]
    # Then they were back, and have ten minutes again.
    for back in (("parser", "work", 5.0), ("terminal", "tool", 5.0)):
        assert spent(("parser", "work", 5), *go, back, ("paper", "help", 600)) == [("parser", 1200)]
        assert spent(("parser", "work", 5), *go, back, ("paper", "help", 601))[-1] == ("paper", 601)


@recent
def test_whoever_reads_on_after_a_look_at_other_work_has_not_been_back() -> None:
    go = ("docs", "help", 300.0), ("board", "work", 9.0), ("search", "help", 301.0)
    assert spent(("parser", "work", 5), *go) == [("parser", 305), ("board", 9), ("docs", 301)]


@recent
def test_all_the_pages_of_a_long_go_are_one_thing() -> None:
    reading = [("paper", "help", 60.0), ("notes", "help", 30.0)] * 20
    assert spent(*reading) == [("paper", 1800)]
    # Also after work. Ten minutes of it were the work's.
    assert spent(("letter", "work", 30), *reading) == [("letter", 630), ("paper", 1200)]


# -- other work -----------------------------------------------------------------------


@recent
def test_other_work_takes_the_tools_over_once_it_was_there_for_more_than_a_minute() -> None:
    before = ("parser", "work", 900.0)
    for seconds, whose in ((3.0, "parser"), (60.0, "parser"), (61.0, "board")):
        assert spent(before, ("board", "work", seconds), ("terminal", "tool", 70))[-1] == (
            whose, 70 if whose == "parser" else 70 + seconds,
        )


def test_it_need_not_be_a_minute_in_one_go_but_it_has_to_be_within_five() -> None:
    turns = [("terminal", "tool", 30.0), ("letter", "work", 40.0)]
    assert sitting(("parser", "work", 900), ("letter", "work", 40)).home.thing == "parser"
    assert sitting(("parser", "work", 900), ("letter", "work", 40), *turns).home.thing == "letter"
    turns = [("terminal", "tool", 100.0), ("letter", "work", 10.0)]
    assert sitting(("parser", "work", 900), *turns * 9).home.thing == "parser"


def test_it_does_not_matter_when_somebody_asks() -> None:
    """It had more than a minute of the five that ended with the first part of it, and no more
    when the second ended."""

    known = (900.0, 970.0), (1250.0, 1260.0)
    assert sitting(("parser", "work", 900)).after(Front("letter", "work", known)).home.thing == "letter"
    parts = sitting(("parser", "work", 900), ("letter", "work", 60), ("letter", "work", 1))
    assert parts.home.thing == "letter"


@recent
def test_whoever_is_back_at_the_work_is_back_at_once() -> None:
    fronts = ("parser", "work", 900.0), ("board", "work", 61.0), ("parser", "work", 5.0)
    assert spent(*fronts, ("terminal", "tool", 9))[-1] == ("parser", 14)


# -- before there is any work ---------------------------------------------------------


@recent
def test_until_there_is_work_the_first_tool_or_page_stands_for_it() -> None:
    assert spent(("terminal", "tool", 60), ("docs", "help", 30)) == [("terminal", 90)]
    assert spent(("docs", "help", 60), ("terminal", "tool", 30)) == [("docs", 90)]


@recent
def test_when_the_work_comes_all_of_that_was_its() -> None:
    before = ("terminal", "tool", 60.0), ("mail", "aside", 10.0), ("docs", "help", 30.0)
    assert spent(*before, ("parser", "work", 20)) == [("parser", 60), ("mail", 10), ("parser", 50)]
    # The next work gets nothing of it.
    assert spent(*before, ("parser", "work", 20), ("letter", "work", 5))[-1] == ("letter", 5)


@recent
def test_a_page_that_was_there_for_longer_is_not_the_works() -> None:
    assert spent(("paper", "help", 700), ("parser", "work", 20)) == [("paper", 700), ("parser", 20)]
    # Nor is one that they went to and fro with, whichever came first.
    for first in ("docs", "wiki"):
        go = (first, "help", 100.0), ("search", "help", 200.0), ("docs", "help", 500.0)
        assert spent(*go, ("parser", "work", 60)) == [(first, 800), ("parser", 60)]
    # What a tool stands for afterwards is.
    assert spent(("paper", "help", 700), ("terminal", "tool", 9), ("parser", "work", 20)) == [
        ("paper", 700), ("parser", 29),
    ]


# -- what passes by, and what does not say what it is ---------------------------------


@recent
def test_what_only_passes_by_counts_to_what_was_there_before() -> None:
    assert spent(("parser", "work", 50), ("letter", "work", 1.9), ("news", "aside", 1)) == [
        ("parser", 52.9),
    ]
    assert spent(("parser", "work", 50), ("letter", "work", 2)) == [("parser", 50), ("letter", 2)]
    assert spent(("mail", "aside", 50), ("parser", "work", 1), ("terminal", "tool", 9)) == [
        ("mail", 51), ("terminal", 9),
    ]


@recent
def test_it_is_an_aside_if_that_was_one() -> None:
    passing = sitting(("mail", "aside", 50), ("parser", "work", 1), ("terminal", "tool", 9)).recent
    assert [span.aside for span in passing] == [True, False]


@recent
def test_what_does_not_say_what_it_is_takes_nothing_over() -> None:
    assert spent(("parser", "work", 50), ("", "aside", 500), ("terminal", "tool", 30)) == [
        ("parser", 50), ("", 500), ("parser", 30),
    ]


@recent
def test_what_does_not_say_what_it_is_never_was_the_works() -> None:
    assert spent(("", "aside", 30), ("parser", "work", 20)) == [("", 30), ("parser", 20)]
    assert spent(("", "aside", 30), ("docs", "help", 9), ("parser", "work", 20)) == [
        ("", 30), ("parser", 29),
    ]


# -- when anybody was there -----------------------------------------------------------


def known(watch: Watch, at: float) -> list[tuple[str, float, float]]:
    """The parts of the time that are known: with what, from when, until when."""

    return [(front.thing, *part) for front in watch.until(at) for part in front.known]


@pytest.mark.parametrize(("reading", "most"), [(False, 120), (True, 300)])
def test_two_touches_tell_of_the_time_between_them_if_it_is_short(reading: bool, most: int) -> None:
    watch = Watch(InFront("parser", reading=reading))
    watch.here(0)
    watch.here(most - 1)
    assert known(watch, most - 1) == [("parser", 0, most - 1)]
    watch.here(2 * most - 1)
    assert known(watch, 2 * most - 1) == [("parser", 0, most - 1)]
    watch.here(2 * most)
    assert known(watch, 2 * most) == [("parser", 0, most - 1), ("parser", 2 * most - 1, 2 * most)]


@pytest.mark.parametrize(("reading", "most"), [(False, 120), (True, 300)])
def test_the_last_touch_counts_until_that_time_has_passed(reading: bool, most: int) -> None:
    watch = Watch(InFront("parser", reading=reading))
    watch.here(0)
    assert known(watch, most - 1) == [("parser", 0, most - 1)] and watch.there(most - 1)
    assert known(watch, most) == [] and not watch.there(most)


def test_nothing_is_known_before_the_first_touch() -> None:
    watch = Watch()
    watch.turn(0, InFront("parser"))
    assert known(watch, 60) == [] and watch.last is None and not watch.left(1e9)
    watch.here(60)
    assert known(watch, 70) == [("parser", 60, 70)]


def test_somebody_is_there_also_before_something_that_does_not_say_what_it_is() -> None:
    watch = Watch(InFront("parser"))
    watch.here(0)
    watch.turn(50, InFront())
    for at in range(60, 400, 10):
        watch.here(at)
    assert watch.there(400) and known(watch, 400) == [("", 50, 400)]


def test_after_gone_nothing_is_known_from_the_last_touch_to_the_next() -> None:
    watch = Watch(InFront("parser"))
    watch.here(10)
    watch.here(20)
    assert watch.gone() == []
    assert known(watch, 40) == [("parser", 10, 20)] and not watch.there(20)
    assert watch.turn(50, InFront("letter")) == [Front("parser", "aside", ((10, 20),))]
    assert known(watch, 60) == []
    watch.here(70)
    assert known(watch, 80) == [("letter", 70, 80)]


def test_something_else_in_front_is_no_touch() -> None:
    """Slides go on by themselves, and so does a film."""

    watch = Watch(InFront("slides"))
    watch.here(0)
    assert watch.turn(100, InFront("more slides")) == []
    # As far as anybody can tell they are still there.
    assert known(watch, 119) == [("slides", 0, 100), ("more slides", 100, 119)]
    assert known(watch, 120) == []
    # Nobody comes, and nobody was there when it changed.
    assert watch.gone() == [] and known(watch, 500) == []


def test_the_next_touch_tells_of_everything_that_was_in_front_since_the_last() -> None:
    watch = Watch(InFront("slides", "work"))
    watch.here(0)
    watch.here(10)
    watch.turn(50, InFront("a dialog", "work"))
    watch.turn(60, InFront("letter", "work"))
    over = watch.here(70)
    assert over == [Front("slides", "work", ((0, 50),)), Front("a dialog", "work", ((50, 60),))]
    assert known(watch, 80) == [("letter", 60, 80)]
    # If none comes in time, only what was there before that is over, and only as far.
    watch.turn(90, InFront("news"))
    assert watch.gone() == [Front("letter", "work", ((60, 70),))]
    assert known(watch, 100) == [] and watch.shown.thing == "news"


def test_whoever_turns_from_a_page_to_the_editor_was_there() -> None:
    """They read for four minutes without a touch, and the look that sees the next one comes
    some seconds after they have turned."""

    watch = Watch(InFront("paper", "help", reading=True))
    watch.here(0)
    watch.turn(240, InFront("parser", "work"))
    assert watch.there(250)
    assert watch.here(250) == [Front("paper", "help", ((0, 240),))]
    assert known(watch, 260) == [("parser", 240, 260)]


@pytest.mark.parametrize(
    ("reading", "end"),
    [
        # A minute is half of the two, so half of the five is left.
        (False, 60 + 150),
        # It is a fifth of the five, so four fifths of the two are left.
        (True, 60 + 96),
    ],
)
def test_what_is_left_of_the_time_goes_on_in_the_measure_of_what_came(
    reading: bool, end: int
) -> None:
    watch = Watch(InFront("one", reading=reading))
    watch.here(0)
    watch.turn(60, InFront("two", reading=not reading))
    assert watch.there(end - 1) and not watch.there(end)


def test_a_break_is_five_minutes_since_the_last_touch() -> None:
    watch = Watch(InFront("paper", reading=True))
    assert not watch.left(1000)
    watch.here(20)
    assert watch.there(319.9) and not watch.left(319.9)
    assert watch.left(320) and not watch.there(320)


def test_nobody_brings_a_hundred_things_to_the_front_without_a_touch() -> None:
    watch = Watch(InFront("parser"))
    watch.here(0)
    for place in range(MANY - 1):
        assert watch.turn(place / 10, InFront(f"window {place}")) == []
    assert len(watch.until(20)) == MANY - 1 and watch.there(20)
    watch.turn(20, InFront("and one more"))
    assert not watch.there(20) and watch.until(20) == []


# -- a long front ---------------------------------------------------------------------


def test_a_long_front_is_not_carried_along() -> None:
    watch = Watch(InFront("parser", "work"))
    for at in range(0, 1000, 10):
        watch.here(at)
    assert watch.cut(Sitting().home) == [Front("parser", "work", ((0, 990),))]
    assert known(watch, 1010) == [("parser", 990, 1010)]
    assert watch.cut(Sitting().home) == []


def test_a_page_is_carried_along_until_it_is_sure_whose_it_is() -> None:
    watch, home = Watch(InFront("docs", "help")), sitting(("parser", "work", 5)).home
    for at in range(5, 606, 10):
        watch.here(at)
    assert watch.cut(home) == []
    watch.here(606)
    assert watch.cut(home) == [Front("docs", "help", ((5, 606),))]


def test_of_a_front_that_nobody_was_seen_at_there_is_nothing_to_cut() -> None:
    assert Watch(InFront("parser", "work")).cut(Sitting().home) == []
