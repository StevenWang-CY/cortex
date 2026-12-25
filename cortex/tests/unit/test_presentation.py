"""The words and drawings every surface shows are composed here, once."""

from __future__ import annotations

import json
import random
import re
from dataclasses import replace
from datetime import date, datetime
from itertools import pairwise
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from cortex.libs.schemas.views import DayView, MacsView, PickUp, Quieted, Tick
from cortex.link.shared import Pause
from cortex.link.strokes import BREAK_MS
from cortex.scripts import generate_view_contracts as states
from cortex.services.presentation import words
from cortex.services.presentation.day import QUESTION, compose_day, compose_days
from cortex.services.presentation.facts import Begin, Facts, Reading, Stay, Stretch
from cortex.services.presentation.focus import FocusFacts, TaughtFacts, compose_focus
from cortex.services.presentation.hours import at_hour, day_of, next_morning
from cortex.services.presentation.line import edges, tidy
from cortex.services.presentation.quieted import tell_quiet
from cortex.services.presentation.spoken import Silent, Spoken, tell_spoken
from cortex.services.presentation.suggestion import tell
from cortex.services.presentation.words import LOOKED_ON, MINUTE_MS, Calendar

BERLIN = Calendar(ZoneInfo("Europe/Berlin"))
HOUR_MS = 60 * MINUTE_MS


# -- words ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("minutes", "spoken", "short"),
    [
        (0, "less than a minute", "0 min"), (1, "one minute", "1 min"),
        (12, "twelve minutes", "12 min"), (45, "forty-five minutes", "45 min"),
        (60, "one hour", "1 h 00"), (80, "one hour twenty", "1 h 20"),
        (125, "two hours five", "2 h 05"), (-5, "less than a minute", "0 min"),
        (59, "fifty-nine minutes", "59 min"), (62, "one hour", "1 h 00"),
        (63, "one hour five", "1 h 05"), (118, "two hours", "2 h 00"), (121, "two hours", "2 h 00"),
        (142, "two hours twenty", "2 h 20"), (309, "five hours ten", "5 h 10"),
    ],
)
def test_durations(minutes: int, spoken: str, short: str) -> None:
    """Nobody says "two hours one", and a column beside a sentence says the same."""

    assert words.duration(minutes * MINUTE_MS) == spoken
    assert words.short_duration(minutes * MINUTE_MS) == short


def test_sentences() -> None:
    assert words.sentence("  the same  error ") == "The same error."
    assert words.sentence("Really?") == "Really?" and words.sentence("") == ""
    assert words.sentence("undone.") == "Undone." and words.sentence("well-known") == "Well-known."
    assert words.sentence("élan, and more") == "Élan, and more."


@pytest.mark.parametrize("name", ["parser.py, line 88", "iTerm", "npm2", "docs/setup", "me@home", "my_file", "写完"])
def test_a_name_keeps_its_first_letter(name: str) -> None:
    assert words.sentence(name) == f"{name}."


def test_lists_and_numbers() -> None:
    assert words.listed(["a"]) == "a" and words.listed(["a", "b", "c"]) == "a, b and c"
    assert words.count(1, "tab") == "one tab" and words.count(120, "tab") == "120 tabs"


def test_times_the_way_this_person_reads_them() -> None:
    at = int(datetime(2026, 12, 22, 14, 2, tzinfo=BERLIN.zone).timestamp() * 1000)
    twelve = Calendar(BERLIN.zone, hours24=False)
    assert (BERLIN.clock(at), BERLIN.hour(at)) == ("14:02", "14")
    assert (twelve.clock(at), twelve.hour(at)) == ("2:02 pm", "2 pm")
    assert twelve.clock(at - 14 * HOUR_MS) == "12:02 am"
    assert BERLIN.when(at, at) == "at 14:02"
    assert BERLIN.when(at, at + 24 * HOUR_MS) == "yesterday at 14:02"
    assert BERLIN.when(at, at + 72 * HOUR_MS) == "on Tuesday at 14:02"
    assert BERLIN.when(at, at + 400 * HOUR_MS) == "on 22 Dec"


def test_yesterday_is_the_day_before_whenever_it_ended() -> None:
    tuesday = date(2026, 12, 22)
    assert BERLIN.seen_from(date(2026, 12, 21), tuesday) == "yesterday"
    assert BERLIN.seen_from(date(2026, 12, 18), tuesday) == "on Friday"
    assert BERLIN.seen_from(date(2026, 12, 3), tuesday) == "on 3 Dec"


# -- days -------------------------------------------------------------------


@pytest.mark.parametrize(("hours24", "first"), [(True, "8"), (False, "8 am")])
def test_the_day_says_how_its_hours_are_written(hours24: bool, first: str) -> None:
    """A surface that writes an hour of its own does so in the same way."""

    day = compose_day(states.ORDINARY, Calendar(BERLIN.zone, hours24), rev=1)
    assert (day.hours24, day.table.ticks[0].label) == (hours24, first)


def test_working_past_midnight_is_still_today() -> None:
    late = int(datetime(2026, 12, 23, 2, 30, tzinfo=BERLIN.zone).timestamp() * 1000)
    assert day_of(late, BERLIN) == date(2026, 12, 22)
    assert next_morning(late, BERLIN) - late == 90 * MINUTE_MS


def test_the_morning_after_the_clocks_change() -> None:
    """On 28 March 2027 the night in Berlin is an hour short."""

    evening = int(datetime(2027, 3, 27, 22, 0, tzinfo=BERLIN.zone).timestamp() * 1000)
    assert next_morning(evening, BERLIN) - evening == 5 * HOUR_MS


def test_one_person_is_in_one_place() -> None:
    a, b = "a", "b"
    m = MINUTE_MS
    assert tidy([Stay(a, 0, 10 * m), Stay(a, 10 * m, 20 * m)]) == [Stay(a, 0, 20 * m)]
    assert tidy([Stay(a, 0, 10 * m), Stay(b, 8 * m, 20 * m)]) == [Stay(a, 0, 8 * m), Stay(b, 8 * m, 20 * m)]
    assert tidy([Stay(a, 0, 30 * m), Stay(b, 8 * m, 9 * m)]) == [Stay(a, 0, 30 * m)]
    assert tidy([Stay(a, 0, m - 1), Stay(a, 90 * m, 80 * m)]) == []


def test_totals_never_count_a_minute_twice() -> None:
    at = states.at
    stays = [Stay("book", at(9), at(11)), Stay("studio", at(10), at(12))]
    view = compose_day(replace(states.ORDINARY, stays=stays, goal=""), BERLIN, rev=1)
    assert view.detail == "Three hours today."


