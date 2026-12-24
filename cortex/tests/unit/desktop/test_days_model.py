"""Which days are known, whatever comes back and in whatever order, and one scale for all of them."""

from __future__ import annotations

from datetime import date, timedelta
from random import Random

import pytest

from cortex.apps.desktop_shell.views.days.line import ruler, scale_of
from cortex.apps.desktop_shell.views.days.model import LATEST, Days
from cortex.libs.schemas.views import DaysView, DayView, Timetable
from cortex.services.presentation.day import for_all_to_see
from cortex.services.presentation.facts import MacLane
from cortex.services.presentation.words import HOUR_MS, Calendar
from cortex.tests.unit.desktop.days_daemon import (
    BERLIN,
    CALENDAR,
    FIRST,
    Daemon,
    back,
    moment,
)

STUDIO = MacLane("studio", "Mac Studio")


def dates(days: Days) -> list[str]:
    return [row.day.date for row in days.rows]


def loaded(daemon: Daemon, pages: int = 1) -> Days:
    days = Days()
    for _ in range(pages):
        before = days.before or LATEST
        assert days.ask(before)
        days.take(daemon.answer(before), CALENDAR)
    return days


# -- asking and hearing -----------------------------------------------------


def test_page_after_page_leads_to_the_first_day_of_all() -> None:
    daemon, days, seen = Daemon.with_days(33), Days(), []
    question: str | None = LATEST
    while question is not None:
        assert days.ask(question)
        days.take(daemon.answer(question), CALENDAR)
        seen.append(len(days.rows))
        question = days.before
    assert seen == [14, 28, 33] and dates(days) == back(*range(33))


def test_a_question_is_asked_once_until_somebody_answers_or_nobody_will() -> None:
    days = Days()
    assert days.ask(LATEST) and not days.ask(LATEST) and days.waiting and days.missing
    days.take(Daemon.with_days(20).answer(LATEST), CALENDAR)
    assert not days.waiting and not days.missing
    assert days.ask(days.before or "") and days.missing, "more was asked for, and is not there"
    days.lose()
    assert not days.waiting and days.ask(days.before or "")


def test_something_is_missing_in_vain_until_somebody_answers_after_all() -> None:
    daemon = Daemon.with_days(20)
    days = Days()
    days.ask(LATEST)
    days.lose()
    assert days.in_vain
    days.take(daemon.answer(LATEST), CALENDAR)
    assert not days.in_vain and days.ask(LATEST)
    days.lose()
    assert not days.in_vain, "whether there is a newer day is not worth a word"
    days.ask(days.before or "")
    days.lose()
    assert days.in_vain
    days.let_go()
    assert not days.in_vain, "Cortex is not there, and that is said instead"


def test_only_a_little_old_is_not_missing() -> None:
    days = loaded(Daemon.with_days(3))
    assert days.ask(LATEST) and days.waiting and not days.missing


def test_the_same_page_twice_changes_nothing() -> None:
    daemon = Daemon.with_days(30)
    days = loaded(daemon, 2)
    before = days.rows
    for question in (LATEST, back(13)[0]):
        days.take(daemon.answer(question), CALENDAR)
        assert all(one is other for one, other in zip(days.rows, before, strict=True)), "not drawn anew"


def test_a_late_page_of_earlier_days_leaves_the_later_ones_alone() -> None:
    """Somebody scrolled down, went away and came back. The first answer comes last."""

    daemon = Daemon.with_days(30)
    days = loaded(daemon)
    more = days.before
    assert more is not None and days.ask(more) and days.ask(LATEST)
    days.take(daemon.answer(more), CALENDAR)
    assert dates(days) == back(*range(28)) and days.waiting
    days.take(daemon.answer(LATEST), CALENDAR)
    assert dates(days) == back(*range(28)) and not days.waiting
    assert days.before == back(27)[0], "it goes on where the last page ended"


