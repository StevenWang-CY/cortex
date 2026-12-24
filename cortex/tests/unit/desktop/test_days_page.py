"""The place "Days" among answers that come late, twice or never."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QExposeEvent, QRegion, QWindow
from PySide6.QtWidgets import QApplication

from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.views.days.model import LATEST
from cortex.apps.desktop_shell.views.days.page import DaysPage
from cortex.apps.desktop_shell.views.now import STARTING, STOPPING, Away
from cortex.apps.desktop_shell.views.remedies import SAYS
from cortex.libs.schemas.realtime import GoalElsewhere
from cortex.libs.schemas.session_report import SessionReport
from cortex.link.shared import Pause
from cortex.scripts.desktop_scenes import STOPPED
from cortex.services.presentation.facts import MacLane
from cortex.services.presentation.words import HOUR_MS, LOOKED_ON, MINUTE_MS
from cortex.tests.support.desktop import counted, picture, pixels, pump, shown, spoken
from cortex.tests.support.reading import read
from cortex.tests.unit.desktop.days_daemon import CALENDAR, FIRST, Daemon, back, moment
from cortex.tests.unit.desktop.days_life import TODAY, YESTERDAY, Life, report

MISSING = "What you were on can’t be shown."


@pytest.fixture
def life() -> Life:
    return Life(Daemon.with_days(5))


# -- asking for days --------------------------------------------------------


def test_nothing_is_asked_before_somebody_looks(life: Life) -> None:
    life.page.apply_day(life.daemon.day())
    assert life.questions == []
    life.window.show()
    pump()
    assert life.questions == [LATEST]


def test_whoever_comes_back_sees_how_it_is_now(life: Life) -> None:
    life.opened()
    tomorrow = FIRST + timedelta(days=1)
    life.window.hide()
    pump()
    life.daemon.days = {tomorrow: 10, **life.daemon.days}
    life.now = moment(tomorrow, 10)
    life.window.show()
    pump()
    assert life.questions == [LATEST] and life.dates == back(0, 1, 2, 3, 4), "what was there stays meanwhile"
    assert "Today" not in life.words
    life.answer()
    assert life.dates == [tomorrow.isoformat(), *back(0, 1, 2, 3, 4)] and "Today / 23 Dec" in life.words


def test_the_first_time_there_is_nothing(life: Life) -> None:
    life.daemon.days = {}
    life.opened()
    assert life.words == "Nothing yet. / Your days will be listed here."
    assert not life.page.list.foot.isVisible(), "nor anything to take along"


def test_an_answer_that_takes_long_and_one_that_never_comes(life: Life) -> None:
    life.window.show()
    assert life.words == "", "most answers are quicker than a sentence is read"
    life.takes_long()
    assert life.words == "One moment."
    life.never_answers()
    assert life.words == "Cortex didn’t answer. / Try again"
    assert life.questions == [LATEST]
    life.page.list.why.button.click()
    assert life.questions == [LATEST, LATEST], "the press was heard"
    assert life.words == "One moment. / Try again" and life.page.list.why.button.busy
    life.answer()
    assert life.dates == back(0, 1, 2, 3, 4) and "moment" not in life.words and "again" not in life.words


def test_a_late_answer_is_still_an_answer(life: Life) -> None:
    life.window.show()
    pump()
    life.never_answers()
    life.answer()
    assert life.dates == back(0, 1, 2, 3, 4) and "answer" not in life.words


def test_that_nobody_says_what_is_new_is_not_said(life: Life) -> None:
    """The days that are known are there. Whether there is a newer one is not worth a word."""

    life.opened()
    before = life.words
    life.window.hide()
    pump()
    life.window.show()
    pump()
    life.takes_long()
    assert life.words == before
    life.never_answers()
    assert life.words == before and life.questions == [LATEST]


# -- more of them -----------------------------------------------------------


def test_more_is_asked_for_before_anybody_comes_to_the_end() -> None:
    life = Life(Daemon.with_days(60)).opened()
    assert 14 < len(life.dates) < 60, "as many as fill the window twice"
    bar = life.page.list.page.verticalScrollBar()
    while len(life.dates) < 60:
        before = len(life.dates)
        seen, high = life.page.list.page.viewport().height(), life.page.list.days.height()
        bar.setValue(high - 2 * seen - 1)
        assert life.questions == [], "there is as much below the edge as can be seen"
        bar.setValue(high - 2 * seen + 1)
        assert life.questions == [life.dates[-1]], "asked once, with the last day there is"
        bar.setValue(bar.maximum())
        assert len(life.questions) == 1
        life.answer()
        assert len(life.dates) > before
    bar.setValue(bar.maximum())
    assert life.questions == [], "these are all"


def test_a_high_window_is_filled_at_once() -> None:
    life = Life(Daemon.with_days(90)).opened()
    life.window.resize(860, 1500)
    pump()
    life.answer()
    seen = life.page.list.page.viewport().height()
    assert seen > 1200 and life.page.list.days.height() >= 2 * seen, "nobody has scrolled yet"
    assert len(life.dates) < 90


def test_the_place_in_the_list_is_kept_when_more_days_come() -> None:
    life = Life(Daemon.with_days(200)).opened()
    page = life.page.list.page
    bar = page.verticalScrollBar()
    bar.setValue(bar.maximum())
    at, before = bar.value(), picture(page)
    life.answer()
    assert bar.value() == at and bar.maximum() > at
    after, last = picture(page), page.viewport().height() - 60
    assert before.copy(0, 0, 800, last) == after.copy(0, 0, 800, last), "nothing moves under their eyes"


def test_an_answer_to_one_question_does_not_end_the_waiting_for_another() -> None:
    life = Life(Daemon.with_days(60)).opened()
    bar = life.page.list.page.verticalScrollBar()
    bar.setValue(bar.maximum())
    life.daemon.days[FIRST - timedelta(days=1)] = 18
    life.tell_day(rev=2)
    earlier, latest = life.questions
    assert latest == LATEST
    life.page.apply_days(life.daemon.answer(latest))
    life.never_answers()
    assert life.page.list.why.title.text() == "Cortex didn’t answer."
    life.page.apply_days(life.daemon.answer(earlier))
    assert not life.page.list.why.isVisible(), "they are there after all"
    life.answer()
    assert not life.waiting


def test_the_latest_days_are_asked_for_again_when_only_earlier_ones_have_come() -> None:
    """The list is out of date, and nobody would say so before the next visit."""

    life = Life(Daemon.with_days(60)).opened()
    bar = life.page.list.page.verticalScrollBar()
    bar.setValue(bar.maximum())
    life.daemon.days[FIRST - timedelta(days=1)] = 18
    life.tell_day(rev=2)
    earlier, latest = life.questions
    life.page.apply_days(life.daemon.answer(earlier))
    life.never_answers()
    life.questions.clear()
    life.tell_day(rev=3)
    assert life.questions == [latest] == [LATEST]


def test_when_nobody_answers_at_the_end_of_the_list_it_says_so() -> None:
    life = Life(Daemon.with_days(40)).opened()
    bar = life.page.list.page.verticalScrollBar()
    bar.setValue(bar.maximum())
    why = life.page.list.why
    assert not why.isVisible()
    life.takes_long()
    assert why.isVisible() and why.title.text() == "One moment."
    life.never_answers()
    assert why.isVisible() and why.title.text() == "Cortex didn’t answer."
    asked = life.questions[0]
    life.questions.clear()
    why.button.click()
    assert life.questions == [asked]
    life.answer()
    assert not why.isVisible() and len(life.dates) == 40


# -- one day ----------------------------------------------------------------


def test_a_day_opens_and_its_report_is_asked_for(life: Life) -> None:
    life.opened().click(YESTERDAY)
    assert life.is_open and life.reports == [YESTERDAY]
    assert "Monday / 21 Dec / 8 h 00" in life.words, "the line is there at once"
    life.page.apply_day_report(YESTERDAY, (report("write", day=YESTERDAY),))
    assert "write" in life.words


def test_a_goal_that_another_mac_has_told_stands_beside_its_time(life: Life) -> None:
    life.daemon.macs = (MacLane("here", "MacBook Pro", here=True), MacLane("studio", "Mac Studio"))
    life.daemon.worked_at = "studio"
    life.opened().click(YESTERDAY)
    life.page.apply_day_report(YESTERDAY, ())
    assert life.words.endswith("Details are on Mac Studio.")
    day = FIRST - timedelta(days=1)
    there = GoalElsewhere(mac="Mac Studio", start=moment(day, 9), end=moment(day, 17), goal="write")
    life.page.apply_day_report(YESTERDAY, (), elsewhere=(there,))
    assert life.words.endswith("write / On Mac Studio.")


def test_the_total_of_an_open_day_is_its_own(life: Life) -> None:
    life.daemon.days[FIRST - timedelta(days=1)] = 13
    life.opened().click(YESTERDAY)
    assert "4 h 00" in life.words and "8 h 00" not in life.words


def test_a_report_nobody_waits_for_opens_nothing(life: Life) -> None:
    life.opened().click(YESTERDAY)
    life.page.close_day()
    life.page.apply_day_report(YESTERDAY, (report("write", day=YESTERDAY),))
    assert not life.is_open


def test_a_report_of_another_day_is_not_shown_for_this_one(life: Life) -> None:
    life.opened().click(YESTERDAY)
    life.page.close_day()
    life.click(TODAY)
    life.page.apply_day_report(YESTERDAY, (report("write", day=YESTERDAY),))
    assert "write" not in life.words
    life.page.apply_day_report(TODAY, (report("answer"),))
    assert "answer" in life.words and life.reports == [YESTERDAY, TODAY]


def test_nothing_of_the_day_before_is_left_when_another_opens(life: Life) -> None:
    life.opened().click(YESTERDAY)
    life.page.apply_day_report(YESTERDAY, (report("write", day=YESTERDAY),))
    life.page.close_day()
    life.click(TODAY)
    assert "write" not in life.words and "Today" in life.words
    life.page.apply_day_report(TODAY, None, "OSError")
    life.page.close_day()
    life.click(YESTERDAY)
    assert "couldn’t" not in life.words


@pytest.mark.parametrize("answer", [(None, ""), (None, "OSError"), ((), "OSError")])
def test_what_cannot_be_read_is_said_and_not_described(
    life: Life, answer: tuple[tuple[SessionReport, ...] | None, str]
) -> None:
    life.opened().click(YESTERDAY)
    life.page.apply_day_report(YESTERDAY, *answer)
    assert f"Cortex couldn’t read this day. / {MISSING} / Try again" in life.words
    assert "OSError" not in life.words
    assert "goal" not in life.words and "kept" not in life.words, "nobody knows that"
    life.page.day.why.button.click()
    assert life.reports == [YESTERDAY, YESTERDAY] and "One moment." in life.words
    life.page.apply_day_report(YESTERDAY, *answer)
    assert "Cortex couldn’t read this day." in life.words, "the same answer twice is an answer"
    life.page.apply_day_report(YESTERDAY, (report("write", day=YESTERDAY),))
    assert "write" in life.words and "couldn’t" not in life.words


def test_when_only_a_part_cannot_be_read_the_rest_is_told(life: Life) -> None:
    """A file was cut in half. That nothing was kept of that time would be wrong."""

    life.daemon.days[FIRST - timedelta(days=1)] = 20
    life.opened().click(YESTERDAY)
    life.page.apply_day_report(YESTERDAY, (report("write", day=YESTERDAY),), unreadable=1)
    assert "write" in life.words and "Only the times were kept" not in life.words
    assert life.words.endswith("17:00 / – / 20:00 / Cortex couldn’t read what it kept of this time.")
    life.page.apply_day_report(YESTERDAY, (report("write", day=YESTERDAY),))
    assert life.words.endswith("17:00 / – / 20:00 / Only the times were kept.")


def test_every_day_opens_at_its_beginning() -> None:
    """Also if its line alone is higher than the window, because there are many Macs."""

    daemon = Daemon.with_days(5)
    daemon.macs = tuple(MacLane(f"{at}" if at else "here", f"Mac {at}", here=at == 0) for at in range(7))
    life = Life(daemon, size=(480, 420)).opened()
    for date in (YESTERDAY, TODAY):
        life.click(date)
        life.page.apply_day_report(date, tuple(report(f"goal {hour}", hour, date) for hour in range(5, 15)))
        pump()
        bar = life.page.day.verticalScrollBar()
        assert bar.value() == 0 < bar.maximum()
        bar.setValue(bar.maximum())
        life.page.close_day()


def test_a_report_that_never_comes_and_one_that_comes_after_all(life: Life) -> None:
    life.opened().click(YESTERDAY)
    assert "moment" not in life.words
    life.takes_long()
    assert "One moment." in life.words
    life.never_answers()
    assert f"Cortex didn’t answer. / {MISSING} / Try again" in life.words
    life.page.apply_day_report(YESTERDAY, (report("write", day=YESTERDAY),))
    assert "write" in life.words and "answer" not in life.words


def test_a_day_that_was_erased_closes(life: Life) -> None:
    life.opened().click(YESTERDAY)
    life.back_after(erased=Daemon())
    assert not life.is_open and "Nothing yet." in life.words


# -- today goes on ----------------------------------------------------------


def test_today_goes_on_while_it_is_open(life: Life) -> None:
    life.opened().click(TODAY)
    life.page.apply_day_report(TODAY, (report("write"),))
    life.daemon.days[FIRST], life.now = 18, moment(FIRST, 18)
    life.tell_day(rev=2)
    assert "9 h 00" in life.words and "write" in life.words, "what was known stays until there is more"
    assert life.reports == [TODAY, TODAY] and life.questions == []
    life.page.apply_day_report(TODAY, (report("write"), report("answer the mail", 17)))
    assert "answer the mail" in life.words


def test_while_another_day_is_open_nobody_asks_for_it_again(life: Life) -> None:
    life.opened().click(YESTERDAY)
    life.page.apply_day_report(YESTERDAY, (report("write", day=YESTERDAY),))
    life.tell_day(rev=2)
    assert life.reports == [YESTERDAY]


def test_nothing_flickers_while_the_same_report_comes_every_minute(life: Life) -> None:
    life.opened().click(TODAY)
    life.page.apply_day_report(TODAY, (report("write"),))
    pump()
    parts = list(life.page.day.chapters.parts)
    for rev in range(2, 40):
        life.page.apply_day(life.daemon.day(rev=rev))
        life.page.apply_day_report(TODAY, (report("write"),))
    pump()
    assert life.page.day.chapters.parts == parts
    with counted() as count:
        life.page.apply_day(life.daemon.day(rev=40))
        life.page.apply_day_report(TODAY, (report("write"),))
        pump()
    assert count.paints == count.layouts == 0, count.who


def test_what_was_known_a_minute_ago_stays_when_nobody_answers(life: Life) -> None:
    life.opened().click(TODAY)
    life.page.apply_day_report(TODAY, (report("write"),))
    before = life.words
    life.page.apply_day(life.daemon.day(rev=2))
    life.takes_long()
    assert life.words == before
    life.never_answers()
    life.page.apply_day_report(TODAY, None, "OSError")
    assert life.words == before


def test_a_document_older_than_the_last_one_says_nothing(life: Life) -> None:
    life.opened()
    life.tell_day(rev=7, paused=Pause("pause", life.now))
    life.tell_day(rev=6)
    life.click(TODAY)
    assert not pixels(picture(life.page.day.table), DAY.mark), "still paused: two bars and no marker"
    life.tell_day(rev=7)
    assert pixels(picture(life.page.day.table), DAY.mark)


def test_the_first_work_of_a_new_day_brings_a_new_row(life: Life) -> None:
    life.opened()
    tomorrow = FIRST + timedelta(days=1)
    life.now = moment(tomorrow, 9, 30)
    life.tell_day(rev=2)
    assert life.questions == [] and "Today" not in life.words, "it has begun, and nothing was done yet"
    life.daemon.days = {tomorrow: 10, **life.daemon.days}
    life.tell_day(rev=3)
    assert life.questions == [LATEST]
    life.answer()
    assert life.dates[0] == tomorrow.isoformat() and "Today / 23 Dec" in life.words


# -- what time it is --------------------------------------------------------


def minute(life: Life) -> QTimer:
    """The one clock that the page itself has."""

    its_own = life.page.findChildren(QTimer, options=Qt.FindChildOption.FindDirectChildrenOnly)
    (clock,) = [timer for timer in its_own if timer.interval() == MINUTE_MS]
    return clock


def time_at(life: Life, x: float) -> int:
    """What time it is there on the line of the opened day. Its hours say so."""

    drawn, day = life.page.day.table.drawing().ticks, life.page.day.opened
    told = next(row.day.table.ticks for row in life.page.list.days.rows if row.day.date == day)
    left, right, first, last = drawn[0][0], drawn[-1][0], told[0].at, told[-1].at
    return round(first + (x - left) / (right - left) * (last - first))


def marker(life: Life) -> int | None:
    """Where the marker of the opened day stands in the picture, as a time."""

    pump()
    marked = [at.x() for at in pixels(picture(life.page.day.table), DAY.mark)]
    return time_at(life, (min(marked) + max(marked) + 1) / 2) if marked else None


def test_an_opened_day_stands_still_in_a_pause_and_says_until_when(life: Life) -> None:
    life.opened().click(TODAY)
    life.tell_day(rev=7, paused=Pause("pause", life.now, life.now + 50 * MINUTE_MS))
    line = life.page.day.table
    before, points = picture(line), line.drawing()
    assert points.now is not None and points.agreed is not None and points.agreed[1] == "17:50"
    assert "17:50" in life.words and not pixels(before, DAY.mark)
    life.now += 40 * MINUTE_MS
    life.page._draw()
    assert picture(line) == before
    life.tell_day(rev=8)
    assert line.drawing().agreed is None and pixels(picture(line), DAY.mark)


def test_the_marker_is_at_the_present_minute_however_old_the_document_is(life: Life) -> None:
    """During a pause none comes for hours. The place Today shows the same."""

    life.now = moment(FIRST, 12)
    life.opened().click(TODAY)
    life.tell_day()
    per_pixel = 10 * HOUR_MS / life.page.day.table.width()
    for hour in (12, 13, 17):
        life.now = moment(FIRST, hour, 7)
        minute(life).timeout.emit()
        there = marker(life)
        assert there is not None and abs(there - life.now) < 2 * per_pixel, hour
    life.now = moment(FIRST, 20)
    minute(life).timeout.emit()
    assert marker(life) is None, "it is not on this drawing any more"


def test_a_ring_stands_on_the_line_of_an_open_day_where_cortex_spoke(eventful: Life) -> None:
    """The chapter below it tells of the same moment."""

    eventful.click(YESTERDAY)
    table = eventful.page.day.table
    image, [(x, y)] = picture(table), table.drawing().marks
    spoke = moment(FIRST - timedelta(days=1), 11, 8)
    assert abs(time_at(eventful, x) - spoke) < 2 * MINUTE_MS
    above = "".join(
        "#" if image.pixelColor(round(x), row).lightness() < 130 else " "
        for row in range(round(y) - 30, round(y))
    )
    assert re.search("# +#+ +#*$", above), f"ink, the ground of the page, ink, and then the line: {above}"


def test_there_is_no_marker_while_cortex_is_not_there(life: Life) -> None:
    """Nobody can say then how the day stands."""

    life.opened().click(TODAY)
    assert marker(life) is not None
    life.page.apply_away(STOPPED)
    assert marker(life) is None
    life.page.apply_away(None)
    assert marker(life) is not None


def test_a_window_that_stays_open_over_night_does_not_show_yesterday_as_today(life: Life) -> None:
    life.opened()
    assert "Today / 22 Dec" in life.words and pixels(picture(life.page.list), DAY.mark)
    life.page.apply_away(STOPPED)
    life.now = moment(FIRST + timedelta(days=1), 9)
    minute(life).timeout.emit()
    assert "Tuesday / 22 Dec" in life.words and not pixels(picture(life.page.list), DAY.mark)


class Glass:
    """A window whose screen can be covered. Without a real screen nobody else could do that."""

    def __init__(self, life: Life, monkeypatch: pytest.MonkeyPatch) -> None:
        self._clear, self._window, real = True, life.window, QWindow.isExposed
        monkeypatch.setattr(QWindow, "isExposed", lambda window: self._clear and real(window))

    def cover(self, covered: bool) -> None:
        self._clear = not covered
        QApplication.sendEvent(self._window.windowHandle(), QExposeEvent(QRegion()))
        pump()


def test_a_page_that_nobody_can_see_asks_for_nothing_and_has_no_clock(
    life: Life, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Qt calls a window visible that is in the Dock, or lies behind another one."""

    glass = Glass(life, monkeypatch)
    life.opened().click(TODAY)
    assert minute(life).isActive()
    life.daemon.days[FIRST - timedelta(days=1)] = 18
    asked = len(life.reports)
    glass.cover(True)
    assert life.page.isVisible()
    for rev in (2, 3):
        life.tell_day(rev)
    timers = [timer for timer in life.page.findChildren(QTimer) if timer.isActive()]
    assert (life.questions, len(life.reports), timers) == ([], asked, [])
    glass.cover(False)
    assert (life.questions, len(life.reports)) == ([LATEST], asked + 1) and minute(life).isActive()


