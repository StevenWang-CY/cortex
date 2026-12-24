"""The line of the day is pressed on "Today" and on a day of the list, among all else that is there."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.day_line import DayLine
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.now import STOPPING, Away
from cortex.apps.desktop_shell.views.said import HowItWas
from cortex.libs.schemas.views import SaidAct
from cortex.scripts.desktop_scenes import STOPPED
from cortex.tests.support.desktop import place, pump
from cortex.tests.support.today import Host, click, day, opened
from cortex.tests.unit.desktop.days_daemon import FIRST, Daemon, moment
from cortex.tests.unit.desktop.days_life import TODAY, YESTERDAY, Life

ERROR, PIECE = 0, 2
"""Parts of the day of the contract."""


def press(line: DayLine, index: int) -> None:
    """By hand, in the middle of the stretch."""

    [(_, begin, end, y)] = line.places([line.parts[index]])
    QTest.mouseClick(line, Qt.MouseButton.LeftButton, pos=QPoint(round((begin + end) / 2), round(y)))
    pump()


def hit(window: AppWindow, key: Qt.Key | QKeySequence.StandardKey) -> None:
    at: QWidget = window.focusWidget() or window
    if isinstance(key, QKeySequence.StandardKey):
        QTest.keySequence(at, QKeySequence(key))
    else:
        QTest.keyClick(at, key)
    pump()


# -- today ------------------------------------------------------------------


@pytest.fixture
def host() -> Host:
    made = opened()
    made.page.said.connect(lambda act: made.said.append(("said", act)))
    return made


def test_what_is_said_of_today_leaves_the_page(host: Host) -> None:
    press(host.page.timetable, PIECE)
    piece = host.page.timetable.parts[PIECE]
    click(host.button("It wasn’t"))
    assert host.said == [("said", SaidAct(word="not one thing", start=piece.start, end=piece.end))]


def test_nothing_is_seen_of_it_before_somebody_presses(host: Host) -> None:
    before = host.words()
    press(host.page.timetable, ERROR)
    assert "8:41 to 9:08, the same error for twenty-seven minutes." in host.words()
    click(host.button("Never mind"))
    assert host.words() == before


@pytest.mark.parametrize("then", [
    lambda host: hit(host.window, Qt.Key.Key_Escape),
    lambda host: click(host.button("Pause")),
    lambda host: click(host.button("Continue here")),
    lambda host: click(host.page.pick_ups.rows.entries[1]),
    lambda host: click(host.page.goal.headline),
], ids=["Escape", "Pause", "all of them", "a row", "the goal"])
def test_whoever_goes_on_to_something_else_is_not_asked_any_more(host: Host, then: Callable[[Host], None]) -> None:
    press(host.page.timetable, PIECE)
    assert host.page.how_it_was.isVisible()
    then(host)
    assert not host.page.how_it_was.isVisible() and host.window.isVisible()
    assert all(name != "said" for name, _ in host.said)


@pytest.mark.parametrize(("state", "then"), [("no goal", "Set a goal"), ("quiet", "Speak again")])
def test_so_is_whoever_presses_something_at_the_foot_of_another_day(host: Host, state: str, then: str) -> None:
    host.tells(day(state, rev=2))
    press(host.page.timetable, PIECE)
    assert host.page.how_it_was.isVisible()
    click(host.button(then))
    assert not host.page.how_it_was.isVisible()


def test_what_stands_in_the_line_is_the_goal_and_the_press_is_heard_as_well(host: Host) -> None:
    host.page.goal.begin()
    pump()
    QTest.keyClicks(host.window.focusWidget(), "read the paper")
    press(host.page.timetable, PIECE)
    assert host.said == [("goal_set", "read the paper")] and host.page.how_it_was.isVisible()


@pytest.mark.parametrize("away", [STOPPED, STOPPING])
def test_while_nobody_would_hear_it_the_line_is_not_pressed(host: Host, away: Away) -> None:
    press(host.page.timetable, PIECE)
    host.page.apply_away(away)
    pump()
    assert not host.page.how_it_was.isVisible()
    assert host.page.timetable.isVisible() and host.page.timetable.parts == ()
    host.tells(day(), back=True)
    press(host.page.timetable, PIECE)
    assert host.page.how_it_was.isVisible(), "and as soon as somebody does, it is"


def test_in_the_smallest_window_it_comes_into_view() -> None:
    small = opened(height=300)
    press(small.page.timetable, PIECE)
    seen = place(small.page.page, small.window)
    assert seen.contains(place(small.page.how_it_was, small.window))
    for button in small.page.how_it_was.answers:
        assert seen.contains(place(button, small.window))


# -- a day of the list --------------------------------------------------------


@pytest.fixture
def life() -> Life:
    life = Life(Daemon.with_days(3, eventful=True)).opened()
    life.tell_day()
    life.answer()
    return life


def slip(life: Life) -> HowItWas:
    return life.page.day.how_it_was


def test_a_day_that_is_over_is_pressed_like_today(life: Life) -> None:
    said: list[SaidAct] = []
    life.page.said.connect(said.append)
    life.click(YESTERDAY)
    table = life.page.day.table
    hard = next(index for index, part in enumerate(table.parts) if part.said.startswith("11:00 to 11:27"))
    press(table, hard)
    assert "11:00 to 11:27, the same error for twenty-seven minutes. / It was easy / Never mind" in life.words
    slip(life).answers[0].click()
    yesterday = FIRST - timedelta(days=1)
    assert said == [SaidAct(word="easy", start=moment(yesterday, 11), end=moment(yesterday, 11, 27))]
    life.daemon.eventful = False
    life.page.apply_days(life.daemon.answer())
    pump()
    assert "It was easy. / Undo / Got it" in life.words


@pytest.mark.parametrize("key", [Qt.Key.Key_Escape, QKeySequence.StandardKey.Back])
def test_the_way_back_is_one_step_at_a_time(life: Life, key: Qt.Key | QKeySequence.StandardKey) -> None:
    life.click(TODAY)
    press(life.page.day.table, ERROR)
    hit(life.window, key)
    assert not slip(life).isVisible() and life.is_open
    hit(life.window, key)
    assert not life.is_open and life.window.isVisible()


def test_another_day_begins_without_what_was_asked_of_the_last_one(life: Life) -> None:
    life.click(TODAY)
    press(life.page.day.table, ERROR)
    life.page.open_day(YESTERDAY)
    pump()
    assert life.is_open and not slip(life).isVisible()


def test_neither_with_others_looking_on_nor_without_cortex(life: Life) -> None:
    life.click(TODAY)
    press(life.page.day.table, ERROR)
    life.others_look_on(rev=2)
    life.answer()
    assert not slip(life).isVisible() and life.page.day.table.parts == ()
    life.others_look_on(rev=3, watched=False)
    life.answer()
    press(life.page.day.table, ERROR)
    assert slip(life).isVisible()
    life.page.apply_away(STOPPED)
    pump()
    assert not slip(life).isVisible() and life.page.day.table.parts == ()