def test_an_answer_is_about_the_nearest_day_that_was_asked_for() -> None:
    """Two questions are under way, and only the second one is answered."""

    daemon = Daemon.with_days(60)
    days = loaded(daemon, 3)
    again, more = back(13)[0], days.before
    assert more is not None and days.ask(again) and days.ask(more)
    days.take(daemon.answer(more), CALENDAR)
    assert dates(days) == back(*range(56)), "or two weeks in the middle would be gone"
    assert days.waiting and not days.ask(again)


def test_what_is_missing_in_a_page_is_gone() -> None:
    daemon = Daemon.with_days(30)
    days = loaded(daemon, 2)
    del daemon.days[FIRST - timedelta(days=3)]
    days.ask(LATEST)
    days.take(daemon.answer(LATEST), CALENDAR)
    assert back(3)[0] not in dates(days) and len(days.rows) == 27


def test_everything_erased_is_nothing_shown() -> None:
    days = loaded(Daemon.with_days(30), 2)
    days.ask(LATEST)
    days.take(DaysView(), CALENDAR)
    assert days.rows == () and days.before is None and days.known


def test_when_only_the_last_few_are_left_the_earlier_ones_go_too() -> None:
    days = loaded(Daemon.with_days(30), 2)
    days.ask(LATEST)
    days.take(Daemon.with_days(2).answer(LATEST), CALENDAR)
    assert dates(days) == back(0, 1) and days.before is None


def test_no_earlier_days_is_an_answer_about_earlier_days() -> None:
    daemon = Daemon.with_days(14)
    days = loaded(daemon)
    days.before = back(13)[0]
    days.ask(back(13)[0])
    days.ask(LATEST)
    days.take(DaysView(), CALENDAR)
    assert len(days.rows) == 14 and days.before is None and days.waiting


def test_nothing_from_nowhere_is_no_answer() -> None:
    days = Days()
    days.take(DaysView(), CALENDAR)
    assert not days.known


@pytest.mark.parametrize("seed", range(60))
def test_whatever_is_lost_late_or_doubled_the_list_ends_up_true(seed: int) -> None:
    """Answers may be lost, may wait behind others of another kind, and may come twice. Days
    are added and erased meanwhile. Once every page was asked for in peace, the list has all
    days there are and no others."""

    random = Random(seed)
    daemon, days = Daemon.with_days(random.randrange(60)), Days()
    under_way: list[DaysView] = []
    for _ in range(40):
        match random.randrange(7):
            case 0 | 1:
                question = random.choice([LATEST, days.before or LATEST])
                if days.ask(question) and random.random() < 0.8:
                    under_way += [daemon.answer(question)] * random.choice([1, 1, 2])
            case 2 | 3 if under_way:
                days.take(under_way.pop(0), CALENDAR)
            case 4 if daemon.days:
                del daemon.days[random.choice(list(daemon.days))]
            case 5:
                random.choice([days.lose, days.let_go])()
            case 6 if daemon.days:
                daemon.days = {max(daemon.days) + timedelta(days=1): 12, **daemon.days}
        assert dates(days) == sorted(set(dates(days)), reverse=True)
    days.let_go()
    read_on(days, daemon)
    while days.before is not None:
        read_on(days, daemon, days.before)
    assert dates(days) == sorted((day.isoformat() for day in daemon.days), reverse=True)
    assert days.before is None


# -- today ------------------------------------------------------------------


def goes_on(days: Days, daemon: Daemon, now: int) -> bool:
    """The document of the day has come, as once a minute. Says whether the list is up to date."""

    return days.go_on(daemon.day(now=now), CALENDAR)


def test_today_goes_on_and_nothing_else_changes() -> None:
    daemon = Daemon.with_days(20)
    days = loaded(daemon)
    before = days.rows
    daemon.days[FIRST] = 18
    assert goes_on(days, daemon, moment(FIRST, 18))
    assert days.rows[0].day.total == "9 h 00" and before[0].day.total == "8 h 00"
    assert all(one is other for one, other in zip(days.rows[1:], before[1:], strict=True))