def spoken_of(*spans: tuple[tuple[int, int], tuple[int, int]], on: str = "book", **more: Any) -> str:
    """What somebody hears of a day with these stays."""

    stays = [Stay(on, states.at(*start), states.at(*end)) for start, end in spans]
    facts = Facts(now=states.at(18), macs=(states.BOOK,), stays=stays)
    return compose_day(replace(facts, **more), BERLIN, rev=1).table.spoken


def test_whoever_listens_hears_at_most_four_spans_and_how_many_there_were() -> None:
    """A day with calls and pauses has a dozen, and nobody can skip a line that is read to them."""

    close = spoken_of(((9, 0), (9, 20)), ((9, 27), (10, 41)), ((10, 50), (11, 0)))
    assert close == "One hour forty-five at the Mac: 9:00 to 11:00."
    many = spoken_of(
        ((9, 0), (9, 30)), ((9, 45), (9, 47)), ((10, 0), (11, 0)), ((11, 30), (11, 35)),
        ((12, 0), (12, 40)), ((14, 0), (14, 3)), ((15, 0), (17, 0)),
    )
    assert many == (
        "Four hours twenty at the Mac: 9:00 to 9:30, 10:00 to 11:00, 12:00 to 12:40, 15:00 to 17:00"
        " and three shorter ones."
    )


def test_whoever_listens_hears_where_that_was() -> None:
    both = (states.BOOK, states.STUDIO)
    one = spoken_of(((9, 0), (10, 0)), on="studio", macs=both)
    assert one == "One hour at Mac Studio: 9:00 to 10:00."
    stays = [Stay("studio", states.at(9), states.at(10)), Stay("book", states.at(10, 2), states.at(11))]
    assert spoken_of(macs=both, stays=stays) == (
        "Two hours at two Macs: 9:00 to 10:00 on Mac Studio and 10:02 to 11:00 on MacBook Pro."
    )


# -- the goal, and what is no work -------------------------------------------


def detail_of(**changed: Any) -> str:
    facts = Facts(
        now=states.at(12), macs=(states.BOOK,), stays=[Stay("book", states.at(9), states.at(12))],
        goal="Fix the login bug", goal_since=states.at(9),
    )
    return compose_day(replace(facts, **changed), BERLIN, rev=1).detail


def test_whoever_takes_up_a_goal_of_the_same_day_has_not_just_begun() -> None:
    before = Stretch(states.at(9), states.at(10, 20))
    assert detail_of(goal_since=states.at(11, 58)) == "Just begun."
    assert detail_of(goal_since=states.at(11, 58), stays=()) == "Just begun.", "the first thing they do"
    assert detail_of(goal_since=states.at(18, day=13), stays=()) == "Nothing yet today."
    assert detail_of(goal_since=states.at(11, 58), goal_before=before) == (
        "One hour twenty on it this morning."
    )
    late = {"now": states.at(17), "stays": [Stay("book", states.at(9), states.at(17))]}
    after_noon = Stretch(states.at(13), states.at(14))
    assert detail_of(goal_since=states.at(16, 58), goal_before=after_noon, **late) == (
        "One hour on it earlier today."
    )
    still_morning = {"now": states.at(11), "stays": [Stay("book", states.at(9), states.at(11))]}
    assert detail_of(goal_since=states.at(10, 58), goal_before=before, **still_morning) == (
        "One hour twenty on it earlier today."
    )


def test_a_goal_of_last_night_was_yesterday_for_whoever_works_past_midnight() -> None:
    before = Stretch(states.at(21, 0, 21), states.at(2, 0))
    evening = {"now": states.at(21), "stays": [Stay("book", states.at(20, 58), states.at(21))]}
    assert detail_of(goal_since=states.at(20, 58), goal_before=before, **evening) == (
        "Last on it yesterday, for five hours."
    )


def test_a_film_counts_to_no_goal() -> None:
    evening = [Stay("book", states.at(9), states.at(12)), Stay("book", states.at(12, 45), states.at(15))]
    film = Stretch(states.at(12, 45), states.at(15))
    assert detail_of(now=states.at(15), stays=evening, asides=(film,)) == (
        "Three hours on it, since 9:00."
    )
    # Whoever has chatted ever since they named it may have named just that.
    chat = Stretch(states.at(11), states.at(12))
    assert detail_of(goal_since=states.at(11), asides=(chat,)) == "Since 11:00."


def test_whoever_touches_nothing_is_not_told_that_they_have_left() -> None:
    """They may be listening to a lecture about it. So it says how far it had come, and until when."""

    assert detail_of(now=states.at(12, 4)) == "Three hours on it, since 9:00."
    assert detail_of(now=states.at(12, 10)) == "Three hours on it, until 12:00."
    film = Stretch(states.at(11), states.at(12))
    assert detail_of(now=states.at(12, 10), asides=(film,)) == "Two hours on it, until 11:00."
    # Of two minutes there is nothing to say, but maybe of what was before them.
    begun = {"now": states.at(12, 10), "goal_since": states.at(11, 58)}
    assert detail_of(**begun) == "Since 11:58."
    before = Stretch(states.at(9), states.at(10, 20))
    assert detail_of(goal_before=before, **begun) == "One hour twenty on it this morning."


def test_nobody_is_told_that_they_work_while_they_watch_a_film() -> None:
    film = Stretch(states.at(13), states.at(15))
    stays = [Stay("book", states.at(9), states.at(12)), Stay("book", states.at(13), states.at(15))]
    facts = Facts(now=states.at(15), macs=(states.BOOK,), stays=stays, asides=(film,))
    assert compose_day(facts, BERLIN, rev=1).title == "Here since 13:00."
    looked = Stretch(states.at(13), states.at(13, 50))
    assert compose_day(replace(facts, asides=(looked,)), BERLIN, rev=1).title == "Working since 13:00."


# -- past four in the morning -------------------------------------------------


def at_night(now: int, end: int, **changed: Any) -> DayView:
    """Somebody began at half past one on Tuesday, which is still Monday, and worked until then."""

    facts = Facts(
        now=now, macs=(states.BOOK, states.STUDIO), stays=[Stay("book", states.at(1, 30), end)],
        goal="Migrate the database", goal_since=states.at(1, 30),
    )
    return compose_day(replace(facts, **changed), BERLIN, rev=1)


def test_nobodys_evening_ends_at_four_while_they_work() -> None:
    now = states.at(4, 10)
    view = at_night(now, now)
    assert (view.title, view.detail) == ("Migrate the database", "Two hours forty on it, since 1:30.")
    assert (view.day, view.date) == ("2026-12-21", "Monday 21 December")
    [stroke] = view.table.strokes
    assert (stroke.start, stroke.end, view.table.now) == (states.at(1, 30), now, now)
    assert view.table.start < stroke.start and now < view.table.end
    assert view.until == now + BREAK_MS, "from then on it is Tuesday"
    assert at_night(now, now, goal="").title == "Working since 1:30."