def test_what_was_not_answered_before_the_window_was_covered_is_asked_again(
    life: Life, monkeypatch: pytest.MonkeyPatch
) -> None:
    glass = Glass(life, monkeypatch)
    life.window.show()
    pump()
    for covered in (True, False):
        glass.cover(covered)
    assert life.questions == [LATEST, LATEST]
    life.never_answers()
    assert "Cortex didn’t answer." in life.words


# -- while others look on ---------------------------------------------------


@pytest.fixture
def eventful() -> Life:
    """Every day has a deep hour and a stretch that was hard going."""

    daemon = Daemon.with_days(40, eventful=True)
    daemon.macs = (*daemon.macs, MacLane("studio", "Mac Studio"))
    return Life(daemon).opened()


def weighty(life: Life) -> list[bool]:
    """For every day whether its line tells how it went."""

    return [any(stroke.weight for stroke in row.line.strokes) for row in life.page.list.days.rows]


def everything_said(life: Life) -> str:
    """What can be read, and what macOS reads out or shows beside it."""

    parts = [life.page.day.table, *life.page.day.chapters.parts, *life.page.list.days.shown.values()]
    return f"{life.words} {' '.join(f'{spoken(part)} {part.toolTip()}' for part in parts)}"


PRIVATE = ("MacBook", "Mac Studio", "error", "piece", "a private goal")


