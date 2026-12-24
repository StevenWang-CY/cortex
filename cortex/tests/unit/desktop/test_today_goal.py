"""The first line: a goal, pressed to write another one where it stands."""

from __future__ import annotations

import random
from collections import Counter
from typing import Any

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QAccessible, QFont, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QMenu, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.theme.typeface import face, for_typing
from cortex.apps.desktop_shell.ui import text
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.pressable import Pressable
from cortex.apps.desktop_shell.ui.rows import Entry
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.ui.typeset import typeset
from cortex.apps.desktop_shell.views.today.goal import LONGEST
from cortex.apps.desktop_shell.views.today.headline import Headline
from cortex.apps.desktop_shell.views.today.model import QUESTION
from cortex.scripts.desktop_scenes import CHINESE, LONG, STOPPED
from cortex.tests.support.desktop import (
    chain,
    inked,
    picture,
    pixels,
    place,
    plain,
    pump,
    shown,
    spoken,
    until,
)
from cortex.tests.support.reading import read
from cortex.tests.support.today import Host, click, day, main_window, opened, place_of

GOAL = "finish the failing parser test"


@pytest.fixture
def host() -> Host:
    return opened()


def line(host: Host) -> QLineEdit:
    assert host.page.goal.field is not None, "nobody is writing"
    return host.page.goal.field.line


def begin(host: Host) -> QLineEdit:
    click(host.page.goal.headline)
    return line(host)


def rows(host: Host) -> list[str]:
    """What stands under the line, to be meant instead."""

    return [spoken(one) for one in host.page.goal.findChildren(Entry) if one.isVisible()]


def row(host: Host, words: str) -> Entry:
    [found] = [one for one in host.page.goal.findChildren(Entry) if spoken(one) == words]
    return found


def key(which: Qt.Key) -> None:
    here = QApplication.focusWidget()
    assert here is not None
    QTest.keyClick(here, which)
    pump()


def tab(times: int) -> list[str]:
    """What it leads to, one after the other."""

    found = []
    for _ in range(times):
        key(Qt.Key.Key_Tab)
        found.append(spoken(QApplication.focusWidget()))
    return found


class Frames(QObject):
    """Where each part of the page was whenever anything of it was drawn: while somebody wrote, and
    while nobody did."""

    def __init__(self, host: Host) -> None:
        super().__init__()
        self.host = host
        self.seen: dict[bool, list[list[QRect]]] = {True: [], False: []}
        QApplication.instance().installEventFilter(self)

    @called_by_qt
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() is QEvent.Type.Paint and isinstance(watched, QWidget):
            page = self.host.page
            first = page.goal.field or page.goal.headline
            self.seen[page.goal.field is not None].append(
                [place(part, self.host.window) for part in (first, page.detail, page.timetable, page.foot)]
            )
        return False


def test_nothing_is_drawn_anywhere_but_where_it_stays(host: Host) -> None:
    """Whoever presses the goal does not see the line come up from below."""

    frames = Frames(host)
    begin(host)
    host.page.goal.end()
    pump()
    QApplication.instance().removeEventFilter(frames)
    for seen in frames.seen.values():
        assert seen and [frame for frame in seen if frame != seen[-1]] == []


@pytest.mark.parametrize("ends", ["Escape", "Return"])
def test_a_goal_can_be_written_from_the_foot_and_stands_at_the_top(host: Host, ends: str) -> None:
    """There the day was told until then. Whoever thinks better of it is back where they were."""

    told, foot = day("no goal", rev=2), host.page.foot
    host.tells(told)
    foot.goal.setFocus(Qt.FocusReason.TabFocusReason)
    key(Qt.Key.Key_Space)
    written = line(host)
    assert written.hasFocus() and not foot.goal.isVisible() and not host.page.sentence.isVisible()
    assert host.page.detail.text() == f"{told.title} {told.detail}"
    QTest.keyClicks(written, "Fix the parser")
    key(Qt.Key.Key_Escape if ends == "Escape" else Qt.Key.Key_Return)
    if ends == "Escape":
        assert host.page.sentence.text() == "Working since 13:58." and host.said == []
        assert foot.goal.hasFocus() and ring_of(foot.goal).around is foot.goal
        return
    assert host.said == [("goal_set", "Fix the parser")]
    assert host.page.goal.headline.goal == "Fix the parser" and host.page.goal.headline.hasFocus()
    assert not host.page.sentence.isVisible() and not foot.goal.isVisible(), "until Cortex has answered"
    host.tells(day(rev=3, title="Fix the parser"))
    assert host.page.goal.headline.isVisible() and host.page.goal.headline.hasFocus()