def test_once_they_have_had_a_break_another_day_has_begun() -> None:
    view = at_night(states.at(4, 16), states.at(4, 10), goal="")
    assert (view.title, view.detail) == (QUESTION, "You stopped at 4:10.")
    assert (view.day, view.table.strokes) == ("2026-12-22", ())
    assert view.until == states.at(4, day=23)
    assert [day.date for day in view.week] == ["2026-12-21"]


def test_shortly_before_four_a_document_holds_until_there_would_have_been_a_break() -> None:
    assert at_night(states.at(3, 58), states.at(3, 58)).until == states.at(4, 3)
    assert at_night(states.at(3, 40), states.at(3, 40)).until == states.at(4)


def test_what_was_said_after_four_stands_on_the_line_of_that_night_alone() -> None:
    marks = [("book", states.at(4, 5)), ("book", states.at(9))]
    stays = [Stay("book", states.at(1, 30), states.at(4, 10)), Stay("book", states.at(9), states.at(10))]
    facts = Facts(now=states.at(10), macs=(states.BOOK,), stays=stays, marks=marks)
    tuesday, monday = compose_days(facts, BERLIN).days
    assert [mark.at for mark in monday.table.marks] == [states.at(4, 5)]
    assert [mark.at for mark in tuesday.table.marks] == [states.at(9)]
    assert [mark.said for mark in tuesday.table.marks] == ["Cortex spoke at 9:00."]


def test_a_night_that_goes_on_at_the_other_mac_is_one() -> None:
    stays = [Stay("book", states.at(1, 30), states.at(4, 10)), Stay("studio", states.at(4, 14), states.at(5))]
    [monday] = compose_days(
        Facts(now=states.at(5), macs=(states.BOOK, states.STUDIO), stays=stays), BERLIN
    ).days
    assert (monday.date, monday.label, len(monday.table.strokes)) == ("2026-12-21", "Today", 2)


def test_a_day_that_was_ended_after_four_is_that_of_the_night() -> None:
    until = states.at(4, day=23)
    over = Quieted(kind="day", until=until, title="Done for today")
    view = at_night(states.at(9), states.at(4, 10), quieted=over, stopped=states.at(4, 10))
    assert (view.title, view.detail) == ("Done for today.", "Two hours forty, from 1:30 to 4:10.")
    assert (view.day, view.until, len(view.table.strokes)) == ("2026-12-21", until, 1)


# -- a day that was stopped ---------------------------------------------------


def paused(now: int, since: int, until: int | None = None, *, calendar: Calendar = BERLIN, **changed: Any) -> DayView:
    """The ordinary day, on which somebody was at a Mac until 15:27, and then a pause."""

    quieted = tell_quiet(Pause("pause", since, until), now, calendar)
    facts = replace(states.ORDINARY, now=now, stopped=since, quieted=quieted)
    return compose_day(replace(facts, **changed), calendar, rev=1)


def test_time_stands_still_in_a_pause() -> None:
    """So nothing is told anew, and nothing drawn, before it is over."""

    since, until = states.at(15, 30), states.at(16, 32)
    first = paused(since, since, until)
    assert (first.table.now, first.table.agreed) == (since, Tick(at=until, label="16:32"))
    assert [paused(states.at(*now), since, until) == first for now in ((15, 31), (16, 0), (16, 31))] == [True] * 3
    assert paused(since, since, until, calendar=replace(BERLIN, hours24=False)).table.agreed == Tick(
        at=until, label="4:32 pm"
    )


def test_so_it_does_once_the_day_was_ended() -> None:
    over = Quieted(kind="day", until=states.at(4, day=23), title="Done for today")
    evening = replace(states.ORDINARY, now=states.at(18, 41), stopped=states.at(18, 41), quieted=over)
    first, later = (compose_day(replace(evening, now=now), BERLIN, rev=1) for now in (evening.now, states.at(23)))
    assert first == later and (first.table.now, first.table.agreed) == (states.at(18, 41), None)


@pytest.mark.parametrize(("until", "last"), [((16, 0), 18), ((18, 0), 18), ((18, 50), 20), ((23, 30), 24), ((4, 0, 23), 28)])
def test_the_hours_reach_as_far_as_the_end_of_a_pause(until: tuple[int, ...], last: int) -> None:
    table = paused(states.at(15, 30), states.at(15, 30), states.at(*until)).table
    assert table.agreed is not None and table.agreed.at == states.at(*until) <= table.end
    assert table.end == at_hour(date(2026, 12, 22), last, BERLIN)


@pytest.mark.parametrize("until", [None, (4, 1, 23), (9, 0, 23)])
def test_an_end_that_is_not_on_this_day_is_not_drawn(until: tuple[int, ...] | None) -> None:
    table = paused(states.at(15, 30), states.at(15, 30), until and states.at(*until)).table
    assert table.agreed is None and table.end == states.at(18)


def test_a_pause_from_another_mac_begins_where_the_line_ends() -> None:
    """This one has heard of it seven minutes later, and nobody goes on after the first bar."""

    assert paused(states.at(15, 40), states.at(15, 20)).table.now == states.at(15, 27)
    assert paused(states.at(15, 40), states.at(15, 20), states.at(15, 25)).table.agreed is None


@pytest.mark.parametrize(("since", "now", "seen"), [
    ((16, 30, 18), (9, 0, 21), "Monday 21 December"), ((23, 50, 17), (8, 30, 18), "Friday 18 December"),
    ((1, 30, 18), (6, 30, 18), "Friday 18 December"),
])  # fmt: skip
def test_a_pause_that_goes_on_the_next_morning_is_on_that_day(
    since: tuple[int, ...], now: tuple[int, ...], seen: str
) -> None:
    """It holds from the first hour on, and nothing of the day has begun."""

    before = [stay for stay in states.ORDINARY.stays if stay.end <= states.at(*since)]
    view = paused(states.at(*now), states.at(*since), stays=before)
    assert (view.title, view.date, view.table.strokes) == ("Paused.", seen, ())
    assert view.table.now == view.table.start == states.at(8, day=now[2]) and view.table.agreed is None


@pytest.mark.parametrize(("until", "first", "is_drawn"), [
    ((9, 30, 18), 8, True), ((7, 30, 18), 6, True), ((9, 30, 19), 8, False),
])  # fmt: skip
def test_until_the_next_morning_is_until_a_time_on_that_day(
    until: tuple[int, ...], first: int, is_drawn: bool
) -> None:
    before = [stay for stay in states.ORDINARY.stays if stay.end <= states.at(18, day=17)]
    table = paused(states.at(7, day=18), states.at(18, day=17), states.at(*until), stays=before).table
    assert table.now == table.start == states.at(first, day=18)
    assert table.agreed == (Tick(at=states.at(*until), label=f"{until[0]}:30") if is_drawn else None)


