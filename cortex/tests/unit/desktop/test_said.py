"""Saying that a stretch of the day was different: what is asked, what is heard, and how it ends."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from cortex.apps.desktop_shell.theme.metrics import GUTTER
from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.day_line import DayLine
from cortex.apps.desktop_shell.ui.typeset import natural_width
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.keyboard import is_by_key
from cortex.apps.desktop_shell.views.said import HowItWas
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import Part, SaidAct, Timetable
from cortex.scripts.generate_view_contracts import CALENDAR, ORDINARY
from cortex.services.presentation.day import compose_day
from cortex.services.presentation.facts import Facts, Stretch
from cortex.tests.support import desktop
from cortex.tests.support.desktop import picture, pixels, place, pump, spoken, until
from cortex.tests.unit.desktop.listening import everything_read_out

MINUTE = 60_000
ERROR, MORNING, AFTERNOON, HOURS = 0, 1, 2, 3
"""Parts of the ordinary day, in the order in which they are meant."""


def told(facts: Facts = ORDINARY) -> Timetable:
    return compose_day(facts, CALENDAR, rev=1).table


NOT_ONE_THING = replace(ORDINARY, pieces=ORDINARY.pieces[:1])
WAS_HARD = replace(
    ORDINARY,
    hard=[*ORDINARY.hard, Stretch(ORDINARY.pieces[1].start, ORDINARY.pieces[1].end, "hard going, as you said")],
)
WAS_EASY = replace(ORDINARY, hard=[])


class Desk:
    """The line and the slip under it, with somebody who presses, and all that Cortex hears."""

    def __init__(self, width: int = 400, facts: Facts = ORDINARY) -> None:
        self.line = DayLine(told(facts), "window", margin=GUTTER)
        self.slip = HowItWas(self.line)
        self.heard: list[SaidAct] = []
        self.slip.said.connect(self.heard.append)
        self.window = AppWindow("Test", (width, 320), (1, 1))
        column = Column(self.window, top=20)
        column.put(self.line)
        column.put(self.slip)
        self.window.show()
        self.window.activateWindow()
        desktop._kept.append(self.window)
        pump()

    def part(self, index: int) -> Part:
        return self.line.parts[index]

    def presses(self, index: int) -> Part:
        """By hand, in the middle of what is meant there."""

        part = self.part(index)
        [(_, begin, end, y)] = self.line.places([part])
        QTest.mouseClick(self.line, Qt.MouseButton.LeftButton, pos=QPoint(round((begin + end) / 2), round(y)))
        pump()
        return part

    def is_told(self, facts: Facts) -> None:
        self.line.set_table(told(facts))
        pump()

    @property
    def words(self) -> list[str]:
        """What stands in the slip, and what can be pressed there."""

        if not self.slip.isVisible():
            return []
        buttons = [*self.slip.answers, self.slip.undo, self.slip.leave]
        return [self.slip.sentence.text(), *(one.words for one in buttons if one.isVisible())]


# -- what is asked --------------------------------------------------------------


@pytest.mark.parametrize(("index", "words"), [
    (ERROR, ["8:41 to 9:08 was hard going: the same error.", "It was easy", "Never mind"]),
    (MORNING, ["9:14 to 10:08, with one thing.", "It wasn’t", "It was hard going", "Never mind"]),
    (HOURS + 1, ["10:28 to 10:55.", "It was hard going", "Never mind"]),
])
def test_a_press_opens_what_cortex_took_it_for_and_what_can_be_said(index: int, words: list[str]) -> None:
    desk = Desk()
    assert desk.words == []
    desk.presses(index)
    assert desk.words == words and desk.heard == []


@pytest.mark.parametrize("width", [400, 860, 1400])
def test_the_words_begin_with_the_stretch_or_as_far_to_the_left_as_they_need(width: int) -> None:
    desk = Desk(width)
    for index in range(len(desk.line.parts)):
        part = desk.part(index)
        desk.line.press(part)
        pump()
        [(_, begin, _, _)] = desk.line.places([part])
        left = place(desk.slip.sentence, desk.window).left()
        sentence = left + round(natural_width(desk.words[0], face("body")))
        right = max(sentence, place(desk.slip.leave, desk.window).right())
        assert GUTTER <= left <= max(GUTTER, round(begin)) and right <= width - GUTTER
        assert left == round(begin) or width - GUTTER - right <= 20, "no farther than that"


def test_the_highlighter_shows_which_stretch_is_meant_until_it_is_put_away() -> None:
    desk = Desk()
    part = desk.presses(AFTERNOON)
    [(_, begin, end, _)] = desk.line.places([part])
    there = [point.x() for point in pixels(picture(desk.line), DAY.mark)]
    assert abs(min(there) - begin) <= 1 and abs(max(there) + 1 - end) <= 1
    desk.slip.leave.click()
    now = desk.line.drawing().now
    there = [point.x() for point in pixels(picture(desk.line), DAY.mark)]
    assert now is not None and min(there) <= now <= max(there)


# -- what is heard --------------------------------------------------------------


@pytest.mark.parametrize(("index", "answer", "word", "after", "said"), [
    (AFTERNOON, 0, "not one thing", NOT_ONE_THING, "Then it wasn’t."),
    (AFTERNOON, 1, "hard", WAS_HARD, "It was hard going."),
    (ERROR, 0, "easy", WAS_EASY, "It was easy."),
])
def test_what_is_said_is_heard_and_can_be_taken_back(
    index: int, answer: int, word: str, after: Facts, said: str
) -> None:
    desk = Desk()
    part = desk.presses(index)
    before = desk.words
    desk.slip.answers[answer].click()
    assert desk.heard == [SaidAct.model_validate({"word": word, "start": part.start, "end": part.end})]
    desk.slip.answers[answer].click()
    assert len(desk.heard) == 1 and desk.words == before, "nobody has heard it yet, and once is enough"
    desk.is_told(after)
    assert desk.words == [said, "Undo", "Got it"]
    desk.slip.undo.click()
    assert desk.heard[1:] == [desk.heard[0].model_copy(update={"take_back": True})]
    assert desk.words[0] == said, "until that is heard as well"
    desk.is_told(ORDINARY)
    assert desk.words == before, "everything is as it was"
    desk.slip.answers[answer].click()
    assert desk.heard[2] == desk.heard[0], "and can be said again"


def test_what_was_heard_stands_where_it_was_said() -> None:
    desk = Desk()
    desk.presses(AFTERNOON)
    left = place(desk.slip.answers[0], desk.window).topLeft()
    desk.slip.answers[0].click()
    desk.is_told(NOT_ONE_THING)
    assert place(desk.slip.undo, desk.window).topLeft() == left
    desk.window.resize(440, 320)
    pump()
    wider = place(desk.slip.undo, desk.window).left()
    assert wider == left.x() + 40, "in a wider window as well"
    desk.slip.undo.click()
    desk.is_told(ORDINARY)
    assert place(desk.slip.answers[0], desk.window).left() == wider


def test_a_minute_that_passes_is_no_answer() -> None:
    desk = Desk()
    desk.presses(AFTERNOON)
    desk.slip.answers[0].click()
    later = replace(ORDINARY, now=ORDINARY.now + MINUTE)
    desk.is_told(later)
    assert desk.words[0] == "14:20 to 15:27, with one thing."
    desk.is_told(replace(later, pieces=ORDINARY.pieces[:1]))
    assert desk.words[0] == "Then it wasn’t."


def test_a_stretch_with_something_else_in_the_middle_of_it() -> None:
    """The morning from 8:32 to 10:15, pressed at 8:35. In the middle of it was an error, of which it
    is known that it was hard going."""

    start, end = told().parts[HOURS].start, told().parts[HOURS].end
    error = Stretch(start + 40 * MINUTE, end - 30 * MINUTE, "the same error")
    facts = replace(ORDINARY, pieces=[], hard=[error])
    desk = Desk(facts=facts)
    [(_, begin, _, y)] = desk.line.places([next(part for part in desk.line.parts if part.start == start)])
    QTest.mouseClick(desk.line, Qt.MouseButton.LeftButton, pos=QPoint(round(begin) + 1, round(y)))
    assert desk.words == ["8:32 to 10:15.", "It was hard going", "Never mind"]
    desk.slip.answers[0].click()
    desk.is_told(replace(facts, now=ORDINARY.now + MINUTE))
    assert desk.words[0] == "8:32 to 10:15.", "that is not what was said of the rest"
    desk.is_told(replace(facts, hard=[Stretch(start, end, "hard going, as you said")]))
    assert desk.words[0] == "It was hard going."
    desk.slip.undo.click()
    desk.is_told(facts)
    assert desk.words[0] == "8:32 to 10:15."


def test_what_nobody_takes_says_so_and_can_be_pressed_again(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Waiting, "LOST_MS", 30)
    desk = Desk()
    desk.presses(AFTERNOON)
    desk.slip.answers[0].click()
    until(desk.slip.trouble.isVisible)
    assert desk.slip.trouble.text() == "Cortex didn’t answer. Nothing has changed."
    assert desk.words[1:3] == ["It wasn’t", "It was hard going"]
    desk.slip.answers[0].click()
    assert len(desk.heard) == 2 and not desk.slip.trouble.isVisible()
    desk.is_told(NOT_ONE_THING)
    assert desk.words[0] == "Then it wasn’t."


# -- how it ends ----------------------------------------------------------------


def test_it_is_put_away_by_never_mind_by_the_same_stretch_and_beside_all_of_them() -> None:
    desk = Desk()
    desk.presses(AFTERNOON)
    desk.slip.leave.click()
    assert desk.words == []
    desk.presses(AFTERNOON)
    desk.presses(AFTERNOON)
    assert desk.words == []
    desk.presses(AFTERNOON)
    QTest.mouseClick(desk.line, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
    assert desk.words == []
    desk.presses(AFTERNOON)
    desk.slip.answers[0].click()
    desk.is_told(NOT_ONE_THING)
    desk.slip.leave.click()
    assert desk.words == [] and len(desk.heard) == 1


def test_another_stretch_takes_its_place() -> None:
    desk = Desk()
    desk.presses(AFTERNOON)
    desk.slip.answers[0].click()
    desk.presses(ERROR)
    assert desk.words[0].startswith("8:41 to 9:08")
    desk.is_told(NOT_ONE_THING)
    assert desk.words[0].startswith("8:41 to 9:08"), "the answer to the one before is not told here"
    desk.slip.answers[0].click()
    assert desk.heard[-1].word == "easy"


def test_nothing_of_it_waits_in_a_closed_window_or_for_others_to_read() -> None:
    desk = Desk()
    desk.presses(ERROR)
    desk.window.close()
    desk.window.show()
    pump()
    assert desk.words == []
    desk.presses(ERROR)
    desk.is_told(replace(ORDINARY, hide_words=True))
    assert desk.words == []


# -- with the keyboard, and for those who listen ----------------------------------


def test_the_whole_way_by_keyboard() -> None:
    desk = Desk()
    stretch = desk.line.stop_near(desk.part(MORNING).start)
    assert stretch is not None
    stretch.setFocus(Qt.FocusReason.TabFocusReason)

    def key(which: Qt.Key) -> str:
        QTest.keyClick(desk.window.focusWidget() or desk.window, which)
        pump()
        at = desk.window.focusWidget()
        assert is_by_key(at), "with a ring wherever it goes"
        return spoken(at) if at is not None else ""

    assert key(Qt.Key.Key_Return) == "It wasn’t"
    assert key(Qt.Key.Key_Return) == "It wasn’t", "until there is an answer"
    desk.is_told(replace(ORDINARY, pieces=ORDINARY.pieces[1:]))
    assert desk.window.focusWidget() is desk.slip.undo and is_by_key(desk.slip.undo)
    assert key(Qt.Key.Key_Tab) == "Got it"
    assert key(Qt.Key.Key_Return).endswith("the same error."), "back on the line, at the nearest"


def test_return_pressed_twice_opens_it_and_says_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    desk = Desk()
    stretch = desk.line.stop_near(desk.part(MORNING).start)
    assert stretch is not None
    stretch.setFocus(Qt.FocusReason.TabFocusReason)
    for _ in range(2):
        QTest.keyClick(desk.window.focusWidget(), Qt.Key.Key_Return)
    assert desk.words[0] == "9:14 to 10:08, with one thing." and desk.heard == []


def test_whoever_came_by_hand_says_nothing_with_the_space_bar() -> None:
    """It moves the page. Nobody sees a ring, so nobody knows that it would press something."""

    desk = Desk()
    desk.presses(MORNING)
    QTest.keyClick(desk.window.focusWidget() or desk.window, Qt.Key.Key_Space)
    QTest.keyClick(desk.window.focusWidget() or desk.window, Qt.Key.Key_Return)
    assert desk.heard == []
    QTest.keyClick(desk.window.focusWidget() or desk.window, Qt.Key.Key_Tab)
    assert desk.window.focusWidget() is desk.slip.answers[0], "and Tab goes on from here"


def test_a_hand_on_the_line_ends_the_way_by_keyboard() -> None:
    desk = Desk()
    stretch = desk.line.stop_near(desk.part(MORNING).start)
    assert stretch is not None
    stretch.setFocus(Qt.FocusReason.TabFocusReason)
    desk.presses(AFTERNOON)
    assert desk.words[0] == "14:20 to 15:27, with one thing."
    assert not is_by_key(desk.window.focusWidget()), "there is no ring any more"


def test_what_was_heard_is_read_out(monkeypatch: pytest.MonkeyPatch) -> None:
    said = everything_read_out(monkeypatch)
    desk = Desk()
    desk.presses(AFTERNOON)
    assert spoken(desk.slip) == "14:20 to 15:27, with one thing."
    desk.slip.answers[0].click()
    desk.is_told(NOT_ONE_THING)
    assert said == ["Then it wasn’t."] and spoken(desk.slip) == "Then it wasn’t."