def write(host: Host, words: str) -> None:
    QTest.keyClicks(begin(host), words)
    key(Qt.Key.Key_Return)


# -- writing ----------------------------------------------------------------


def test_one_click_a_few_words_and_return(host: Host) -> None:
    here = begin(host)
    assert here.hasFocus() and here.selectedText() == GOAL, "whoever types writes another one"
    QTest.keyClicks(here, "  answer   the reviewers ")
    assert host.said == []
    key(Qt.Key.Key_Return)
    assert host.said == [("goal_set", "answer the reviewers")]
    assert host.page.goal.field is None and "answer the reviewers" in host.words()


def test_the_page_stays_while_somebody_writes_and_only_makes_room(host: Host) -> None:
    """Under the line stands what one could also mean, and the three ways out. Nothing goes away,
    and what is above the line and at the foot does not move."""

    def tops() -> dict[str, int]:
        return {seen.words: seen.part.mapTo(host.window, seen.box.topLeft()).y() for seen in read(host.window)}

    before = tops()
    begin(host)
    now = tops()
    offered, ways = ["write chapter two", "answer the reviewers"], ["Set the goal", "No goal", "Never mind"]
    assert set(now) == set(before) - {GOAL} | {*offered, *ways}, "the present goal is in the line already"
    assert sorted(offered, key=now.__getitem__) == offered
    assert now[offered[-1]] < min(now[way] for way in ways) and len({now[way] for way in ways}) == 1
    assert now["Pause"] == before["Pause"] and now["End the day"] == before["End the day"]
    room = {now[words] - before[words] for words in set(now) & set(before) - {"Pause", "End the day"}}
    assert len(room) == 1 and 50 < min(room) < 180, "everything between them by the same"
    key(Qt.Key.Key_Escape)
    assert tops() == before


def test_a_second_window_is_never_opened(host: Host) -> None:
    """A part without a place would become one, and take the keyboard away from the line."""

    windows = QApplication.topLevelWidgets()
    host.window.setFocus()
    for _ in range(2):
        host.page.goal.begin()
    here = line(host)
    assert QApplication.topLevelWidgets() == windows
    pump(10)
    assert line(host) is here and here.hasFocus()
    assert host.page.findChildren(QLineEdit) == [here]


def test_nothing_is_left_of_a_line_that_nobody_writes_on_any_more(host: Host) -> None:
    for _ in range(3):
        begin(host)
        key(Qt.Key.Key_Escape)
        assert host.page.findChildren(QLineEdit) == []


def test_the_very_first_goal_has_none_before_it(host: Host) -> None:
    host.tells(day("nothing yet", rev=2, recent_goals=()))
    begin(host)
    assert rows(host) == [] and tab(3) == ["Set the goal", "Never mind", "Pause"]


def test_escape_leaves_the_goal_as_it_is(host: Host) -> None:
    QTest.keyClicks(begin(host), "something half written")
    key(Qt.Key.Key_Escape)
    assert host.said == [] and host.page.goal.headline.goal == GOAL
    QTest.keyClick(host.window, Qt.Key.Key_Escape)
    assert host.window.isVisible(), "whoever presses it twice to be sure keeps the window"


def test_escape_ends_it_from_every_row_too(host: Host) -> None:
    offered = ["write chapter two", "answer the reviewers", "Set the goal", "No goal", "Never mind"]
    for down in (1, 3, 5):
        begin(host)
        assert tab(down) == offered[:down]
        key(Qt.Key.Key_Escape)
        assert host.page.goal.field is None and host.window.isVisible() and host.said == []