@pytest.mark.parametrize("opened", ["", TODAY, YESTERDAY])
def test_nothing_private_is_left_from_the_moment_others_may_see_the_screen(eventful: Life, opened: str) -> None:
    """Neither in the picture nor in what is read out: VoiceOver shows that on the same screen."""

    life = eventful
    if opened:
        life.click(opened)
        life.page.apply_day_report(opened, (report("a private goal", day=opened),))
    before = everything_said(life)
    assert "MacBook" in before and "error" in before and any(weighty(life))
    life.others_look_on(rev=2)
    said = everything_said(life)
    assert not [word for word in PRIVATE if word in said]
    assert not any(weighty(life)) and "Eight hours at this Mac: 9:00 to 17:00." in said
    assert all(line in said for line in LOOKED_ON) == bool(opened)
    reports = len(life.reports)
    if opened:
        life.page.apply_day_report(opened, (report("a private goal", day=opened),))
    life.answer()
    said = everything_said(life)
    assert not [word for word in PRIVATE if word in said], "an answer to an earlier question"
    assert len(life.reports) == reports, "and nobody asks for what may not be shown"


@pytest.mark.parametrize("opened", ["", TODAY, YESTERDAY])
@pytest.mark.parametrize("since", ["the beginning", "a moment ago"])
def test_everything_is_back_as_soon_as_nobody_looks_on(eventful: Life, opened: str, since: str) -> None:
    """Without leaving the page: also the days further down, and those that were told meanwhile."""

    life = eventful
    if since == "the beginning":
        life = Life(eventful.daemon)
        life.others_look_on(rev=1)
        life.opened()
        assert life.dates and not any(weighty(life))
    assert len(life.to_the_end().dates) == 40
    if opened:
        life.page.open_day(opened)
    life.others_look_on(rev=2)
    life.answer()
    life.others_look_on(rev=3, watched=False)
    life.answer()
    assert all(weighty(life)) and len(life.dates) == 40
    said = everything_said(life)
    assert "Mac Studio" in said and "the same error" in said
    assert LOOKED_ON[0] not in said
    if opened:
        assert life.reports and life.reports[-1] == opened
        life.page.apply_day_report(opened, (report("a private goal", day=opened),))
        assert "a private goal" in life.words