def test_whoever_looks_before_anything_was_recorded_sees_the_hour_they_are_at() -> None:
    now = states.at(6, 31)
    table = compose_day(replace(states.ORDINARY, now=now, stays=states.PAST, marks=()), BERLIN, rev=1).table
    assert (table.start, table.now) == (states.at(6), now)


def test_every_document_says_until_when_it_is_todays() -> None:
    for name, view in states.days().items():
        assert view.until is not None, name


def test_six_minutes_to_the_other_mac_are_no_break_and_five_at_the_same_are_one() -> None:
    def title(away: int, back: str) -> str:
        begins = states.at(10, 0) + away * MINUTE_MS
        stays = [Stay("book", states.at(9), states.at(10)), Stay(back, begins, states.at(11))]
        facts = Facts(now=states.at(11), macs=(states.BOOK, states.STUDIO), stays=stays)
        return compose_day(facts, BERLIN, rev=1).title

    assert title(4, "book") == title(6, "studio") == title(9, "studio") == "Working since 9:00."
    assert title(5, "book") == "Working since 10:05."
    assert title(10, "studio") == "Working since 10:10."


def test_a_past_day_shows_where_cortex_spoke_on_it_and_no_other_day_does() -> None:
    marks = [("book", states.at(9, 0, 21)), ("book", states.at(9, 0))]
    days = compose_days(replace(states.ORDINARY, marks=marks), BERLIN, limit=3).days
    assert [[mark.at for mark in day.table.marks] for day in days] == [
        [states.at(9, 0)], [states.at(9, 0, 21)], [],
    ]


def test_all_that_a_page_shows_lies_between_its_edges_and_nothing_that_another_one_shows() -> None:
    """Also for whoever works through a night, or through two. That is what goes when a day is
    erased."""

    nights = 0
    for seed in range(150):
        dice, now = random.Random(seed), states.at(9, day=8)
        stays, marks = [], []
        while now < states.at(9):
            now += round(dice.choice((0, 2, 4, 6, 12, 45, 240, 600)) * MINUTE_MS * dice.uniform(1, 1.3))
            end = now + round(dice.choice((0.5, 3, 20, 90, 300, 900)) * MINUTE_MS)
            stays.append(Stay(dice.choice(("book", "studio")), now, end))
            marks.append((dice.choice(("book", "studio")), dice.randint(now, end + 9 * MINUTE_MS)))
            now = max(now, end - dice.choice((0, 0, 1)) * MINUTE_MS)
        facts = Facts(now=now, macs=(states.BOOK, states.STUDIO), stays=stays, marks=marks)
        pages = compose_days(facts, BERLIN, limit=30).days
        for page in pages:
            day = date.fromisoformat(page.date)
            first, until = edges(day, stays, BERLIN)
            assert all(first <= stroke.start and stroke.end < until for stroke in page.table.strokes)
            assert {mark.at for mark in page.table.marks} == {at for _, at in marks if first <= at < until}
            for other in pages:
                assert other is page or not any(
                    stroke.start < until and first < stroke.end for stroke in other.table.strokes
                ), seed
            nights += first > at_hour(day, 4, BERLIN)
    assert nights > 50


def test_paging_through_the_days() -> None:
    first = compose_days(states.ORDINARY, BERLIN, limit=2)
    second = compose_days(states.ORDINARY, BERLIN, before=first.before, limit=2)
    assert [day.label for day in first.days] == ["Today", "Monday"]
    assert [day.label for day in second.days] == ["Friday", "Thursday"]
    assert first.days[0].table.start % HOUR_MS == second.days[0].table.start % HOUR_MS
    spans = {day.table.end - day.table.start for day in (*first.days, *second.days)}
    assert len(spans) == 1, "all days are drawn on one scale"


# -- the weight of the line --------------------------------------------------


def worked(undivided: float, **changed: Any) -> Facts:
    """Three hours at this Mac, which ended an hour ago, all of them alike."""

    begin, end, five = states.at(9), states.at(12), 5 * MINUTE_MS
    facts = Facts(
        now=states.at(13), macs=(states.BOOK,), stays=[Stay("book", begin, end)],
        readings=[Reading(moment + five, undivided) for moment in range(begin, end, five)],
    )
    return replace(facts, **changed)


def weight_of(facts: Facts) -> tuple[int, ...]:
    (stroke,) = compose_day(facts, BERLIN, rev=1).table.strokes
    return stroke.weight


def test_the_line_is_heavier_where_the_time_was_undivided() -> None:
    assert set(weight_of(worked(1.0))) == {100}
    assert set(weight_of(worked(0.75))) == {50}
    # As usual, divided, and nobody knows: all of them are an even line.
    assert weight_of(worked(0.5)) == ()
    assert weight_of(worked(0.1)) == ()
    assert weight_of(worked(1.0, readings=())) == ()


def test_time_that_nobody_knows_anything_about_makes_it_lighter() -> None:
    known = worked(1.0)
    half = replace(known, readings=known.readings[::2])

    weight = weight_of(half)
    assert 45 <= sum(weight) / len(weight) <= 55 and max(weight) < 70


def test_one_undivided_hour_comes_and_goes_gently() -> None:
    hour = [one for one in worked(1.0).readings if states.at(10) < one.at <= states.at(11)]
    weight = weight_of(worked(1.0, readings=hour))
    steps = [abs(after - before) for before, after in pairwise(weight)]

    assert weight[0] == weight[-1] == 0 and max(weight) == 100
    assert max(steps) <= 45, "no step that looks like a mistake"
    assert weight == tuple(reversed(weight))


def test_a_stay_of_a_few_minutes_is_even() -> None:
    """No whole five minutes by the clock lie in it."""

    begin = states.at(9, 1)
    short = worked(1.0, stays=[Stay("book", begin, begin + 7 * MINUTE_MS)])
    assert weight_of(short) == ()


def test_the_last_quarter_of_an_hour_weighs_nothing_yet() -> None:
    facts = worked(1.0, now=states.at(12))
    weight = weight_of(facts)
    apart = 3 * 60 / (len(weight) - 1)
    ago = [round(180 - n * apart) for n in range(len(weight))]

    assert [w for w, minutes in zip(weight, ago, strict=True) if minutes <= 15] == [0, 0, 0, 0]
    assert all(w == 100 for w, minutes in zip(weight, ago, strict=True) if minutes >= 40)
    # On another day it has settled everywhere.
    (day,) = compose_days(replace(facts, now=states.at(9, day=23)), BERLIN).days
    assert set(day.table.strokes[0].weight) == {100}