def test_today_can_still_be_pressed_on_after_a_minute() -> None:
    """The small lines in the document of the day have nothing for that, the large one has."""

    daemon = Daemon.with_days(3, eventful=True)
    days = loaded(daemon)
    before = days.rows[0].day.table.parts
    assert before and goes_on(days, daemon, moment(FIRST, 17))
    assert days.rows[0].day.table.parts == before


def test_how_deep_the_work_was_is_no_reason_to_ask_again() -> None:
    """Of the last minutes of a day that is settled only later. The next visit brings it."""

    daemon = Daemon.with_days(3, eventful=True)
    days = loaded(daemon)
    assert any(stroke.weight for stroke in days.rows[1].day.table.strokes)
    daemon.eventful = False
    assert goes_on(days, daemon, moment(FIRST, 17))


def test_a_day_the_list_has_not_begun_is_asked_for() -> None:
    daemon = Daemon.with_days(3)
    days = loaded(daemon)
    tomorrow = FIRST + timedelta(days=1)
    assert goes_on(days, daemon, moment(tomorrow, 9)), "nothing was done yet"
    daemon.days[tomorrow] = 10
    assert not goes_on(days, daemon, moment(tomorrow, 10))
    assert not goes_on(Days(), daemon, moment(tomorrow, 10))


@pytest.mark.parametrize("ago", [0, 1, 3])
def test_a_list_that_is_out_of_date_is_noticed_while_it_is_looked_at(ago: int) -> None:
    """Another Mac was asleep and tells of yesterday only now, or a day was erased elsewhere."""

    day, now = FIRST - timedelta(days=ago), moment(FIRST, 20)
    daemon = Daemon.with_days(9)
    days = loaded(daemon)
    assert goes_on(days, daemon, now)
    if ago:
        daemon.days[day] = 19
        assert not goes_on(days, daemon, now), "there is more to this day than was known"
    del daemon.days[day]
    assert not goes_on(days, daemon, now), "it is gone"
    days.ask(LATEST)
    days.take(daemon.answer(LATEST, now=now), CALENDAR)
    assert goes_on(days, daemon, now) and day.isoformat() not in dates(days)
    daemon.days.clear()
    assert not goes_on(days, daemon, now), "all are gone"


def test_what_happens_while_an_answer_is_on_its_way_is_asked_for_again() -> None:
    """Cortex has read the days, another Mac tells of more, and only then the answer comes."""

    daemon, now = Daemon.with_days(3), moment(FIRST, 20)
    days, yesterday = Days(), FIRST - timedelta(days=1)
    assert days.ask(LATEST)
    late = daemon.answer(LATEST, now=now)
    daemon.days[yesterday] = 19
    assert not goes_on(days, daemon, now) and not days.ask(LATEST), "somebody waits for it already"
    days.take(late, CALENDAR)
    assert days.again == LATEST and days.ask(days.again)
    days.take(daemon.answer(LATEST, now=now), CALENDAR)
    assert days.again is None and goes_on(days, daemon, now)
    assert days.rows[1].day.total == "10 h 00"


def test_an_answer_that_knew_of_it_is_enough() -> None:
    daemon, now = Daemon.with_days(3), moment(FIRST, 20)
    days = Days()
    days.ask(LATEST)
    assert not goes_on(days, daemon, now)
    days.take(daemon.answer(LATEST, now=now), CALENDAR)
    assert days.again is None and not days.waiting