def test_a_goal_from_before_takes_one_press(host: Host) -> None:
    QTest.keyClicks(begin(host), "wri")
    QTest.mouseClick(*place_of(row(host, "write chapter two")))
    pump()
    assert host.said == [("goal_set", "write chapter two")], "and what was written half does not count"


def test_the_latest_three_are_offered(host: Host) -> None:
    """More of them would push the day out of the window."""

    goals = [f"goal {number}" for number in range(12)]
    host.tells(day(rev=2, recent_goals=(GOAL, *goals)))
    begin(host)
    assert rows(host) == goals[:3]


def test_no_goal_is_an_answer_too(host: Host) -> None:
    begin(host)
    click(host.button("No goal"))
    assert host.said == [("goal_set", "")] and QUESTION in host.words()
    host.tells(day("no goal", rev=2))
    begin(host)
    assert "No goal" not in host.words(), "there is none to give up"


@pytest.mark.parametrize("by_key", [True, False])
def test_there_is_something_to_press_when_one_is_done(host: Host, by_key: bool) -> None:
    """Not everybody knows that Return and Escape do the same."""

    for way, said in (("Never mind", []), ("Set the goal", [("goal_set", "answer the reviewers")])):
        QTest.keyClicks(begin(host), "answer the reviewers")
        if by_key:
            host.button(way).setFocus(Qt.FocusReason.TabFocusReason)
            key(Qt.Key.Key_Space)
        else:
            QTest.mouseClick(*place_of(host.button(way)))
            pump()
        assert host.said == said and host.page.goal.field is None
        assert host.page.goal.headline.goal == (said[0][1] if said else GOAL)


def test_whoever_wipes_the_line_has_no_goal(host: Host) -> None:
    begin(host)
    key(Qt.Key.Key_Backspace)
    key(Qt.Key.Key_Return)
    assert host.said == [("goal_set", "")]


@pytest.mark.parametrize("written", [GOAL, f"  {GOAL} "])
def test_the_same_goal_is_no_news(host: Host, written: str) -> None:
    QTest.keyClicks(begin(host), written)
    key(Qt.Key.Key_Return)
    assert host.said == [] and host.page.goal.field is None


def test_a_goal_has_an_end(host: Host) -> None:
    QTest.keyClicks(begin(host), "a" * (LONGEST + 20))
    key(Qt.Key.Key_Return)
    assert host.said == [("goal_set", "a" * LONGEST)]


def test_there_is_one_highlight_and_it_is_where_the_next_letter_goes(host: Host) -> None:
    """The marker waits until the old goal is no longer marked."""

    def marker() -> list[QPoint]:
        return pixels(picture(host.page.timetable), DAY.mark)

    assert marker()
    here = begin(host)
    assert not marker() and pixels(picture(here), DAY.mark)
    QTest.keyClicks(here, "a")
    assert marker() and not pixels(picture(here), DAY.mark)
    here.selectAll()
    assert not marker()
    key(Qt.Key.Key_Escape)
    assert marker()


# -- going elsewhere --------------------------------------------------------


@pytest.mark.parametrize("way", ["the window is closed", "another place"])
def test_what_is_written_counts_for_those_who_leave_the_page(host: Host, way: str) -> None:
    QTest.keyClicks(begin(host), "answer the reviewers")
    host.window.close() if way == "the window is closed" else host.page.hide()
    pump()
    assert host.said == [("goal_set", "answer the reviewers")] and host.page.goal.field is None