def test_a_day_that_somebody_has_ended_has_all_its_weight() -> None:
    """There is nothing left that they could watch, and this is when they look at it."""

    facts = worked(1.0, now=states.at(12, 5), stopped=states.at(12))
    ended = replace(facts, quieted=states.DONE)
    assert set(weight_of(ended)) == {100}
    (today,) = compose_days(ended, BERLIN).days
    assert set(today.table.strokes[0].weight) == {100}, "and Days says the same"
    paused = weight_of(replace(facts, quieted=states.PAUSED))
    assert paused[-1] == 0 and paused[0] == 100, "after a pause it goes on"


def test_no_other_mac_is_told_and_none_is_spoken_for() -> None:
    facts = worked(1.0, macs=(states.BOOK, states.STUDIO))
    elsewhere = replace(facts, stays=[Stay("studio", states.at(9), states.at(12))])

    assert weight_of(facts)
    assert weight_of(elsewhere) == ()


def test_two_stretches_are_underlined_and_told() -> None:
    parts = (
        Stretch(states.at(9, 0), states.at(9, 20), "the same error"),
        Stretch(states.at(10, 0), states.at(10, 5), "three failed attempts"),
        Stretch(states.at(11, 0), states.at(11, 30), "hard going, as you said"),
        Stretch(states.at(11, 0, 21), states.at(11, 50, 21), "yesterday"),
    )
    table = compose_day(worked(0.5, hard=parts), BERLIN, rev=1).table

    assert [part.text for part in table.underlined] == [
        "the same error", "hard going, as you said",
    ]
    assert table.spoken == (
        "Three hours at the Mac: 9:00 to 12:00. Hard going from 9:00 to 9:20: the same error."
        " Hard going, as you said, from 11:00 to 11:30."
    )


def test_what_was_forgotten_is_not_told_by_its_underline() -> None:
    """Somebody forgets their work from ten on. The stretches may still be there for a moment."""

    facts = worked(
        1.0, pieces=(Stretch(states.at(9, 20), states.at(11, 30)),),
        hard=(
            Stretch(states.at(9, 50), states.at(10, 20), "three failed attempts"),
            Stretch(states.at(11, 0), states.at(11, 45), "the same error for forty-five minutes"),
        ),
    )
    left = replace(facts, stays=(Stay("book", states.at(9), states.at(10)),))
    table = compose_day(left, BERLIN, rev=1).table

    assert [(part.start, part.end, part.text) for part in table.underlined] == [
        (states.at(9, 50), states.at(10), "three failed attempts"),
    ]
    assert table.spoken == (
        "One hour at the Mac: 9:00 to 10:00. With one thing from 9:20 to 10:00."
        " Hard going from 9:50 to 10:00: three failed attempts."
    )
    nothing = compose_day(replace(facts, stays=()), BERLIN, rev=1).table
    assert not nothing.underlined and "hard" not in nothing.spoken and "one piece" not in nothing.spoken


def test_a_running_day_has_one_sentence() -> None:
    """In how many pieces it was, and on how many Macs, is in the drawing."""

    now, piece = states.at(12), (Stretch(states.at(10), states.at(12)),)
    here = worked(1.0, now=now, goal="the parser", goal_since=states.at(11), pieces=piece)
    assert compose_day(here, BERLIN, rev=1).detail == "One hour on it, since 11:00."
    two = replace(
        here, goal="", macs=(states.BOOK, states.STUDIO),
        stays=[*here.stays, Stay("studio", states.at(8), states.at(9))],
    )
    view = compose_day(two, BERLIN, rev=1)
    assert (view.title, view.detail) == ("Working since 8:00.", "Four hours today.")


@pytest.mark.parametrize(("minutes", "passed", "title", "detail"), [
    (0, 0, QUESTION, "You stopped yesterday at 18:00."),
    (9, 0, QUESTION, "Working since 9:00."), (9, 30, QUESTION, "On a break since 9:09."),
    (10, 0, "Working since 9:00.", "Ten minutes today."),
    (10, 30, "On a break since 9:10.", "Ten minutes today."),
])
def test_without_a_goal_the_day_asks_for_one_until_there_is_something_to_say(
    minutes: int, passed: int, title: str, detail: str
) -> None:
    begin, before = states.at(9), Stay("book", states.at(17, 0, 21), states.at(18, 0, 21))
    end = begin + minutes * MINUTE_MS
    facts = replace(worked(1.0), now=end + passed * MINUTE_MS, stays=[before, Stay("book", begin, end)])
    view = compose_day(facts, BERLIN, rev=1)
    assert (view.title, view.detail, view.asks) == (title, detail, title == QUESTION)


def test_the_first_day_of_all_says_what_will_come() -> None:
    view = compose_day(replace(worked(1.0), stays=()), BERLIN, rev=1)
    assert (view.title, view.detail) == (QUESTION, "Your day will draw itself here.")


@pytest.mark.parametrize("change", [
    {"goal": "the parser"}, {"hide_words": True}, {"quieted": Quieted(kind="pause", title="Paused")},
    {"quieted": Quieted(kind="day", title="Done for today")},
])
def test_nobody_is_asked_who_could_not_answer_or_has(change: Any) -> None:
    asked = replace(worked(1.0), stays=(), goal="")
    assert compose_day(asked, BERLIN, rev=1).asks
    assert not compose_day(replace(asked, **change), BERLIN, rev=1).asks


def test_an_ended_day_is_told_in_two_facts_at_most() -> None:
    over = Quieted(kind="day", title="Done for today")
    facts = worked(
        1.0, quieted=over,
        pieces=(Stretch(states.at(9), states.at(9, 41)), Stretch(states.at(10), states.at(11, 5))),
        hard=(
            Stretch(states.at(9, 41), states.at(10), "four failed attempts"),
            Stretch(states.at(11, 5), states.at(11, 32), "the same error"),
        ),
    )

    def told(**changed: Any) -> tuple[str, ...]:
        return compose_day(replace(facts, **changed), BERLIN, rev=1).told

    assert told() == (
        "With one thing for one hour five, from 10:00.",
        "Hard going from 11:05 to 11:32: the same error.",
    )
    assert told(quieted=None) == () == told(hide_words=True)
    # What is missing is not mentioned.
    short = (Stretch(states.at(9), states.at(9, 39)),)
    assert told(pieces=short, hard=()) == ()
    # Somebody has set the clock back for a while, and right again.
    stays = Stay("book", states.at(9), states.at(12)), Stay("book", states.at(13), states.at(13, 30))
    all_day = (Stretch(states.at(9), states.at(13, 30)),)
    assert told(stays=stays, pieces=all_day, hard=()) == (
        "With one thing for three hours thirty, from 9:00.",
    )