@pytest.mark.parametrize("seed", range(40))
def test_whatever_happens_while_answers_are_on_their_way_the_list_ends_up_true(seed: int) -> None:
    """The page asks as it does. Cortex says the document of the day at once, and what it was
    asked for a little after it has read it. Once all of that has come, nothing is missing of
    the five days that the document of the day tells of."""

    random, now = Random(seed), moment(FIRST, 23)
    daemon, days = Daemon.with_days(random.randrange(6)), Days()
    asked: list[str] = []
    read: list[DaysView] = []
    line: list[DaysView | DayView] = []

    def asks(question: str) -> None:
        if days.ask(question):
            asked.append(question)

    def hears(what: DaysView | DayView) -> None:
        if isinstance(what, DaysView):
            days.take(what, CALENDAR)
            if days.again is not None:
                asks(days.again)
        elif not days.go_on(what, CALENDAR):
            asks(LATEST)

    def cortex_answers() -> None:
        if read:
            line.append(read.pop(0))
        elif asked:
            read.append(daemon.answer(asked.pop(0), now=now))

    asks(LATEST)
    for _ in range(60):
        match random.randrange(5):
            case 0:
                day = FIRST - timedelta(days=random.randrange(5))
                if random.random() < 0.3:
                    daemon.days.pop(day, None)
                else:
                    daemon.days[day] = random.randrange(10, 20)
                line.append(daemon.day(now=now))
            case 1 | 2:
                cortex_answers()
            case _ if line:
                hears(line.pop(0))
    while line or read or asked:
        cortex_answers()
        while line:
            hears(line.pop(0))
    there = daemon.answer(now=now).days
    assert [(row.day.date, row.day.total) for row in days.rows] == [(day.date, day.total) for day in there]


def test_whoever_was_away_for_weeks_has_a_list_that_is_up_to_date() -> None:
    """The document of the day tells of one week. That it has no day of that long ago says nothing."""

    daemon = Daemon.with_days(3)
    days = loaded(daemon)
    for later in (5, 6, 30):
        assert goes_on(days, daemon, moment(FIRST + timedelta(days=later), 9)), later


def read_on(days: Days, daemon: Daemon, question: str | None = LATEST) -> list[str]:
    """Ask that, and all that the answer makes necessary. Returns the questions."""

    asked = []
    while question is not None:
        assert days.ask(question)
        asked.append(question)
        days.take(daemon.answer(question), CALENDAR)
        question = days.again
    return asked


def test_whoever_comes_back_finds_the_list_as_they_left_it() -> None:
    daemon = Daemon.with_days(60)
    days = loaded(daemon, pages=3)
    before = days.rows
    assert read_on(days, daemon) == [LATEST, back(13)[0], back(27)[0]], "a page for a page"
    assert all(one is other for one, other in zip(days.rows, before, strict=True)), "not drawn anew"
    assert days.before == back(41)[0] and days.again is None


def test_what_was_erased_does_not_linger_far_down_in_the_list() -> None:
    daemon = Daemon.with_days(60)
    days = loaded(daemon, pages=5)
    del daemon.days[FIRST - timedelta(days=40)]
    read_on(days, daemon)
    assert dates(days) == back(*range(40), *range(41, 60)) and days.before is None


def test_a_mac_that_was_linked_has_a_line_in_every_day_from_then_on() -> None:
    daemon = Daemon.with_days(60)
    days = loaded(daemon, pages=4)
    daemon.macs = (*daemon.macs, MacLane("other", "Mac Studio", here=False))
    assert not goes_on(days, daemon, moment(FIRST, 17))
    read_on(days, daemon)
    assert goes_on(days, daemon, moment(FIRST, 17))
    assert len(days.rows) == 56 and all(len(row.line.lanes) == 2 for row in days.rows)


def test_a_mac_that_was_named_anew_has_that_name_in_every_day() -> None:
    daemon = Daemon.with_days(20)
    days = loaded(daemon, pages=2)
    daemon.macs = (MacLane("here", "The old one", here=True),)
    assert not goes_on(days, daemon, moment(FIRST, 17))
    read_on(days, daemon)
    assert {row.day.table.lanes[0].label for row in days.rows} == {"The old one"}