@pytest.mark.parametrize(("state", "words", "then"), [
    ("two Macs", "Pause", None), ("two Macs", "End the day", "paused"), ("two Macs", "Continue here", "picked"),
    ("two Macs", "test_parser.py, line 212", "picked"), ("paused", "Resume", "paused"),
    ("day ended", "parser.py, line 88", "picked_for_tomorrow"),
    ("day ended", "Quit Cortex", "remedy_wanted"),
])
@pytest.mark.parametrize("by_key", [False, True])
def test_whoever_presses_something_else_is_done_with_the_goal(
    host: Host, state: str, words: str, then: str | None, by_key: bool
) -> None:
    """First it is set, and then the other thing happens. Before the button of the mouse is let
    go, nothing moves from under the pointer."""

    QTest.keyClicks(begin(host), "answer the reviewers")
    host.tells(day(state, rev=2))
    host.said.clear()
    [other] = [one for one in host.window.findChildren(Pressable) if one.isVisible() and one.words == words]
    stood = place_of(other)
    if by_key:
        other.setFocus(Qt.FocusReason.TabFocusReason)
        key(Qt.Key.Key_Space)
    else:
        QTest.mousePress(*stood)
        pump()
        assert host.said == [] and place_of(other) == stood
        QTest.mouseRelease(*stood)
        pump()
    assert host.said[0] == ("goal_set", "answer the reviewers") and host.page.goal.field is None
    assert [name for name, _ in host.said[1:]] == ([then] if then else [])


def test_tab_only_looks_around(host: Host) -> None:
    here = begin(host)
    QTest.keyClicks(here, "answer the rev")
    assert tab(7)[-1] == "Mac Studio, Continue here"
    assert host.said == [] and line(host) is here and here.text() == "answer the rev"
    for _ in range(7):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Backtab)
    assert here.hasFocus()


def test_half_a_word_is_no_goal_because_another_window_is_in_front(host: Host) -> None:
    """Somebody looks up what the task was called, and comes back to what they have written."""

    here = begin(host)
    QTest.keyClicks(here, "answer the rev")
    other = shown(Text("the editor"))
    until(other.isActiveWindow)
    pump()
    assert host.said == [] and line(host) is here
    other.close()
    host.window.activateWindow()
    until(host.window.isActiveWindow)
    assert here.hasFocus() and here.text() == "answer the rev"
    QTest.keyClicks(here, "iewers")
    key(Qt.Key.Key_Return)
    assert host.said == [("goal_set", "answer the reviewers")]


def test_neither_the_dock_nor_a_menu_over_the_line_is_elsewhere(host: Host) -> None:
    here = begin(host)
    QTest.keyClicks(here, "answer the")
    host.window.showMinimized()
    pump()
    host.window.showNormal()
    host.window.activateWindow()
    until(host.window.isActiveWindow)
    menu = QMenu(here)
    menu.addAction("Paste")
    menu.popup(host.window.pos())
    pump()
    menu.close()
    pump()
    assert host.said == [] and line(host) is here and here.text() == "answer the"


def test_a_press_on_nothing_changes_nothing(host: Host) -> None:
    here = begin(host)
    QTest.keyClicks(here, "answer the")
    QTest.mouseClick(*place_of(host.page.detail))
    pump()
    assert host.said == [] and line(host) is here and here.hasFocus()


def test_whoever_goes_to_another_place_is_not_called_back() -> None:
    made, said = main_window(), []
    made.today.goal_set.connect(said.append)
    click(made.today.goal.headline)
    QTest.keyClicks(made.today.goal.field.line, "answer the reviewers")
    days = made.head.places.places[1]
    QTest.mouseClick(*place_of(days))
    pump()
    assert said == ["answer the reviewers"] and made.place == "days" and days.hasFocus()


# -- documents meanwhile ----------------------------------------------------


def test_nobody_takes_the_words_from_whoever_is_writing(host: Host) -> None:
    here = begin(host)
    QTest.keyClicks(here, "answer the")
    host.tells(day(rev=2, title="from the other Mac"))
    host.tells(day("paused", rev=3))
    assert here.text() == "answer the" and here.hasFocus()
    assert {f"Paused until 16:32. {day('paused').detail}", "Resume"} <= set(host.words())
    QTest.keyClicks(here, " reviewers")
    key(Qt.Key.Key_Return)
    assert host.said[-1] == ("goal_set", "answer the reviewers")
    assert {"Paused until 16:32.", day("paused").detail} <= set(host.words()), "that is not about a goal"