def test_an_answer_that_was_meant_for_others_does_not_stay(eventful: Life) -> None:
    """It was composed while they looked on, and comes when they are gone. The next one is right,
    and if that is lost, the next document of the day notices it."""

    life = eventful
    life.others_look_on(rev=2)
    life.window.hide()
    pump()
    life.window.show()
    pump()
    life.questions.clear()
    late = life.daemon.answer(LATEST)
    life.others_look_on(rev=3, watched=False)
    life.page.apply_days(late)
    life.answer()
    assert all(weighty(life))


def test_what_was_lost_after_others_had_gone_is_asked_for_again(eventful: Life) -> None:
    life = eventful
    life.others_look_on(rev=2)
    life.questions.clear()
    life.others_look_on(rev=3, watched=False)
    assert life.questions == [LATEST]
    life.questions.clear()
    life.never_answers()
    life.tell_day(rev=4)
    assert life.questions == [LATEST]
    life.answer()
    assert all(weighty(life))


@pytest.mark.parametrize("watched", [True, False])
def test_a_first_question_that_was_meant_for_other_eyes_is_asked_anew(life: Life, watched: bool) -> None:
    """Nobody waits for that answer any more, and without another one the list stays empty."""

    life.daemon.watched = not watched
    life.window.show()
    pump()
    life.tell_day(rev=1)
    life.questions.clear()
    life.others_look_on(rev=2, watched=watched)
    assert life.questions == [LATEST]
    life.answer()
    assert life.dates == back(0, 1, 2, 3, 4)