def test_after_weeks_no_day_is_missing_between_the_new_ones_and_the_old() -> None:
    """The app stays open, and nobody looks at this place for a month."""

    daemon = Daemon.with_days(80)
    whole, daemon.days = daemon.days, dict(list(daemon.days.items())[40:])
    days = loaded(daemon, pages=2)
    assert dates(days) == back(*range(40, 68))
    daemon.days = whole
    read_on(days, daemon)
    assert dates(days) == back(*range(70)) and days.before == back(69)[0]


def test_a_reading_that_was_cut_short_begins_anew_the_next_time() -> None:
    daemon = Daemon.with_days(60)
    days = loaded(daemon, pages=5)
    del daemon.days[FIRST - timedelta(days=20)]
    days.ask(LATEST)
    days.take(daemon.answer(LATEST), CALENDAR)
    assert days.again is not None and days.ask(days.again)
    assert not days.missing, "what is there is only a little old"
    days.lose()
    read_on(days, daemon)
    assert dates(days) == back(*range(20), *range(21, 60))


def test_yesterday_is_not_passed_off_as_today() -> None:
    """Cortex was closed, and the window stayed open over night."""

    days = loaded(Daemon.with_days(3))
    assert days.rows[0].day.label == "Today" and days.rows[0].is_today
    days.turn_to(FIRST.isoformat(), CALENDAR)
    assert days.rows[0].is_today, "it still is"
    days.turn_to((FIRST + timedelta(days=1)).isoformat(), CALENDAR)
    assert days.rows[0].day.label == "Tuesday" and not days.rows[0].is_today
    assert days.rows[0].spoken.startswith("Tuesday, 22 Dec. Eight hours at the Mac")


# -- one scale --------------------------------------------------------------


def hours(first: int, last: int) -> tuple[int, int]:
    return first * HOUR_MS, last * HOUR_MS


def test_days_that_were_told_on_other_hours_share_one_scale() -> None:
    daemon = Daemon.with_days(30)
    days = loaded(daemon)
    daemon.days[FIRST] = 21
    assert days.before is not None
    days.take(daemon.answer(days.before, now=moment(FIRST, 21)), CALENDAR)
    assert {(row.line.start, row.line.end) for row in days.rows} == {hours(8, 18), hours(8, 22)}
    assert scale_of(days.rows) == hours(8, 22) and scale_of(()) == hours(0, 24)
    assert {(stroke.start, stroke.end) for row in days.rows for stroke in row.line.strokes} == {hours(9, 17)}


def names(table: Timetable) -> str:
    return " ".join(tick.label for tick in table.ticks)


@pytest.mark.parametrize(("until", "wanted"), [
    (17, "8 10 12 14 16 18"), (22, "8 10 12 14 16 18 20 22"), (26, "8 12 16 20 0"),
])
def test_the_hours_at_the_head_have_room(until: int, wanted: str) -> None:
    daemon = Daemon.with_days(3)
    daemon.days[FIRST - timedelta(days=1)] = until
    head = ruler(loaded(daemon).rows, CALENDAR)
    assert names(head) == wanted and not head.strokes
    assert all(head.start <= tick.at <= head.end for tick in head.ticks)


@pytest.mark.parametrize(("calendar", "wanted"), [
    (CALENDAR, "8 12 16 20 0"), (Calendar(BERLIN, hours24=False), "8 am noon 4 pm 8 pm midnight"),
])
def test_every_hour_at_the_head_has_its_name_also_if_no_day_was_told_under_it(
    calendar: Calendar, wanted: str
) -> None:
    """One day began at six and was told every second hour, another went on until eleven at
    night and was told every fourth."""

    days = Days()
    late = Daemon({FIRST: 23}).answer(LATEST, now=moment(FIRST, 23))
    days.take(late.model_copy(update={"before": FIRST.isoformat()}), calendar)
    early = Daemon({FIRST - timedelta(days=1): 17}).answer(LATEST).days[0]
    first = early.table.start - 2 * HOUR_MS
    table = early.table.model_copy(update={"start": first, "strokes": (
        early.table.strokes[0].model_copy(update={"start": first}),
    )})
    days.take(DaysView(days=(early.model_copy(update={"table": table}),)), calendar)
    assert scale_of(days.rows) == hours(6, 24) and names(ruler(days.rows, calendar)) == wanted