def test_whoever_changes_nothing_does_not_take_back_what_the_other_mac_has_changed(host: Host) -> None:
    for rev, way in ((2, Qt.Key.Key_Return), (4, Qt.Key.Key_Escape)):
        begin(host)
        host.tells(day(rev=rev, title="from the other Mac"))
        key(way)
        assert host.said == [] and host.page.goal.headline.goal == "from the other Mac"
        host.tells(day(rev=rev + 1))


@pytest.mark.parametrize("what", ["the screen is shared", "and Cortex is paused", "Cortex has gone"])
def test_what_nobody_may_see_or_hear_is_dropped(host: Host, what: str) -> None:
    QTest.keyClicks(begin(host), "something private")
    if what == "Cortex has gone":
        host.page.apply_away(STOPPED)
        pump()
    else:
        paused = day("paused").quieted if what == "and Cortex is paused" else None
        host.tells(day("screen shared", rev=2, quieted=paused))
    assert host.page.goal.field is None and "goal_set" not in [name for name, _ in host.said]
    assert not {"something private", "write chapter two", "Set the goal"} & set(host.words())


# -- until Cortex has answered ----------------------------------------------


def test_the_new_goal_stands_there_at_once_and_an_old_document_does_not_bring_back_the_last(host: Host) -> None:
    write(host, "answer the reviewers")
    assert day().detail not in " ".join(host.words()), "that was about the other goal"
    host.tells(day(rev=2, detail="One hour twenty on it, since 14:08."))
    assert "answer the reviewers" in host.words() and "One hour twenty on it, since 14:08." not in host.words()
    host.tells(day(rev=3, title="answer the reviewers", detail="Just begun."))
    assert {"answer the reviewers", "Just begun."} <= set(host.words())