def test_whoever_has_ended_the_day_is_offered_no_more_work() -> None:
    ended = replace(states.ORDINARY, quieted=Quieted(kind="day", title="Done for today"))
    pausing = replace(states.ORDINARY, quieted=Quieted(kind="pause", title="Paused"))
    view, paused = (compose_day(facts, BERLIN, rev=1) for facts in (ended, pausing))
    assert view.pick_up == () and view.continue_from is None
    assert paused.pick_up and paused.continue_from


def test_where_tomorrow_begins_is_offered_when_the_day_is_over() -> None:
    over = Quieted(kind="day", title="Done for today")
    facts = worked(1.0, quieted=over, begin=Begin("file", "parser.py, line 88"))

    def offered(**changed: Any) -> PickUp | None:
        return compose_day(replace(facts, **changed), BERLIN, rev=1).begin

    assert offered() == PickUp(id="file", title="parser.py, line 88", detail="Begin tomorrow here")
    chosen = offered(begin=Begin("file", "parser.py, line 88", chosen=True))
    assert chosen is not None and (chosen.title, chosen.note) == ("parser.py, line 88", "Tomorrow begins here")
    assert offered(quieted=None) is None and offered(hide_words=True) is None


def test_a_goal_from_an_earlier_day_says_when_that_was() -> None:
    before = Stretch(states.at(13, 40, 18), states.at(14, 50, 18))
    facts = worked(1.0, now=states.at(12), goal="the parser", goal_since=states.at(11, 58), goal_before=before)

    def detail(**changed: Any) -> str:
        return compose_day(replace(facts, **changed), BERLIN, rev=1).detail

    assert detail() == "Last on it on Friday, for one hour ten."
    assert detail(stays=()) == "Last on it on Friday, for one hour ten."
    moment = Stretch(before.start, before.start + 9 * MINUTE_MS)
    assert detail(goal_before=moment) == "Just begun.", "hardly worth remembering"


def test_whoever_sees_a_shared_screen_learns_when_and_nothing_else() -> None:
    facts = worked(
        1.0, pieces=(Stretch(states.at(9), states.at(12)),),
        hard=(Stretch(states.at(9), states.at(10), "three failed attempts"),),
    )
    told = compose_day(facts, BERLIN, rev=1).table
    shared = compose_day(replace(facts, hide_words=True), BERLIN, rev=1).table

    assert told.spoken == (
        "Three hours at the Mac: 9:00 to 12:00. With one thing from 9:00 to 12:00."
        " Hard going from 9:00 to 10:00: three failed attempts."
    )
    assert shared.spoken == "Three hours at the Mac: 9:00 to 12:00."
    assert not shared.underlined and not shared.strokes[0].weight


@pytest.mark.parametrize("kind", [None, "quiet", "pause", "day"])
def test_nothing_private_is_in_a_document_that_others_may_see(kind: Any) -> None:
    """It is left out where it is made, so it cannot be drawn by mistake."""

    private = ("parser", "Mac Studio", "MacBook", "arXiv", "three failed")
    title = "Done for today" if kind == "day" else "Paused until 16:32"
    quieted = kind and Quieted(kind=kind, title=title, detail="From Mac Studio.")
    facts = replace(
        states.ORDINARY, quieted=quieted,
        begin=Begin("file", "parser.py, line 88"), recent_goals=("the parser",),
        goal_before=Stretch(states.at(9, 0, 18), states.at(11, 0, 18)),
        pieces=(Stretch(states.at(9), states.at(12)),),
        hard=(Stretch(states.at(9), states.at(10), "three failed attempts"),),
    )

    def everything(facts: Facts) -> str:
        day, days = compose_day(facts, BERLIN, rev=1), compose_days(facts, BERLIN)
        return f"{day.model_dump_json()} {days.model_dump_json()}"

    assert any(word in everything(facts) for word in private)
    hidden = replace(facts, hide_words=True)
    said, day = everything(hidden), compose_day(hidden, BERLIN, rev=1)
    assert not [word for word in private if word in said]
    assert day.hide_words and day.table.strokes and len(day.table.lanes) == len(facts.macs)
    if kind in (None, "quiet"):
        assert (day.title, day.detail) == LOOKED_ON and not day.title_is_goal
    else:
        assert day.title == ("Done for today." if kind == "day" else "Paused until 16:32.")


# -- suggestions ------------------------------------------------------------


def test_nothing_is_claimed_that_did_not_happen() -> None:
    views = states.suggestions()
    for name in ("working", "taking back", "uncertain", "proposed"):
        text = f"{views[name].title} {views[name].text}"
        assert "Done" not in text and "Undone" not in text and "Nothing changed" not in text
    assert views["left in place"].title == "Undone, except one tab."
    assert views["uncertain"].main is not None


def test_undo_is_offered_only_while_it_works() -> None:
    """And the time beside it says until when, however long it has been there."""

    now = states.at(15, 28)
    done = tuple(replace(step, state="done") for step in states.STORY.steps)
    story = replace(states.STORY, agreed=True, steps=done, ends=now + 90_000)
    offers = [tell(story, now + after, BERLIN, rev=1) for after in (0, 45_000, 90_000)]
    assert [(view.main is not None, view.note) for view in offers] == [
        (True, "until 15:29"), (True, "until 15:29"), (False, ""),
    ]


def test_the_place_is_shown_whatever_the_suggestion_calls_it() -> None:
    step = states.suggestions()["proposed"].steps[0]
    assert step.where == "docs.python.org"


# -- all of them ------------------------------------------------------------


_QUOTED = {"words", "reply"}
"""What went to Claude, or would, and what came back. It stands there letter for letter."""


def _texts(value: Any) -> list[str]:
    """All that Cortex says in its own words."""

    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for name, item in value.items() if name not in _QUOTED for text in _texts(item)]
    return [text for item in value for text in _texts(item)] if isinstance(value, list) else []


def test_the_contracts_are_up_to_date() -> None:
    for path, text in states.outputs().items():
        assert path.read_text(encoding="utf-8") == text, f"{path.name}: run generate_view_contracts"


def test_one_highlight_and_one_voice() -> None:
    documents = json.loads(states.outputs()[states.CONTRACTS / "views.json"])
    forbidden = re.compile(
        r"\b(interventions?|daemon|devices?|peers?|nodes?|LLM|overwhelm\w*|stress\w*|strain\w*"
        r"|successfully|oops|error code)\b|!$",
        re.IGNORECASE,
    )
    for group, views in documents.items():
        for name, view in views.items():
            marked = [c for c in (view.get("main"), *(view.get("asides") or [])) if c and c["marked"]]
            assert len(marked) <= 1, f"{group}/{name}"
            for text in _texts(view):
                assert not forbidden.search(text), f"{group}/{name}: {text}"
                assert "  " not in text and " ." not in text, f"{group}/{name}: {text}"