def test_whoever_opens_a_day_while_others_look_on_is_told_why_it_is_empty(eventful: Life) -> None:
    life = eventful
    life.others_look_on(rev=2)
    life.click(YESTERDAY)
    assert " / ".join(LOOKED_ON) in life.words and life.reports == []
    life.page.apply_day_report(YESTERDAY, None, "OSError")
    assert "couldn’t" not in life.words
    life.others_look_on(rev=3, watched=False)
    assert LOOKED_ON[0] not in life.words and life.reports == [YESTERDAY]


def test_cortex_is_not_asked_again_and_again_while_others_look_on(eventful: Life) -> None:
    life = eventful
    life.others_look_on(rev=2)
    life.answer()
    for rev in range(3, 6):
        life.tell_day(rev)
        assert life.questions == []


# -- while Cortex is not there ----------------------------------------------


def test_nobody_is_asked_before_somebody_says_that_cortex_is_there() -> None:
    """The place Today begins with the same words."""

    page, asked = DaysPage(calendar=lambda: CALENDAR), list[str]()
    page.days_wanted.connect(asked.append)
    window = shown(page, width=860, height=640)
    window.show()
    assert [one.words for one in read(window)] == ["Starting Cortex.", "This takes a few seconds."]
    assert asked == []
    page.apply_away(None)
    assert asked == [LATEST]