@pytest.mark.parametrize(("state", "unset"), [
    ("two Macs", "Cortex didn’t answer. The goal is still the old one."),
    ("nothing yet", "Cortex didn’t answer. The goal is not set."),
])
def test_a_goal_that_nobody_has_heard_of_is_in_the_line_again(
    state: str, unset: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Taking it back without a word would cost what somebody has written."""

    host, heard = opened(day(state)), []
    monkeypatch.setattr(text, "say", lambda _part, words: heard.append(words))
    write(host, "read the answer of the reviewers")
    for time in (1, 2):
        assert host.said == [("goal_set", "read the answer of the reviewers")] * time and host.page.goal.field is None
        host.waits_in_vain()
        here = line(host)
        assert here.hasFocus() and here.text() == "read the answer of the reviewers"
        assert unset in host.words() and heard[-1] == unset
        key(Qt.Key.Key_Return)
    host.waits_in_vain()
    key(Qt.Key.Key_Escape)
    assert host.page.goal.headline.goal == (GOAL if state == "two Macs" else "")
    assert len(host.said) == 3 and unset not in host.words()


def test_an_answer_that_comes_late_is_one(host: Host) -> None:
    write(host, "answer the reviewers")
    host.waits_in_vain()
    host.tells(day(rev=2, title="answer the reviewers", detail="Just begun."))
    assert host.page.goal.field is None and {"answer the reviewers", "Just begun."} <= set(host.words())


def test_the_line_that_is_open_again_takes_the_keyboard_from_nobody(host: Host) -> None:
    write(host, "answer the reviewers")
    end = host.button("End the day")
    end.setFocus(Qt.FocusReason.TabFocusReason)
    host.waits_in_vain()
    assert end.hasFocus() and line(host).text() == "answer the reviewers"


def test_whoever_writes_the_next_goal_meanwhile_keeps_those_words(host: Host) -> None:
    write(host, "answer the reviewers")
    here = begin(host)
    assert here.selectedText() == "answer the reviewers"
    QTest.keyClicks(here, "read the")
    host.waits_in_vain()
    assert line(host) is here and here.text() == "read the"
    assert "Cortex didn’t answer. The goal is still the old one." in host.words()


def test_in_a_window_that_was_closed_meanwhile_it_waits(host: Host) -> None:
    write(host, "answer the reviewers")
    host.window.close()
    host.waits_in_vain()
    host.window.show()
    pump()
    assert line(host).text() == "answer the reviewers"
    assert "Cortex didn’t answer. The goal is still the old one." in host.words()


def test_during_a_pause_nobody_can_say_what_became_of_it(host: Host) -> None:
    """The first line is about the pause then. Afterwards it is the new goal, or the question comes."""

    for rev, taken in ((2, True), (4, False)):
        here = begin(host)
        host.tells(day("paused", rev=rev))
        QTest.keyClicks(here, goal := f"goal {rev}")
        key(Qt.Key.Key_Return)
        host.waits_in_vain()
        assert host.page.goal.field is None and "Paused until 16:32." in host.words()
        host.tells(day(rev=rev + 1, title=goal if taken else "goal 2"))
        assert (host.page.goal.field is None) is taken


def test_back_to_the_goal_that_is_still_in_force(host: Host) -> None:
    """The first change is on its way. The second one takes it back, and has to be sent as well.
    Cortex may answer both at once, and then nothing has changed."""

    write(host, "answer the reviewers")
    assert day().detail not in " ".join(host.words())
    write(host, GOAL)
    assert host.said == [("goal_set", "answer the reviewers"), ("goal_set", GOAL)]
    host.tells(day(rev=2))
    assert {GOAL, day().detail} <= set(host.words()), "nobody waits for what is so"
    host.waits_in_vain()
    assert host.page.goal.field is None


# -- the keyboard -----------------------------------------------------------


def test_a_second_return_does_not_begin_all_over_again(host: Host) -> None:
    write(host, "answer the reviewers")
    key(Qt.Key.Key_Return)
    assert host.page.goal.field is None and len(host.said) == 1


@pytest.mark.parametrize("twice", [Qt.Key.Key_Return, Qt.Key.Key_Space])
def test_a_key_pressed_twice_on_the_goal_opens_it_and_writes_nothing(
    host: Host, twice: Qt.Key, monkeypatch: pytest.MonkeyPatch
) -> None:
    """All of the goal is marked. A space would stand in its place."""

    host.page.goal.headline.setFocus(Qt.FocusReason.TabFocusReason)
    monkeypatch.setattr(Ask, "JUST_NOW", 60.0)
    for _ in range(2):
        key(twice)
    assert line(host).text() == GOAL and line(host).hasFocus()
    key(Qt.Key.Key_Escape)
    begin(host)
    QTest.keyClicks(line(host), "a b")
    assert line(host).text() == "a b", "whoever has clicked can write at once"


def test_a_double_click_on_the_goal_marks_all_of_it(host: Host, monkeypatch: pytest.MonkeyPatch) -> None:
    """The second half of it hits the line that stands there by then."""

    def second_half(here: QLineEdit) -> None:
        at, left = QPointF(here.rect().center()), Qt.MouseButton.LeftButton
        kind, keys = QMouseEvent.Type.MouseButtonDblClick, Qt.KeyboardModifier.NoModifier
        QApplication.sendEvent(here, QMouseEvent(kind, at, here.mapToGlobal(at), left, left, keys))

    here = begin(host)
    monkeypatch.setattr(Ask, "JUST_NOW", 60.0)
    second_half(here)
    assert here.selectedText() == GOAL
    monkeypatch.setattr(Ask, "JUST_NOW", 0.0)
    second_half(here)
    assert here.selectedText() in GOAL.split(), "later it marks a word, as everywhere"


@pytest.mark.parametrize("by_key", [True, False])
def test_whoever_came_by_keyboard_is_back_where_they_were(host: Host, by_key: bool) -> None:
    headline = host.page.goal.headline
    headline.setFocus(Qt.FocusReason.TabFocusReason)
    if by_key:
        key(Qt.Key.Key_Space)
    else:
        click(headline)
    QTest.keyClicks(line(host), "answer the reviewers")
    key(Qt.Key.Key_Return)
    assert headline.hasFocus() is by_key and (ring_of(headline).around is headline) is by_key
    assert host.window.focusWidget() is (headline if by_key else host.window)


def hint(part: QWidget) -> str:
    """What is read out after its words. A description may be read in their place."""

    found = QAccessible.queryAccessibleInterface(part)
    assert found.text(QAccessible.Text.Description) == ""
    return found.text(QAccessible.Text.Help)


def test_what_is_said_about_the_line(host: Host) -> None:
    headline = host.page.goal.headline
    assert (spoken(headline), hint(headline)) == (GOAL, "Change the goal")
    at_rest = [spoken(stop) for stop in chain(host.window)]
    assert spoken(begin(host)) == QUESTION
    [group] = [one for one in host.page.goal.findChildren(Group) if one.isVisible()]
    assert group.accessibleName() == "Goals you had before"
    assert [spoken(stop) for stop in chain(host.window)] == [
        QUESTION, "write chapter two", "answer the reviewers", "Set the goal", "No goal", "Never mind", *at_rest[1:],
    ]
    key(Qt.Key.Key_Escape)
    assert [spoken(stop) for stop in chain(host.window)] == at_rest
    host.tells(day("nothing yet", rev=2))
    assert (spoken(headline), hint(headline)) == (QUESTION, "Set a goal")


# -- how it looks -----------------------------------------------------------


def first_letter(host: Host, part: Any, baseline: int) -> QRect:
    """Where the ink of an "H" at the very beginning is, in the window."""

    found = inked(picture(part).copy(0, 0, 10, baseline + 2))
    return found.translated(part.mapTo(host.window, QPoint(0, 0)))


@pytest.mark.parametrize("goal", ["HHH", "HHH and the rest of what this line has room for", f"HHH {LONG}"])
def test_the_first_letter_stays_where_it_is(goal: str) -> None:
    """For a goal of one line, of two, and for one that is a paragraph."""

    host = opened(day(title=goal))
    headline = host.page.goal.headline
    rest = first_letter(host, headline, face(headline.role).baseline)
    here: Any = begin(host)
    here.deselect()
    writing = first_letter(host, here, here.baseline)
    assert abs(writing.left() - rest.left()) <= 1 and abs(writing.bottom() - rest.bottom()) <= 1
    assert rest.left() == 24, "on the edge of the page, where everything else begins"


WIDE = 900
"""Pixels of a window in which a goal has room in large letters."""


def test_an_ordinary_goal_can_be_read_while_it_is_written(host: Host) -> None:
    """One writes on one line, and a headline has two. In its letters the end of a goal would push
    the beginning out of the line."""

    for words in ("write the section about tokens", CHINESE):
        here = begin(host)
        QTest.keyClicks(here, words) if words.isascii() else here.setText(words)
        assert here.font().pixelSize() == face("title").size < face("lead").size
        assert here.fontMetrics().horizontalAdvance(words) < here.width()
        key(Qt.Key.Key_Escape)


def test_where_there_is_room_the_question_stays_where_it_is(host: Host) -> None:
    host.tells(day("nothing yet", rev=2))
    host.window.resize(WIDE, host.window.height())
    pump()
    before = picture(host.page.goal.headline)
    headline = host.page.goal.headline.mapTo(host.window, QPoint(0, 0))
    here = begin(host)
    assert face("lead").size == here.font().pixelSize(), "in letters of the same size"
    after = picture(host.window).copy(QRect(headline, before.size()))
    assert abs(inked(after).right() - inked(before).right()) <= 4


@pytest.mark.parametrize(("width", "scale", "outlined"), [
    (WIDE, 2.0, True), (WIDE, 1.0, False), (400, 2.0, False), (400, 1.0, False),
])  # fmt: skip
def test_letters_are_as_heavy_as_at_rest_on_every_screen(
    host: Host, width: int, scale: float, outlined: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """macOS thickens small letters. On a fine screen those of the headline are large ones."""

    host.tells(day("nothing yet", rev=2))
    host.window.resize(width, host.window.height())
    pump()
    monkeypatch.setattr(host.page.goal, "devicePixelRatioF", lambda: scale)
    weight, large = QFont.Tag.fromString("wght"), face("lead" if width == WIDE else "title")
    wanted = large.font if outlined else for_typing(large)
    assert begin(host).font().variableAxisValue(weight) == wanted.variableAxisValue(weight)


def test_a_short_goal_is_large_and_a_long_one_a_paragraph() -> None:
    headline = Headline()
    shown(headline)
    for goal, lines, size in ((GOAL, 2, 35), (CHINESE, 1, 35), (LONG, 4, 28)):
        headline.show_goal(goal)
        block = headline.set_in(352)
        assert (len(block.lines), block.height) == (lines, lines * size) and not block.cut
        assert not headline.toolTip()
    headline.show_goal(LONG * 2)
    assert headline.set_in(352).cut and plain(headline.toolTip()) == LONG * 2
    headline.window().resize(900, 300)
    pump()
    assert not headline.toolTip(), "where there is room for all of it"


def test_whatever_somebody_writes_large_letters_take_two_lines_at_the_most() -> None:
    """More than that is a paragraph. It is smaller, and has four."""

    chance = random.Random(7)
    lead, headline, seen = face("lead"), Headline(), set()
    for number in range(150):
        words = [chance.choice(["a", "the", "parser", "reviewers", "understands"]) for _ in range(number % 40)]
        letters = "".join(chance.choice(CHINESE) for _ in range(number % 60))
        headline.show_goal(goal := " ".join(words) if number % 2 else letters)
        block = headline.set_in(352)
        large, lines = block.height == len(block.lines) * lead.line, len(block.lines)
        assert large is (len(typeset(goal or QUESTION, lead, 352, even=True).lines) < 3)
        assert lines <= (2 if large else 4)
        seen.add((large, lines, block.cut))
    assert {(True, 1, False), (True, 2, False), (False, 4, False), (False, 4, True)} <= seen


def test_what_does_not_fit_is_under_the_pointer_from_the_beginning() -> None:
    """The page hears its first document before it has a place in a window."""

    goal = f"{LONG}, and draw the pictures that belong to it"
    host = opened(day(title=goal))
    assert plain(host.page.goal.headline.toolTip()) == goal


def test_a_goal_and_a_sentence_stand_in_the_same_place_and_so_does_the_line_below(host: Host) -> None:
    """The first line changes from one to the other with every pause. What hangs below it, as
    in a "y", takes no room of its own."""

    title, detail = "Paused until you say so.", "Just begun."

    def places() -> list[QRect]:
        seen = [one for one in read(host.window) if one.words in (title, detail)]
        return [one.box.translated(one.part.mapTo(host.window, QPoint(0, 0))) for one in seen]

    host.tells(day(rev=2, title=title, detail=detail))
    assert host.page.goal.isVisible()
    before = places()
    host.tells(day("paused", rev=3, title=title, detail=detail))
    assert not host.page.goal.isVisible() and len(before) == 2 and places() == before


def test_the_pointer_shows_that_the_first_line_can_be_pressed(host: Host) -> None:
    """A goal is underlined. The question, where nothing is to be changed yet, becomes dark."""

    headline = host.page.goal.headline

    def fullest_row(pointed: bool) -> int:
        """How many pixels of it have the darkest ink: with a line under it, all of them."""

        headline.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, pointed)
        rows = Counter(point.y() for point in pixels(picture(headline), DAY.ink))
        return max(rows.values(), default=0)

    assert fullest_row(False) < 100 and fullest_row(True) > 200
    host.tells(day("nothing yet", rev=2))
    assert fullest_row(False) == 0 and 40 < fullest_row(True) < 150


def test_the_beginning_of_a_long_goal_is_what_one_sees_first() -> None:
    host = opened(day(title=LONG))
    here = begin(host)
    assert here.selectedText() == LONG and here.cursorPosition() == 0