# -- focus and strain -------------------------------------------------------


def test_the_page_says_what_is_true_now_and_what_makes_it_hard() -> None:
    views = states.focus()
    assert views["with one thing"].title == "With one thing since 14:20."
    assert views["hard going"].text == "The same error for thirty-seven minutes."
    said = views["said so"]
    assert said.how is not None and said.how.said is not None and said.how.said.word == "hard"
    assert said.how.text == "Hard going, you said at 15:12. That holds until about 17:15."
    here = views["one of several Macs"].how
    assert here is not None and here.text == (
        "If it was hard going, Cortex helps sooner on this Mac for two hours, and offers a break earlier."
    )
    later = views["said so a while ago"].how
    assert later is not None and later.said is None and later.answers, "it can be said anew"
    easy = views["said that it was easy"].how
    assert easy is not None and easy.text == "Easy, you said at 15:12."
    assert views["two are silent"].silent.startswith("Chrome and VS Code aren’t connected")
    assert views["with one thing"].usual_note == "Your usual day, heavier where you stay with one thing."


def test_no_fact_stands_on_the_page_twice() -> None:
    views = states.focus()
    open_ = views["nobody says what is open"]
    assert (open_.title, open_.connect) == ("Chrome isn’t connected.", "Connect Chrome")
    assert open_.silent == "", "the title says it, and the button belongs to that"
    both = FocusFacts(now=states.at(15), unknown="not told", front="Chrome", silent=("VS Code", "Chrome"))
    view = compose_focus(both, BERLIN, rev=1)
    assert (view.silent, view.connect) == ("", "Connect Chrome"), "the one that the title names"
    said = views["said so"]
    assert said.text == "" and said.how is not None and "15:12" in said.how.text
    elsewhere = FocusFacts(
        now=states.at(15), unknown="not told", front="Safari", silent=("Chrome",)
    )
    assert compose_focus(elsewhere, BERLIN, rev=1).silent.startswith("Chrome isn’t connected")


def test_after_a_day_of_work_nobody_reads_that_it_takes_a_few_minutes_of_it() -> None:
    little = FocusFacts(now=states.at(16), unknown="too little seen")

    def says(**known: Any) -> tuple[str, str]:
        view = compose_focus(replace(little, **known), BERLIN, rev=1)
        return view.title, view.text

    assert says() == ("Nothing to say yet.", "It takes a few minutes of work.")
    assert says(last=states.at(14, 36)) == (
        "With one thing until 14:36.", "In the last minutes too little was seen."
    )
    assert says(mostly="Safari") == (
        "Nothing to say yet.",
        "Most of today was in Safari, which doesn’t say what is in it.",
    )
    assert says(mostly="Safari", last=states.at(11, 55)) == (
        "With one thing until 11:55.",
        "Since then you were mostly in Safari, which doesn’t say what is in it.",
    )


def test_what_was_learned_is_said_once_it_has_proven_itself_and_their_own_word_goes_before_it() -> None:
    now = states.at(15, 12)
    known = FocusFacts(now=now, since=states.at(14, 20), looks_hard=states.at(15))

    def says(facts: FocusFacts) -> str:
        return compose_focus(facts, BERLIN, rev=1).text

    guess = "This looks like one of your hard half hours."
    assert says(known) == guess
    assert says(replace(known, hard="the same error for six minutes")) == "The same error for six minutes."
    for word in ("easy", "usual", "hard"):
        assert says(replace(known, said=(word, now - MINUTE_MS))) == "", "whoever has said it knows better"


@pytest.mark.parametrize(("taught", "said"), [
    (TaughtFacts(), "Nothing yet. After twenty answers Cortex begins to guess, and keeps that to itself"
     " until it is right often enough."),
    (TaughtFacts(told=1), "One answer so far. After twenty answers"),
    (TaughtFacts(told=19), "Nineteen answers so far. After twenty answers"),
    (TaughtFacts(told=21), "Twenty-one answers so far."),
    (TaughtFacts(40, False, 40, 24, 22), "It can’t tell yet. Of your last forty answers it would have"
     " guessed twenty-four, and a simple rule twenty-two. That may be luck, so it says nothing."),
    (TaughtFacts(40, False, 40, 20, 22, "too early"), "It can’t tell yet. Of your last forty answers it"
     " would have guessed twenty, and a simple rule twenty-two. So it says nothing. Whether the camera"
     " helps with that, nobody can say yet."),
    (TaughtFacts(131, True, 100, 69, 58, "helps"), "It has learned to tell. Of your last 100 answers it"
     " would have guessed sixty-nine, and a simple rule fifty-eight. When a half hour looks hard, a"
     " break is offered sooner. The camera helps with that."),
    (TaughtFacts(240, True, 100, 57, 58, "adds nothing"), "It has learned to tell. Of your last 100"
     " answers a simple rule would have guessed as many as Cortex. If that goes on, it falls silent. When a half"
     " hour looks hard, a break is offered sooner. The camera hasn’t helped with that so far."),
])  # fmt: skip
def test_how_well_it_does_is_said_in_numbers_and_beside_a_simple_rule(taught: TaughtFacts, said: str) -> None:
    learned = compose_focus(FocusFacts(now=states.at(12), taught=taught), BERLIN, rev=1).learned
    assert learned is not None and f"{learned.title} {learned.text}".startswith(said)


def test_nobody_is_called_focused_divided_or_stressed() -> None:
    about_a_mind = re.compile(
        r"\b(focus(ed)?|distract\w*|divided|stress\w*|tired|productive|attention|concentrat\w*)\b",
        re.IGNORECASE,
    )
    for name, view in (*states.focus().items(), *states.camera().items()):
        for text in _texts(view.model_dump(mode="json")):
            assert not about_a_mind.search(text), (name, text)


def test_switched_off_leaves_nothing_but_the_word_for_it() -> None:
    off = states.focus()["switched off"]
    assert off.title == "Switched off." and not off.on
    assert (off.usual, off.how, off.learned, off.usual_note) == (None, None, None, "")


def test_the_usual_day_is_one_line_with_a_gap_where_they_are_away() -> None:
    table = states.focus()["with one thing"].usual
    assert table is not None and [lane.label for lane in table.lanes] == [""]
    clock = [(BERLIN.clock(stroke.start), BERLIN.clock(stroke.end)) for stroke in table.strokes]
    assert clock == [("8:30", "12:30"), ("13:30", "18:00")]
    for stroke in table.strokes:
        assert len(stroke.weight) == (stroke.end - stroke.start) // (30 * MINUTE_MS) + 1
    assert max(table.strokes[0].weight) > 50 and table.now is None
    assert table.spoken == (
        "On a usual day you work from 8:30 to 12:30 and 13:30 to 18:00."
        " You stay with one thing most around 10:30."
    )
    empty = states.focus()["nothing yet"].usual
    assert empty is not None and not empty.strokes and empty.lanes