def test_nobody_is_asked_while_cortex_is_not_there(life: Life) -> None:
    life.page.apply_away(STARTING)
    life.window.show()
    assert life.words == "Starting Cortex. / This takes a few seconds." and life.questions == []
    life.page.apply_away(None)
    assert life.questions == [LATEST]
    life.answer()
    life.page.apply_away(STOPPING)
    life.page.apply_away(STOPPED)
    assert life.dates == back(0, 1, 2, 3, 4) and "stopped" not in life.words, "the days are still there to see"
    life.click(YESTERDAY)
    assert f"Cortex has stopped. / {MISSING} / Start Cortex / Show the log" in life.words and life.reports == []
    life.page.apply_away(None)
    assert life.questions == [LATEST] and life.reports == [YESTERDAY]


@pytest.mark.parametrize("away", [STARTING, STOPPING, STOPPED])
def test_it_says_what_is_going_on_instead_and_offers_what_helps(life: Life, away: Away) -> None:
    life.page.apply_away(away)
    life.window.show()
    assert life.words == " / ".join((away.title, away.text, *(SAYS[name] for name in away.remedies)))


def test_what_helps_can_be_pressed_here(life: Life) -> None:
    life.page.apply_away(STOPPED)
    life.opened()
    for name in STOPPED.remedies:
        life.page.list.why.remedies.parts[name].click()  # type: ignore[union-attr]
    assert life.remedies == [*STOPPED.remedies] and life.questions == []