@pytest.mark.parametrize("day", [date(2026, 3, 29), date(2026, 10, 25)], ids=["an hour less", "an hour more"])
def test_when_the_clocks_change_a_day_stands_under_the_same_hours(day: date) -> None:
    """From nine to five is from nine to five, whatever happened to the night before or after."""

    around = [day + timedelta(days=1), day, day - timedelta(days=1)]
    daemon, days = Daemon({**dict.fromkeys(around, 17), day - timedelta(days=2): 25}), Days()
    days.take(daemon.answer(LATEST, now=moment(day, 48)), CALENDAR)
    assert [row.day.date for row in days.rows[:3]] == [one.isoformat() for one in around]
    assert {(row.line.strokes[0].start, row.line.strokes[0].end) for row in days.rows[:3]} == {hours(9, 17)}
    assert {row.line.start // HOUR_MS % 24 for row in days.rows} == {8}


# -- while others look on ---------------------------------------------------


def eventful(many: int) -> Daemon:
    daemon = Daemon.with_days(many, eventful=True)
    daemon.macs = (*daemon.macs, STUDIO)
    return daemon


@pytest.mark.parametrize("macs", [1, 2])
def test_a_day_for_all_to_see_is_what_cortex_itself_tells_then(macs: int) -> None:
    """So nothing is another when its answer comes, and nothing is left that it would leave out."""

    daemon = eventful(5)
    daemon.macs = daemon.macs[:macs]
    here = daemon.answer(LATEST).days
    daemon.watched = True
    told = daemon.answer(LATEST).days
    assert here != told and tuple(for_all_to_see(day, CALENDAR) for day in here) == told
    assert tuple(for_all_to_see(day, CALENDAR) for day in told) == told


def test_what_is_not_for_others_goes_at_once_and_is_not_kept() -> None:
    daemon = eventful(5)
    days = loaded(daemon)
    assert days.watch(True, CALENDAR) and not days.watch(True, CALENDAR), "that is no news"
    assert [row.day for row in days.rows] == [for_all_to_see(day, CALENDAR) for day in daemon.answer().days]
    days.ask(LATEST)
    days.take(daemon.answer(LATEST), CALENDAR)
    assert all(row.bare for row in days.rows), "this answer was on its way already"


def test_all_days_are_told_again_once_nobody_looks_on_any_more() -> None:
    """However many there are, and also if a part of them is lost on the way."""

    daemon = eventful(60)
    days = loaded(daemon, pages=4)
    before = [row.day for row in days.rows]
    now = moment(FIRST, 17)
    days.watch(True, CALENDAR)
    daemon.watched = True
    assert goes_on(days, daemon, now), "there is nothing to ask for while they do"
    daemon.watched = False
    days.watch(False, CALENDAR)
    assert not goes_on(days, daemon, now)
    days.ask(LATEST)
    days.take(daemon.answer(LATEST), CALENDAR)
    assert not goes_on(days, daemon, now), "the others are still bare"
    read_on(days, daemon)
    assert goes_on(days, daemon, now) and [row.day for row in days.rows] == before


def test_today_goes_on_for_all_to_see() -> None:
    daemon = eventful(3)
    days = loaded(daemon)
    days.watch(True, CALENDAR)
    daemon.watched, daemon.days[FIRST] = True, 18
    assert goes_on(days, daemon, moment(FIRST, 18))
    assert days.rows[0].day.total == "9 h 00" and days.rows[0].bare
    assert days.rows[0].spoken == "Today, 22 Dec. Nine hours at this Mac: 9:00 to 18:00."