def test_a_usual_night_goes_on_after_midnight() -> None:
    late = [(22 * 60, 0.7), (22 * 60 + 30, 0.7), (23 * 60, 0.8), (23 * 60 + 30, 0.9), (0, 0.6), (30, 0.5)]
    table = compose_focus(FocusFacts(now=states.at(12), usual=late), BERLIN, rev=1).usual
    assert table is not None
    (stroke,) = table.strokes
    assert (BERLIN.clock(stroke.start), BERLIN.clock(stroke.end)) == ("22:00", "1:00")
    assert table.end >= stroke.end
    assert [tick.label for tick in table.ticks] == ["8", "12", "16", "20", "0"]


def test_a_press_on_the_line_finds_the_fact_first() -> None:
    parts = compose_day(states.ORDINARY, BERLIN, rev=1).table.parts
    assert [part.said for part in parts if part.told] == [
        "8:41 to 9:08 was hard going: the same error.",
        "9:14 to 10:08, with one thing.", "14:20 to 15:27, with one thing.",
    ]
    assert [[word.word for word in part.words] for part in parts if part.told] == [
        ["easy"], ["not one thing", "hard"], ["not one thing", "hard"],
    ]
    hours = [part for part in parts if not part.told]
    assert hours and all(part.words[0].word == "hard" for part in hours)
    here = compose_day(states.ORDINARY, BERLIN, rev=1).table
    lanes = {n for n, lane in enumerate(here.lanes) if lane.here}
    assert len(hours) == len([stroke for stroke in here.strokes if stroke.lane in lanes])
    assert not compose_day(replace(states.ORDINARY, hide_words=True), BERLIN, rev=1).table.parts
    assert not any(day.table.parts for day in compose_day(states.ORDINARY, BERLIN, rev=1).week)
    assert compose_days(states.ORDINARY, BERLIN, limit=1).days[0].table.parts == parts


def test_the_camera_says_whether_it_is_open_and_what_stands_in_the_way() -> None:
    views = states.camera()
    said = {name: (view.title, view.text) for name, view in views.items()}
    assert said["closed"] == ("The camera is closed.", "It opens only when you ask for it.")
    assert said["it has looked"][1] == "It has looked twice today, last at 14:20."
    assert said["on a call"] == ("The camera is closed.", "You are on a call.")
    assert said["resting"] == ("The camera rests.", "On battery it opens for one minute in five.")
    assert said["no camera"] == ("This Mac has no camera.", "")
    assert [name for name, view in views.items() if view.open] == [
        "it sees them", "a day of it", "the first day", "eyes closed more than usual",
        "a day of the pulse alone", "looking elsewhere",
        "the first minutes", "nobody to be seen", "too dark to say",
    ]


def test_beside_the_switches_stands_what_macos_says_and_which_camera_it_is() -> None:
    look = {name: view.look for name, view in states.camera().items()}
    assert look["never asked"].note == "macOS will ask you first."
    assert look["forbidden"].allow == look["forbidden at work"].allow == "Open System Settings"
    assert [camera.chosen for camera in look["two cameras"].cameras] == [True, False]
    assert not look["closed"].cameras, "one camera is no choice"
    [other] = look["a camera to be chosen"].cameras
    assert (other.name, other.chosen) == ("Studio Display Camera", False), "nobody has chosen it yet"
    assert [name for name, row in look.items() if not row.there] == ["no camera"]


def test_what_the_camera_sees_is_a_fact_and_what_it_cannot_tell_is_no_number() -> None:
    seen = {name: [(row.name, row.said) for row in view.seen] for name, view in states.camera().items() if view.seen}
    assert seen["it sees them"] == [
        ("You", "looking at the screen"), ("Pulse", "72 a minute"), ("Breathing", "14 a minute"),
    ]
    assert seen["looking elsewhere"][:2] == [("You", "looking elsewhere"), ("Pulse", "—")]
    assert seen["the first minutes"][0] == ("You", "here"), "nobody knows yet where the screens stand"
    assert seen["nobody to be seen"] == [("You", "not to be seen")]


def test_the_lines_of_a_day_say_how_high_and_how_low_and_what_is_usual() -> None:
    views = states.camera()
    assert [name for name, view in views.items() if view.today is not None] == [
        "a day of it", "the first day", "eyes closed more than usual", "a day of the pulse alone",
    ]
    day, first = views["a day of it"].today, views["the first day"].today
    assert day is not None and first is not None
    assert [(curve.name, curve.said) for curve in day.curves] == [
        ("Pulse", "65 to 78 a minute, usually 70"), ("Breathing", "13 to 16 a minute, usually 14"),
        ("Eyes closed", "2 to 5% of the time, usually 2%"),
    ]
    assert day.note.startswith("The thin line is your usual.") and "usually" not in first.curves[0].said


# -- what became of what was said -------------------------------------------


@pytest.mark.parametrize(
    ("times", "taken", "said"),
    [
        (0, 0, ""),
        (1, 0, "Cortex spoke once."),
        (1, 1, "Cortex spoke once, and you took it up."),
        (2, 1, "Cortex spoke twice, and you took it up once."),
        (9, 0, "Cortex spoke nine times."),
        (11, 6, "Cortex spoke eleven times, and you took it up six times."),
        (4, 4, "Cortex spoke four times, and you took it up each time."),
    ],
)
def test_what_came_of_four_weeks_is_a_fact(times: int, taken: int, said: str) -> None:
    view = tell_spoken(Spoken(times, taken), states.at(12), BERLIN, rev=1)
    assert view.text == (said and f"In the last four weeks {said}")


def test_a_silence_says_until_when_and_can_be_ended() -> None:
    now = states.at(15)
    for day, until in ((22, "later today"), (23, "tomorrow"), (25, "Friday"), (31, "31 December")):
        spoken = Spoken(3, 0, (Silent("adrift", states.at(18, day=day)),))
        (silence,) = tell_spoken(spoken, now, BERLIN, rev=1).silent
        assert silence.line == f"Silent until {until}."
        assert (silence.reason, silence.label) == ("adrift", "Speak again")


@pytest.mark.parametrize("name", sorted(states.macs()))
def test_the_person_is_at_one_of_their_macs(name: str) -> None:
    view = states.macs()[name]
    assert isinstance(view, MacsView)
    used = [mac for mac in view.macs if mac.in_use]
    assert len(used) == 1 and used[0].here is (name != "used elsewhere")