def test_what_was_asked_of_a_cortex_that_went_away_is_asked_of_the_next(life: Life) -> None:
    life.window.show()
    pump()
    life.page.apply_away(STOPPED)
    assert not life.waiting
    life.page.apply_away(None)
    assert life.questions == [LATEST, LATEST] and life.waiting


def test_at_the_end_of_the_list_it_says_that_there_are_earlier_days() -> None:
    life = Life(Daemon.with_days(60)).opened()
    life.page.apply_away(STOPPED)
    bar = life.page.list.page.verticalScrollBar()
    bar.setValue(bar.maximum())
    why = life.page.list.why
    assert (why.title.text(), why.detail.text()) == ("There are earlier days.", "They come as soon as Cortex runs.")
    assert life.questions == []
    everything = Life(Daemon.with_days(5)).opened()
    everything.page.apply_away(STOPPED)
    assert not everything.page.list.why.isVisible()


def test_a_cortex_that_was_away_counts_its_documents_anew(life: Life) -> None:
    life.opened()
    life.tell_day(rev=500)
    life.page.apply_away(STOPPED)
    life.page.apply_away(None)
    life.tell_day(rev=1, paused=Pause("pause", life.now))
    life.click(TODAY)
    assert not pixels(picture(life.page.day.table), DAY.mark)
