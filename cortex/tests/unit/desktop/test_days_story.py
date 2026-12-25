"""A day in words: every part of the line once, in order, with what is known and no more."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from random import Random
from typing import get_args
from zoneinfo import ZoneInfo

import pytest

from cortex.apps.desktop_shell.views.days import story
from cortex.apps.desktop_shell.views.days.story import (
    NO_GOAL,
    NOTHING_KEPT,
    ONE_OF_BOTH,
    UNREADABLE,
    Chapter,
    Moment,
    Stay,
    tell,
)
from cortex.libs.schemas.realtime import GoalElsewhere
from cortex.libs.schemas.session_report import BreakRecord, SessionReport, SuggestionRecord
from cortex.libs.schemas.views import Lane, Mark, PastDay, Stroke, Timetable
from cortex.services.presentation.words import Calendar

BERLIN = ZoneInfo("Europe/Berlin")
CALENDAR = Calendar(BERLIN)
DAY = date(2026, 12, 21)
MACS = ("MacBook Pro", "Mac Studio", "Mac mini")


def at(hour: int, minute: int = 0, *, day: date = DAY, zone: ZoneInfo = BERLIN) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)


def ms(moment: datetime) -> int:
    return round(moment.timestamp() * 1000)


def the_day(*strokes: tuple[int, datetime, datetime], day: date = DAY, macs: tuple[str, ...] = MACS) -> PastDay:
    """The first Mac is this one."""

    return PastDay(date=day.isoformat(), label="Monday", total="", table=Timetable(
        start=0, end=1, spoken="", lanes=tuple(Lane(label=name, here=at == 0) for at, name in enumerate(macs)),
        strokes=tuple(Stroke(lane=mac, start=ms(start), end=ms(end)) for mac, start, end in strokes),
    ))


def session(start: datetime, end: datetime, goal: str | None = None, **more: object) -> SessionReport:
    return SessionReport.model_validate({
        "session_id": start.isoformat(), "start_time": start, "end_time": end,
        "duration_seconds": (end - start).total_seconds(), "goal_title": goal, **more,
    })


def told_by(mac: str, start: datetime, end: datetime, goal: str) -> GoalElsewhere:
    return GoalElsewhere(mac=mac, start=ms(start), end=ms(end), goal=goal)


def suggested(when: datetime, title: str, became: str | None = None, said: str = "") -> SuggestionRecord:
    return SuggestionRecord.model_validate(
        {"id": title[:90], "at": when, "title": title, "became": became, "said": said}
    )


def said(chapters: tuple[Chapter, ...]) -> list[str]:
    return [chapter.goal or chapter.note for chapter in chapters]


# -- the order of the day ---------------------------------------------------


def test_a_day_is_told_in_the_order_in_which_it_happened() -> None:
    day = the_day((0, at(8, 32), at(10, 15)), (1, at(11, 18), at(12, 42)), (0, at(13, 58), at(15, 27)))
    chapters = tell(day, [
        session(at(13, 58), at(15, 27), "finish the parser"), session(at(8, 32), at(10, 15), "answer the reviewers"),
    ], CALENDAR)
    assert chapters == (
        Chapter((Stay("8:32", "10:15"),), "answer the reviewers"),
        Chapter((Stay("11:18", "12:42"),), note="Details are on Mac Studio."),
        Chapter((Stay("13:58", "15:27"),), "finish the parser"),
    )


def test_stays_with_one_goal_belong_together_until_something_else_comes_between() -> None:
    sessions = [
        session(at(8), at(9), "Write chapter two"), session(at(9, 10), at(10), " write  chapter two "),
        session(at(10), at(11), "answer the mail"), session(at(11), at(12), "write chapter two"),
        session(at(13), at(14)), session(at(14, 10), at(15)),
    ]
    chapters = tell(the_day(), sessions, CALENDAR)
    assert said(chapters) == ["Write chapter two", "answer the mail", "write chapter two", NO_GOAL]
    assert [len(chapter.stays) for chapter in chapters] == [2, 1, 1, 2]


def test_another_mac_between_two_stays_comes_between_them() -> None:
    day = the_day((1, at(9), at(10)), (2, at(10, 5), at(11)), (1, at(12), at(13)))
    chapters = tell(day, [session(at(8), at(9), "one"), session(at(11), at(12), "one")], CALENDAR)
    assert said(chapters) == [
        "one", "Details are on Mac Studio.", "Details are on Mac mini.", "one", "Details are on Mac Studio.",
    ]


def test_the_same_goal_is_one_chapter_wherever_somebody_sat_for_it() -> None:
    day = the_day((0, at(8), at(9)), (1, at(9, 10), at(10)), (1, at(10, 30), at(12)), (2, at(13), at(14)))
    chapters = tell(day, [session(at(8), at(9), "Write chapter two")], CALENDAR, elsewhere=[
        told_by("Mac Studio", at(9, 10), at(10), " write  chapter two "),
        told_by("Mac Studio", at(10, 30), at(11, 15), "answer the mail"),
    ])
    there = (Moment("", "On Mac Studio."),)
    assert chapters == (
        Chapter((Stay("8:00", "9:00"), Stay("9:10", "10:00", there)), "Write chapter two"),
        Chapter((Stay("10:30", "11:15", there),), "answer the mail"),
        Chapter((Stay("11:15", "12:00"),), note="Details are on Mac Studio."),
        Chapter((Stay("13:00", "14:00"),), note="Details are on Mac mini."),
    )
    assert chapters[1].spoken == "10:30 to 11:15. Answer the mail. On Mac Studio."


def test_what_another_mac_tells_fits_into_the_line() -> None:
    """A session there may go on over a break, and was told of twice if the Mac was linked anew."""

    day = the_day((1, at(9), at(10)), (1, at(11), at(12)), (2, at(13), at(14)))
    whole = told_by("Mac Studio", at(8, 30), at(11, 58), "write")
    barely = told_by("Mac mini", at(12), at(13) + timedelta(seconds=30), "write")
    assert [chapter.stays for chapter in tell(day, [], CALENDAR, elsewhere=[whole, whole, barely])] == [
        (Stay("9:00", "10:00", (Moment("", "On Mac Studio."),)), Stay("11:00", "11:58", (Moment("", "On Mac Studio."),))),
        (Stay("13:00", "14:00"),),
    ]


@pytest.mark.parametrize("seed", range(60))
def test_no_part_of_the_line_is_missing_or_told_twice_whatever_the_others_tell(seed: int) -> None:
    random, now, strokes, told = Random(seed), at(8), [], []
    for _ in range(random.randrange(1, 8)):
        end = now + timedelta(minutes=random.randrange(1, 90))
        strokes.append((random.randrange(1, 3), now, end))
        now = end + timedelta(minutes=random.randrange(1, 30))
    for _ in range(random.randrange(12)):
        start = at(7, 30) + timedelta(minutes=random.randrange(600))
        end = start + timedelta(minutes=random.randrange(1, 100))
        told.append(told_by(random.choice(MACS), start, end, random.choice("ab")))
    chapters = tell(the_day(*strokes), [], CALENDAR, elsewhere=sorted(told, key=lambda one: one.start))
    said = [minute for chapter in chapters for stay in chapter.stays for minute in minutes(stay)]
    line = {minute for _, start, end in strokes for minute in minutes(Stay(*clocks(start, end)))}
    assert len(said) == len(set(said)) and set(said) <= line
    assert all(len(run) < 5 for run in runs(sorted(line - set(said))))


def test_a_mac_without_a_name_is_still_another_mac() -> None:
    day = the_day((1, at(9), at(10)), macs=("Here", ""))
    assert said(tell(day, [], CALENDAR)) == ["Details are on your other Mac."]


def test_what_nobody_has_kept_is_said_once_for_all_of_it() -> None:
    day = the_day((0, at(8), at(9)), (0, at(10), at(11)))
    assert tell(day, [], CALENDAR) == (
        Chapter((Stay("8:00", "9:00"), Stay("10:00", "11:00")), note=NOTHING_KEPT),
    )


def test_what_was_erased_in_the_middle_of_a_stay_is_not_passed_over() -> None:
    """The line still shows it. The next report begins where the last one was erased."""

    day = the_day((0, at(8), at(12)))
    late, early = session(at(9, 30), at(12), "write"), session(at(8), at(10, 40), "write")
    assert tell(day, [late], CALENDAR) == (
        Chapter((Stay("8:00", "9:30"),), note=NOTHING_KEPT), Chapter((Stay("9:30", "12:00"),), "write"),
    )
    assert tell(day, [early], CALENDAR) == (
        Chapter((Stay("8:00", "10:40"),), "write"), Chapter((Stay("10:40", "12:00"),), note=NOTHING_KEPT),
    )
    middle = [session(at(8), at(9), "write"), session(at(11), at(12), "read")]
    assert said(tell(day, middle, CALENDAR)) == ["write", NOTHING_KEPT, "read"]


def test_a_few_minutes_beside_a_report_are_not_missing() -> None:
    """It is written every five minutes, and the last ones before a power cut are lost."""

    day = the_day((0, at(8), at(12)), (0, at(13), at(13, 3)))
    assert said(tell(day, [session(at(8, 1), at(11, 56), "write")], CALENDAR)) == ["write", NOTHING_KEPT]
    assert tell(day, [session(at(8, 1), at(11, 56), "write")], CALENDAR)[1].stays == (Stay("13:00", "13:03"),)
    assert said(tell(day, [session(at(8, 5), at(12), "write")], CALENDAR))[0] == NOTHING_KEPT


def test_what_cannot_be_read_is_not_said_to_be_missing() -> None:
    """Nobody says of when it is. If it can only be of one time, that is it."""

    day = the_day((0, at(8), at(9)), (1, at(9, 5), at(10)), (0, at(10, 5), at(11)))
    first = session(at(8), at(9), "write")
    assert said(tell(day, [first], CALENDAR, unreadable=1)) == ["write", "Details are on Mac Studio.", UNREADABLE]
    assert said(tell(day, [], CALENDAR, unreadable=1)) == [ONE_OF_BOTH, "Details are on Mac Studio.", ONE_OF_BOTH]
    assert said(tell(day, [first], CALENDAR)) == ["write", "Details are on Mac Studio.", NOTHING_KEPT]
    whole = [first, session(at(10, 5), at(11), "write")]
    assert tell(day, whole, CALENDAR, unreadable=1) == tell(day, whole, CALENDAR)


@pytest.mark.parametrize("seed", range(60))
def test_no_part_of_the_line_is_missing_or_told_twice_whatever_the_reports_cover(seed: int) -> None:
    random, now, strokes, sessions = Random(seed), at(8), [], []
    for _ in range(random.randrange(1, 8)):
        end = now + timedelta(minutes=random.randrange(1, 90))
        strokes.append((0, now, end))
        now = end + timedelta(minutes=random.randrange(1, 30))
    minute = at(7, 30)
    while minute < now:
        minute += timedelta(minutes=random.randrange(0, 80))
        until = minute + timedelta(minutes=random.randrange(1, 100))
        sessions.append(session(minute, until, "a"))
        minute = until
    told = {
        minute for chapter in tell(the_day(*strokes), sessions, CALENDAR) if chapter.note == NOTHING_KEPT
        for stay in chapter.stays for minute in minutes(stay)
    }
    kept = {minute for one in sessions for minute in minutes(Stay(*clocks(one.start_time, one.end_time)))}
    line = {minute for _, start, end in strokes for minute in minutes(Stay(*clocks(start, end)))}
    assert not told & kept and told <= line
    assert all(len(run) < 5 for run in runs(sorted(line - kept - told)))


def clocks(start: datetime, end: datetime) -> tuple[str, str]:
    return CALENDAR.clock(ms(start)), CALENDAR.clock(ms(end))


def minutes(stay: Stay) -> range:
    """The minutes of the day that a stay is made of."""

    begin, until = (int(hour) * 60 + int(rest) for hour, rest in (clock.split(":") for clock in (stay.start, stay.end)))
    return range(begin, until)


def runs(minutes: list[int]) -> list[list[int]]:
    """Those that follow one another."""

    found: list[list[int]] = []
    for minute in minutes:
        if found and found[-1][-1] == minute - 1:
            found[-1].append(minute)
        else:
            found.append([minute])
    return found


@pytest.mark.parametrize("seed", range(40))
def test_every_part_of_the_line_is_told_exactly_once(seed: int) -> None:
    """Whatever was kept and whatever was not, and in whichever order the reports come."""

    random, now, strokes, sessions = Random(seed), at(8), [], []
    for _ in range(random.randrange(1, 12)):
        end = now + timedelta(minutes=random.randrange(2, 60))
        mac = random.randrange(3)
        strokes.append((mac, now, end))
        if mac == 0 and random.random() < 0.7:
            sessions.append(session(now, end, random.choice([None, "a", "b"])))
        now = end + timedelta(minutes=random.choice([0, 1, 12]))
    random.shuffle(sessions)
    chapters = tell(the_day(*strokes), sessions, CALENDAR)
    told = [(stay.start, stay.end) for chapter in chapters for stay in chapter.stays]
    assert told == [(CALENDAR.clock(ms(start)), CALENDAR.clock(ms(end))) for _, start, end in strokes]
    for one, other in zip(chapters, chapters[1:], strict=False):
        assert (one.goal, one.note) != (other.goal, other.note), "they would be one"


# -- what Cortex said, and the breaks ---------------------------------------


def test_what_was_suggested_and_what_became_of_it() -> None:
    happened = session(at(8), at(12), "write", suggestions=[
        suggested(at(9, 41), "Three failed attempts.", "failed"), suggested(at(8, 49), "the same error for eight minutes", "undone"),
        suggested(at(11), "Eight pages in four minutes"),
    ], interventions_triggered=3, break_records=[
        BreakRecord(started_at=at(10, 5), duration_seconds=300),
        BreakRecord(started_at=at(11, 30), duration_seconds=40, completed=False),
    ], breaks_taken=2)
    (chapter,) = tell(the_day(), [happened], CALENDAR)
    assert chapter.stays[0].moments == (
        Moment("8:49", "The same error for eight minutes. You took it back.", spoke=True),
        Moment("9:41", "Three failed attempts. It didn’t work.", spoke=True),
        Moment("10:05", "Five minutes of breathing."),
        Moment("11:00", "Eight pages in four minutes.", spoke=True),
        Moment("11:30", "Less than a minute of breathing."),
    )


def test_every_ring_of_the_line_has_a_row_also_that_of_a_break() -> None:
    """The line knows when Cortex spoke, and the report what it suggested. What is left was a break."""

    when = at(14, 40), at(15, 10), at(16, 2)
    day = the_day((0, at(13, 58), at(17, 30)), (1, at(18), at(19)))
    rings = (*(Mark(lane=0, at=ms(moment)) for moment in when), Mark(lane=1, at=ms(at(18, 30))))
    day = day.model_copy(update={"table": day.table.model_copy(update={"marks": rings})})

    def rows(**kept: object) -> list[tuple[str, str]]:
        story = tell(day, [session(at(13, 58), at(17, 30), **kept)], CALENDAR)
        return [(one.at, one.text) for one in story[0].stays[0].moments if one.spoke]

    error = suggested(at(14, 41), "The same error for eight minutes.", "run_out")
    breath = BreakRecord(started_at=at(16, 4), duration_seconds=300)
    assert rows(suggestions=[error], breaks_recommended=2, break_records=[breath], breaks_taken=1) == [
        ("14:41", "The same error for eight minutes. You let it pass."),
        ("15:10", "Cortex offered a break."), ("16:02", "Cortex offered a break."),
    ]
    assert len(rows(suggestions=[error])) == 1, "it says nothing of a ring that nobody can explain"
    [(when_, text)] = rows(interventions_triggered=3, breaks_recommended=1)
    assert (when_, text) == ("", "Three suggestions. You took none."), "which of the rings it was, nobody knows"


def what_is_said_of(became: str | None, said: str = "") -> str:
    report = session(at(8), at(9), suggestions=[suggested(at(8, 30), "One", became, said)], interventions_triggered=1)
    (moment,) = tell(the_day(), [report], CALENDAR)[0].stays[0].moments
    return moment.text


@pytest.mark.parametrize(("became", "words"), [
    ("kept", "One. You kept it."), ("undone", "One. You took it back."), ("failed", "One. It didn’t work."),
    ("turned_down", "One. You said not now."), ("run_out", "One. You let it pass."), (None, "One."),
])
def test_what_became_of_a_suggestion_is_said_in_words_that_always_hold(became: str | None, words: str) -> None:
    """What somebody decided is known. Whether the tab is still there is not."""

    assert what_is_said_of(became) == words


def test_there_are_words_for_everything_that_can_become_of_a_suggestion() -> None:
    allowed = SuggestionRecord.model_fields["became"].annotation
    outcomes = [one for part in get_args(allowed) for one in get_args(part)]
    assert set(outcomes) == set(story._BECAME) and len(outcomes) == 5


@pytest.mark.parametrize(("became", "said", "words"), [
    ("kept", "One tab opened, one file shown.", "One. One tab opened, one file shown. You kept it."),
    ("undone", "Undone.", "One. Undone."),
    ("undone", "Undone, except one tab.", "One. Undone, except one tab."),
    ("failed", "Cortex can’t tell if it worked.", "One. Cortex can’t tell if it worked."),
    (None, "One tab opened", "One. One tab opened."),
])
def test_the_last_words_of_the_card_are_not_contradicted(became: str | None, said: str, words: str) -> None:
    """They have the end in them, as far as anybody knows it. That it was kept came later."""

    assert what_is_said_of(became, said) == words


@pytest.mark.parametrize(("shown", "taken", "words"), [
    (1, 0, "One suggestion. You didn’t take it."), (1, 1, "One suggestion. You took it."),
    (3, 0, "Three suggestions. You took none."), (3, 1, "Three suggestions. You took one."),
    (3, 3, "Three suggestions. You took all of them."), (2, 9, "Two suggestions. You took all of them."),
])
def test_what_was_only_counted_is_told_by_its_number(shown: int, taken: int, words: str) -> None:
    """Versions up to 0.6 kept no more of a suggestion than that there was one."""

    report = session(at(8), at(9), interventions_triggered=shown, interventions_accepted=taken)
    assert tell(the_day(), [report], CALENDAR)[0].stays[0].moments == (Moment("", words, spoke=True),)


def test_nothing_is_said_of_what_there_was_none_of() -> None:
    assert tell(the_day(), [session(at(8), at(9), "write")], CALENDAR)[0].stays[0].moments == ()
    two = session(at(8), at(9), "write", breaks_taken=2)
    assert tell(the_day(), [two], CALENDAR)[0].stays[0].moments == (Moment("", "Two breaks."),)


# -- the clock on the wall --------------------------------------------------


def test_times_are_those_of_this_mac_wherever_they_were_written() -> None:
    """The daemon writes UTC. A very old file does not even say so."""

    zoned = session(datetime(2026, 12, 21, 13, 14, tzinfo=UTC), datetime(2026, 12, 21, 13, 44, tzinfo=UTC))
    naive = session(datetime(2026, 12, 21, 13, 14), datetime(2026, 12, 21, 13, 44))
    away = timezone(timedelta(hours=-5))
    far = session(datetime(2026, 12, 21, 8, 14, tzinfo=away), datetime(2026, 12, 21, 8, 44, tzinfo=away))
    for report in (zoned, naive, far):
        assert tell(the_day(), [report], CALENDAR)[0].stays == (Stay("14:14", "14:44"),)


def test_the_clock_is_read_anew_at_each_end_of_a_stay() -> None:
    """At two in the morning the clocks went to three. Half an hour of work ended at three thirty."""

    new_york = ZoneInfo("America/New_York")
    night = date(2026, 3, 8)
    start = datetime(2026, 3, 8, 6, 30, tzinfo=UTC)
    report = session(start, start + timedelta(hours=1))
    day = the_day(day=night - timedelta(days=1))
    assert tell(day, [report], Calendar(new_york))[0].stays == (Stay("1:30", "3:30"),)


def test_a_night_belongs_to_the_day_it_began_on() -> None:
    late = session(at(21, 30), at(1, 40, day=DAY + timedelta(days=1)))
    assert tell(the_day(), [late], CALENDAR)[0].stays == (Stay("21:30", "1:40"),)


def test_what_ends_on_another_day_says_on_which() -> None:
    """Versions up to 0.6 began a session with Cortex and ended it with Cortex."""

    long = session(at(9), at(18, 5, day=DAY + timedelta(days=2)), "write")
    assert tell(the_day(), [long], CALENDAR)[0].stays == (Stay("9:00", "Wed 18:05"),)


@pytest.mark.parametrize(("start", "end", "told"), [
    (at(8, 32), at(10, 15), ("8:32", "10:15 am")), (at(13), at(14), ("1:00", "2:00 pm")),
    (at(11, 30), at(13, 5), ("11:30 am", "1:05 pm")), (at(12, 0), at(12, 30), ("12:00", "12:30 pm")),
])
def test_by_twelve_hours_the_half_of_the_day_is_said_once(start: datetime, end: datetime, told: tuple[str, str]) -> None:
    chapters = tell(the_day(), [session(start, end)], Calendar(BERLIN, hours24=False))
    assert (chapters[0].stays[0].start, chapters[0].stays[0].end) == told


# -- for those who listen ---------------------------------------------------


def test_a_chapter_is_read_out_from_beginning_to_end() -> None:
    sessions = [
        session(at(8), at(9), "answer the mail", suggestions=[suggested(at(8, 30), "One", "kept")], interventions_triggered=1),
        session(at(9, 30), at(10), "answer the mail", breaks_taken=1),
    ]
    (chapter,) = tell(the_day(), sessions, CALENDAR)
    assert chapter.spoken == (
        "8:00 to 9:00. Answer the mail. At 8:30: One. You kept it. 9:30 to 10:00. One break."
    )
