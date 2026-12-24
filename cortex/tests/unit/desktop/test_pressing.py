"""Buttons, the question that is a button, switches, places: pressed by mouse, key and VoiceOver."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from typing import get_args

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QAccessible, QColor, QImage, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.theme.motion import SLOW_MS
from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.arrange import Bar
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button, ButtonKind
from cortex.apps.desktop_shell.ui.places import Places
from cortex.apps.desktop_shell.ui.rows import Entry, Item
from cortex.apps.desktop_shell.ui.stops import Route
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.typeset import natural_width
from cortex.tests.support.desktop import (
    Painted,
    assert_nothing_clipped,
    assert_order_follows_the_page,
    assert_readable,
    chain,
    contrast,
    picture,
    pixels,
    plain,
    pump,
    role,
    shown,
    spoken,
    until,
)
from cortex.tests.support.reading import read

HERE = replace(face("row"), weight=620)


def bar(*parts: QWidget) -> Bar:
    line = Bar()
    for part in parts:
        line.put(part)
    return line


def press_as_voiceover_does(part: QWidget) -> None:
    found = QAccessible.queryAccessibleInterface(part)
    found.actionInterface().doAction("Press")


# -- buttons ----------------------------------------------------------------


@pytest.mark.parametrize("kind", ["main", "plain", "marked", "stop"])
def test_every_button_answers_mouse_space_return_and_voiceover(kind: ButtonKind) -> None:
    button = Button("Do both", kind)
    heard: list[bool] = []
    button.clicked.connect(lambda on: heard.append(on))
    shown(bar(button))
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    QTest.keyClick(button, Qt.Key.Key_Space)
    QTest.keyClick(button, Qt.Key.Key_Return)
    assert len(heard) == 3
    press_as_voiceover_does(button)
    until(lambda: len(heard) == 4)
    assert role(button) is QAccessible.Role.Button and spoken(button) == "Do both"


def test_a_key_held_down_presses_once() -> None:
    pressed: list[bool] = []
    button = Button("Undo all")
    shown(button)
    button.clicked.connect(lambda: pressed.append(True))
    for again in (False, True, True):
        QApplication.sendEvent(button, QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier, "\r", again
        ))
    assert pressed == [True]


def test_a_button_held_down_lets_go_when_the_keyboard_moves_on() -> None:
    button, other = Button("Do both", "main"), Button("Not now")
    heard: list[bool] = []
    button.clicked.connect(lambda on: heard.append(on))
    shown(bar(button, other))
    button.setFocus()
    QTest.keyPress(button, Qt.Key.Key_Space)
    assert button.isDown()
    other.setFocus()
    assert not button.isDown() and heard == []


def test_a_busy_button_waits_and_keeps_the_keyboard() -> None:
    button, other = Button("Pause", "main"), Button("Other")
    heard: list[bool] = []
    button.clicked.connect(lambda on: heard.append(on))
    shown(bar(button, other))
    button.setFocus(Qt.FocusReason.TabFocusReason)
    at_rest = picture(button)
    for noticed in (False, True):
        button.set_busy(True, "Pausing…")
        if noticed:
            button.notice()
        assert button.hasFocus() and (picture(button) == at_rest) is not noticed, "nothing blinks"
        assert spoken(button) == ("Pausing…" if noticed else "Pause")
        assert QAccessible.queryAccessibleInterface(button).state().disabled == noticed
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        QTest.keyClick(button, Qt.Key.Key_Return)
        press_as_voiceover_does(button)
        pump(20)
        assert heard == [], "it is deaf from the first moment"
    button.set_busy(False)
    QTest.keyClick(button, Qt.Key.Key_Space)
    assert heard == [False] and spoken(button) == "Pause"


def test_an_answer_that_comes_at_once_was_never_to_be_seen() -> None:
    button = Button("Pause", "main")
    shown(bar(button))
    at_rest = picture(button)
    button.set_busy(True, "Pausing…")
    button.set_busy(False)
    QTest.qWait(SLOW_MS + 60)
    assert picture(button) == at_rest and spoken(button) == "Pause" and button.isEnabled()
    button.set_busy(True, "Pausing…")
    until(lambda: spoken(button) == "Pausing…")
    assert not button.isEnabled(), "one that takes longer is"


def test_a_button_that_waits_has_room_for_what_it_says() -> None:
    button, beside = Button("Undo", "marked"), Button("Got it")
    window = shown(bar(button, beside))
    for busy, words in ((True, "Taking both of them back…"), (False, "Undo")):
        button.set_busy(busy, words)
        button.notice()
        pump()
        assert button.width() == button.sizeHint().width() == beside.x() - button.x() - 18
        assert [one.words for one in read(window)] == [words, "Got it"]


@pytest.mark.parametrize("why", ["busy", "off"])
@pytest.mark.parametrize("kind", ["main", "plain", "marked", "stop"])
def test_what_cannot_be_pressed_looks_like_it(kind: ButtonKind, why: str) -> None:
    ready, waits = Button("Undo both", kind), Button("Undo both", kind)
    waits.set_busy(True) if why == "busy" else waits.setEnabled(False)
    waits.notice()
    window = shown(bar(ready), bar(waits))
    before, after = picture(ready), picture(waits)
    assert pixels(after, DAY.ink_3) and not pixels(after, DAY.mark) and not pixels(after, DAY.ink)
    assert not pixels(before, DAY.ink_3)
    assert (after.pixelColor(0, 13) == DAY.rule) == (kind in ("main", "marked")), "an outline instead of a ground"
    assert_readable(window)


def rows_of(image: QImage, colour: QColor) -> set[int]:
    """The lines of pixels that are this colour nearly all the way."""

    count = Counter(point.y() for point in pixels(image, colour))
    return {row for row, wide in count.items() if wide > 0.8 * image.width()}


def test_each_kind_shows_what_it_is_and_when_the_pointer_is_over_it() -> None:
    made = {kind: Button("Undo both", kind) for kind in get_args(ButtonKind)}
    window = shown(*(bar(button) for button in made.values()))
    before = {kind: picture(button) for kind, button in made.items()}
    assert pixels(before["main"], DAY.ink) and pixels(before["plain"], DAY.ink_2)
    assert pixels(before["marked"], DAY.mark) and pixels(before["stop"], DAY.stop)
    for button in made.values():
        button.setAttribute(Qt.WidgetAttribute.WA_UnderMouse)
        button.update()
    over = {kind: picture(button) for kind, button in made.items()}
    assert pixels(over["plain"], DAY.ink) and not pixels(before["plain"], DAY.ink)
    lighter = over["main"].pixelColor(6, 15)
    assert before["main"].pixelColor(6, 15) == DAY.ink != lighter and contrast(lighter, DAY.paper) > 7
    assert rows_of(over["marked"], DAY.on_mark) == {24, 25} and not rows_of(before["marked"], DAY.on_mark)
    assert len(rows_of(over["stop"], DAY.stop)) == 1 and not rows_of(before["stop"], DAY.stop)
    assert_readable(window)


def test_a_button_answers_when_the_pointer_comes_and_goes() -> None:
    button = Button("Undo both", "main")
    window = shown(bar(button))
    over, beside = button.mapTo(window, button.rect().center()), QPoint(5, 5)
    QTest.mouseMove(window.windowHandle(), beside)
    pump()
    painted = Painted(button)
    for where in (over, beside, over):
        painted.boxes.clear()
        QTest.mouseMove(window.windowHandle(), where)
        pump()
        assert painted.boxes and (picture(button).pixelColor(6, 15) == DAY.ink) == (where == beside)


def test_pressed_a_filled_button_is_lighter_still() -> None:
    button = Button("Pause", "main")
    shown(bar(button))
    button.setAttribute(Qt.WidgetAttribute.WA_UnderMouse)
    seen = []
    for down in (False, True):
        button.setDown(down)
        seen.append(picture(button).pixelColor(6, 15).lightness())
    assert DAY.ink.lightness() < seen[0] < seen[1]


def test_what_cannot_be_pressed_does_not_answer_the_pointer() -> None:
    button = Button("Undo both", "stop")
    button.setEnabled(False)
    shown(bar(button))
    before = picture(button)
    button.setAttribute(Qt.WidgetAttribute.WA_UnderMouse)
    button.update()
    assert picture(button) == before


def test_an_ampersand_is_a_letter() -> None:
    button = Button("Q&A")
    shown(bar(button))
    assert button.words == "Q&A" and spoken(button) == "Q&A"


def test_the_corners_of_a_filled_button_are_round() -> None:
    button = Button("Pause", "main")
    shown(bar(button))
    image = picture(button)
    assert image.pixelColor(button.width() // 2, 1) == DAY.ink
    assert image.pixelColor(0, 0) != DAY.ink, "Qt fell back to a square"


@pytest.mark.parametrize("words", [
    "Save all three and open the documentation beside them", "保存这三个文件，然后在旁边打开它们的说明文档和测试",
    "Donaudampfschifffahrtsgesellschaftskapitänsmützenabzeichen",
], ids=["long", "Chinese", "one word"])
@pytest.mark.parametrize("kind", ["main", "plain", "marked", "stop"])
def test_a_long_label_breaks_into_lines_and_nothing_is_missing(kind: ButtonKind, words: str) -> None:
    button, after = Button(words, kind), Button("Not now")
    window = shown(bar(button, after), width=260)
    assert button.width() <= 260 - 48 and button.height() >= 42
    assert not button.toolTip() and [one.words for one in read(window)][1] == "Not now"
    said = "".join(read(window)[0].words.split())
    assert said == "".join(words.split()), "what it does has to be read in full"
    assert_nothing_clipped(window)
    assert_readable(window)


# -- a question -------------------------------------------------------------

ANSWERS = [("15 min", 15), ("1 hour", 60), ("Until I say", None)]


def ask() -> Ask:
    return Ask("Pause", "Pause for how long", ANSWERS, "Keep going", kind="main")


def test_choosing_an_answer_is_doing() -> None:
    question = ask()
    heard: list[object] = []
    question.answered.connect(lambda answer: heard.append(answer))
    shown(bar(question))
    QTest.mouseClick(question.button, Qt.MouseButton.LeftButton)
    assert [button.words for button in question.choices] == ["15 min", "1 hour", "Until I say", "Keep going"]
    assert not question.button.isVisible()
    QTest.mouseClick(question.choices[2], Qt.MouseButton.LeftButton)
    assert heard == [None] and not question.is_open and question.button.isVisible()


def test_the_way_out_answers_nothing() -> None:
    question = ask()
    heard: list[object] = []
    question.answered.connect(lambda answer: heard.append(answer))
    window = shown(bar(question))
    for leave in ("press", "escape"):
        question.open()
        if leave == "press":
            QTest.mouseClick(question.choices[-1], Qt.MouseButton.LeftButton)
        else:
            QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
        assert not question.is_open and heard == []
    assert window.isVisible(), "Escape left the question, not the window"


def test_escape_closes_the_question_and_nothing_else() -> None:
    question = ask()
    window = shown(bar(question))
    question.setFocus()
    question.open()
    for _ in range(2):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
        assert not question.is_open and window.isVisible()


def test_a_question_that_is_taken_back_leaves_the_keyboard_where_it_is() -> None:
    """Somebody has answered it on another Mac, and the person is elsewhere on the page."""

    question, elsewhere = ask(), Button("Stay on this")
    shown(bar(question), bar(elsewhere))
    question.open()
    elsewhere.setFocus()
    question.close_question()
    pump()
    assert elsewhere.hasFocus() and question.button.isVisible()


@pytest.mark.parametrize("by_key", [True, False])
def test_the_keyboard_goes_to_the_first_answer_and_back(by_key: bool) -> None:
    question = ask()
    shown(bar(Button("Before")), bar(question), bar(Button("After")))
    if by_key:
        question.button.setFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(question.button, Qt.Key.Key_Space)
    else:
        QTest.mouseClick(question.button, Qt.MouseButton.LeftButton)
    first = question.choices[0]
    assert first.hasFocus() and ring_of(first).isVisible() is by_key
    QTest.keyClick(first, Qt.Key.Key_Escape)
    assert question.button.hasFocus() and ring_of(question.button).isVisible() is by_key


def test_the_second_half_of_a_double_click_presses_nothing() -> None:
    """By then the first answer stands where the button stood."""

    question = Ask("Pause", "Pause for how long", ANSWERS, "Keep going")
    answered: list[object] = []
    question.answered.connect(answered.append)
    question.opened.connect(lambda _: pump())
    window = shown(bar(question))
    place = question.button.mapTo(window, question.button.rect().center())
    here = (window.windowHandle(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, place)
    QTest.mouseDClick(*here)
    assert window.childAt(place) is question.choices[0], "it does stand there"
    assert question.is_open and answered == [], "nobody has read it yet"
    QTest.mouseClick(*here)
    assert answered == [15]


def test_return_pressed_twice_answers_no_question(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    moments = iter([100.0, 100.3, 100.5])
    monkeypatch.setattr("cortex.apps.desktop_shell.ui.ask.time.monotonic", lambda: next(moments))
    question = ask()
    answered: list[object] = []
    question.answered.connect(answered.append)
    shown(bar(question))
    question.button.setFocus(Qt.FocusReason.TabFocusReason)
    for _ in range(2):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Return)
    assert question.is_open and answered == []
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Return)
    assert answered == [15]


def test_a_question_about_the_end_of_something_waits_at_the_way_out() -> None:
    """However often somebody presses Return, nothing is gone that they have not chosen."""

    answers = [("Erase it on this Mac", False), ("Erase it on all my Macs", True)]
    question = Ask("Erase everything", "Where to erase it", answers, "Keep it", kind="stop")
    answered: list[object] = []
    question.answered.connect(answered.append)
    window = shown(bar(question))
    question.button.setFocus(Qt.FocusReason.TabFocusReason)
    for still_open in (True, False, True, False):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Return)
        assert question.is_open is still_open and answered == []
    question.open()
    assert [choice.kind for choice in question.choices] == ["stop", "stop", "plain"]
    assert_order_follows_the_page(window)
    question.choices[1].click()
    assert answered == [True]


def test_the_way_out_of_a_question_is_there_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Ask, "JUST_NOW", 60.0)
    question = ask()
    shown(bar(question))
    question.open()
    question.choices[-1].click()
    assert not question.is_open
    question.open()
    QTest.keyClick(question.choices[0], Qt.Key.Key_Escape)
    assert not question.is_open


def test_the_view_hears_when_a_question_opens_and_closes() -> None:
    question = ask()
    heard: list[bool] = []
    question.opened.connect(lambda is_open: heard.append(is_open))
    shown(bar(question))
    question.open()
    question.open()
    question.close_question()
    question.close_question()
    assert heard == [True, False]


def test_the_keyboard_comes_to_the_question_wherever_it_is_sent() -> None:
    """A view gives the keyboard to the part, not to a button in it."""

    question = ask()
    shown(bar(question))
    question.setFocus()
    assert question.button.hasFocus()
    question.open()
    question.choices[-1].setFocus()
    question.setFocus()
    assert question.choices[0].hasFocus()
    question.close_question()
    question.button.clearFocus()
    question.setFocus()
    assert question.button.hasFocus()


@pytest.mark.parametrize("width", [280, 400])
def test_as_many_answers_as_it_takes(width: int) -> None:
    """They go on in the next line, and the way out stands at the end."""

    answers = [("1 an hour", 1), ("2 an hour", 2), ("4 an hour", 4), ("As many as it takes", 0)]
    question = Ask("4 an hour", "How many in an hour", answers, "Keep it")
    window = shown(bar(question), width=width, height=300)
    question.open()
    pump()
    assert_nothing_clipped(window)
    assert_order_follows_the_page(window)
    assert question.choices[-1].geometry().right() == question.width() - 1
    assert len({choice.y() for choice in question.choices}) > 1


def test_after_a_question_everything_is_as_it_was() -> None:
    question, beside = ask(), Button("Stay on this")
    window = shown(bar(question, beside))
    beside.setFocus()
    before = [part.geometry() for part in (question, question.button, beside)]
    for _ in range(3):
        question.open()
        assert question.choices[0].hasFocus(), "whoever opens it wants to answer"
        pump()
        question.close_question()
        pump()
    assert [part.geometry() for part in (question, question.button, beside)] == before
    assert len(window.findChildren(Button)) == 2, "the answers are gone, and not only out of sight"


def test_an_open_question_has_the_whole_bar_and_a_name() -> None:
    question, beside = ask(), Button("Stay on this")
    question.opened.connect(beside.setHidden)
    window = shown(bar(question, beside))
    question.open()
    pump()
    assert question.width() == window.width() - 48
    assert question.choices[-1].geometry().right() == question.width() - 1
    group = question.choices[0].parentWidget()
    assert role(group) is QAccessible.Role.Grouping and spoken(group) == "Pause for how long"


def how_often(now: tuple[str, object] | None) -> Ask:
    """Something that is one way or another already."""

    question = Ask("2 an hour", "How often", [("1 an hour", 1), ("2 an hour", 2), ("4 an hour", 4)], "Leave it")
    question.holds = now
    return question


def test_an_open_question_shows_which_answer_holds_now() -> None:
    """By ink and weight, as the place somebody is at. Colour is never the only sign."""

    question = how_often(("2 an hour", 2))
    window = shown(bar(question))
    question.open()
    pump()
    one, two, four, leave = question.choices
    assert [button.words for button in question.choices] == ["1 an hour", "2 an hour", "4 an hour", "Leave it"]
    assert two.sizeHint().width() > natural_width("2 an hour", face("press")) + 1, "it is the heavier one"
    assert four.sizeHint().width() <= natural_width("4 an hour", face("press")) + 1
    assert pixels(picture(two), DAY.ink) and not pixels(picture(one), DAY.ink) and not pixels(picture(leave), DAY.ink)
    assert [spoken(button) for button in question.choices] == ["1 an hour", "2 an hour, chosen", "4 an hour", "Leave it"]
    assert_nothing_clipped(window)
    assert_order_follows_the_page(window)


def test_return_pressed_twice_leaves_what_holds_as_it_is() -> None:
    question = how_often(("2 an hour", 2))
    answered: list[object] = []
    question.answered.connect(answered.append)
    shown(bar(question))
    question.button.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Return)
    assert QApplication.focusWidget() is question.choices[1] and ring_of(question.choices[1]).isVisible()
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Return)
    assert answered == [2]


def test_what_holds_is_shown_also_if_it_is_no_answer_any_more() -> None:
    question = how_often(("7 an hour", 7))
    answered: list[object] = []
    question.answered.connect(answered.append)
    shown(bar(question))
    question.open()
    assert [button.words for button in question.choices][:2] == ["7 an hour", "1 an hour"]
    assert spoken(question.choices[0]) == "7 an hour, chosen"
    question.choices[1].click()
    assert answered == [1]
    question.holds = ("1 an hour", 1)
    question.open()
    assert [spoken(button) for button in question.choices][:2] == ["1 an hour, chosen", "2 an hour"]


def test_where_nothing_holds_no_answer_is_marked() -> None:
    question = how_often(None)
    shown(bar(question))
    question.open()
    assert not any("chosen" in spoken(button) for button in question.choices)
    assert question.choices[0].hasFocus()


# -- switches ---------------------------------------------------------------


def test_a_switch_is_a_check_box_to_those_who_listen() -> None:
    switch = Switch(True)
    switch.setAccessibleName("Goals")
    shown(bar(switch))
    found = QAccessible.queryAccessibleInterface(switch)
    assert role(switch) is QAccessible.Role.CheckBox and found.state().checked
    switch.setChecked(False)
    assert not found.state().checked


def test_a_switch_tells_a_person_from_a_program() -> None:
    switch = Switch(False)
    pressed: list[bool] = []
    switch.clicked.connect(lambda on: pressed.append(on))
    shown(bar(switch))
    switch.setChecked(True)
    assert pressed == []
    QTest.keyClick(switch, Qt.Key.Key_Space)
    assert pressed == [False] and not switch.isChecked()


def test_on_and_off_differ_without_colour() -> None:
    switch = Switch(True)
    shown(bar(switch))
    on = picture(switch)
    switch.setChecked(False)
    until(lambda: not switch._knob.moving)
    off = picture(switch)
    middle = switch.height() // 2
    assert on.pixelColor(24, middle) == DAY.ink, "a full knob at the right"
    assert off.pixelColor(24, middle) == DAY.paper and off.pixelColor(10, middle) == DAY.paper
    assert pixels(off, DAY.ink_3) or off.pixelColor(5, middle) != DAY.paper, "an empty one at the left"


def test_a_switch_has_an_edge_whichever_way_it_stands() -> None:
    switch = Switch(True)
    shown(bar(switch))
    for on in (True, False):
        switch.setChecked(on)
        until(lambda: not switch._knob.moving)
        image = picture(switch)
        assert contrast(image.pixelColor(17, 0), DAY.paper) > 3 and image.pixelColor(0, 0) == DAY.paper


def test_the_arrow_stays_an_arrow() -> None:
    """On a Mac a hand means a link, and there is none here."""

    for part in (Switch(True), Button("Undo"), Button("Open it", "main"), Entry(Item("a", "A row"))):
        assert part.cursor().shape() is Qt.CursorShape.ArrowCursor


def test_a_switch_that_cannot_be_moved_is_paler_than_one_that_is_off() -> None:
    off, fixed = Switch(False), Switch(False)
    fixed.setEnabled(False)
    shown(bar(off, fixed))
    assert pixels(picture(off), DAY.ink_3) and not pixels(picture(off), DAY.lane)
    assert pixels(picture(fixed), DAY.lane) and not pixels(picture(fixed), DAY.ink_3)


def test_what_nobody_sees_does_not_move() -> None:
    switch = Switch()
    switch.setChecked(True)
    assert switch._knob.at == 1 and not switch._knob.moving


def test_with_less_motion_a_switch_is_simply_there(stillness: None) -> None:
    switch = Switch(False)
    shown(bar(switch))
    switch.setChecked(True)
    assert switch._knob.at == 1.0 and not switch._knob.moving


# -- places -----------------------------------------------------------------


def places(make: str) -> Places | Route:
    names = ["General", "Your Macs", "Privacy"]
    return Route(names, "First steps") if make == "route" else Places(names, "Settings", across=make == "across")


@pytest.mark.parametrize("make", ["down", "across", "route"])
def test_a_list_of_places_is_one_stop_and_the_arrows_choose(make: str) -> None:
    listed = places(make)
    after = Button("After")
    heard: list[int] = []
    listed.chosen.connect(lambda index: heard.append(index))
    window = shown(listed, bar(after))
    items = listed.stops if isinstance(listed, Route) else listed.places
    items[0].setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(items[0], Qt.Key.Key_Right if make == "across" else Qt.Key.Key_Down)
    assert listed.here == 1 and heard == [1] and items[1].hasFocus() and ring_of(items[1]).isVisible()
    assert [part for part in chain(window) if part in items] == [items[1]], "Tab passes the others"
    QTest.keyClick(items[1], Qt.Key.Key_Tab)
    assert after.hasFocus()
    for _ in range(2):
        QTest.mouseClick(items[2], Qt.MouseButton.LeftButton)
        assert heard == [1, 2], "the second time one is there already"
    assert role(items[2]) is QAccessible.Role.RadioButton
    assert QAccessible.queryAccessibleInterface(items[2]).state().checked


@pytest.mark.parametrize("by_key", [True, False])
@pytest.mark.parametrize("make", ["down", "across", "route"])
def test_the_keyboard_goes_along_when_a_shortcut_changes_the_place(make: str, by_key: bool) -> None:
    """Left behind, it would stand where nobody is, and the arrows would choose nothing."""

    listed, elsewhere = places(make), Button("After")
    shown(listed, bar(elsewhere))
    items = listed.stops if isinstance(listed, Route) else listed.places

    def go(index: int) -> None:
        listed.show_at(index, done=()) if isinstance(listed, Route) else listed.go(index)

    items[0].setFocus(Qt.FocusReason.TabFocusReason if by_key else Qt.FocusReason.MouseFocusReason)
    go(2)
    assert items[2].hasFocus() and ring_of(items[2]).isVisible() is by_key
    QTest.keyClick(items[2], Qt.Key.Key_Left if make == "across" else Qt.Key.Key_Up)
    assert listed.here == 1 and items[1].hasFocus()
    assert ring_of(items[1]).isVisible(), "whoever presses an arrow uses the keyboard"
    elsewhere.setFocus()
    go(0)
    assert elsewhere.hasFocus()


def test_going_somewhere_by_program_tells_nobody_and_moves_nothing() -> None:
    listed = Places(["Today", "Days", "Settings"], "Places", across=True)
    heard: list[int] = []
    listed.chosen.connect(lambda index: heard.append(index))
    shown(bar(listed))
    before = [place.geometry() for place in listed.places]
    listed.go(2)
    pump()
    assert heard == [] and listed.here == 2
    assert [place.geometry() for place in listed.places] == before
    QTest.mouseClick(listed.places[2], Qt.MouseButton.LeftButton)
    assert heard == [], "one is there already"
    assert all(natural_width(place.words, HERE) <= place.width() for place in listed.places)


@pytest.mark.parametrize("across", [False, True], ids=["down", "across"])
def test_every_name_finds_room_when_it_is_the_present_one(across: bool) -> None:
    """Heavier letters are wider, and nothing may move or be cut because of that."""

    names = ["Browser and editor", "Interruptions", "Diagnostics", "浏览器和编辑器", "Mitteilungen und Mikrofone"]
    listed = Places(names, "Settings", across=across)
    window = shown(bar(listed), width=900)
    before = [place.geometry() for place in listed.places]
    assert {box.height() for box in before} == {30 if across else 33}
    for here in range(len(names)):
        listed.go(here)
        assert_nothing_clipped(window)
        assert [one.words for one in read(window)] == names
        assert [place.geometry() for place in listed.places] == before


@pytest.mark.parametrize("across", [False, True], ids=["down", "across"])
def test_a_name_longer_than_its_place_is_cut_and_told_in_full(across: bool) -> None:
    long = "Everything that has to do with the browser and the editor on this Mac"
    listed = Places(["General", long], "Settings", across=across)
    window = shown(bar(listed), width=300)
    assert_nothing_clipped(window)
    assert plain(listed.places[1].toolTip()) == long and not listed.places[0].toolTip()
    assert spoken(listed.places[1]) == long


def test_the_present_place_is_shown_by_ink_and_weight() -> None:
    listed = Places(["Today", "Days"], "Places")
    window = shown(listed)
    assert not pixels(picture(window), DAY.mark), "the highlighter is for something else"
    assert pixels(picture(listed.places[0]), DAY.ink) and not pixels(picture(listed.places[1]), DAY.ink)
    before = darkness(picture(listed.places[0]))
    listed.go(1)
    listed.places[0].setAttribute(Qt.WidgetAttribute.WA_UnderMouse)
    listed.places[0].update()
    under_the_pointer = picture(listed.places[0])
    assert pixels(under_the_pointer, DAY.ink) and before > 1.08 * darkness(under_the_pointer), "the weight"


def darkness(image: QImage) -> float:
    """How much ink there is, in pixels."""

    return sum(
        1 - image.pixelColor(x, y).lightnessF() / DAY.paper.lightnessF()
        for x in range(image.width()) for y in range(image.height())
    )


def test_a_route_says_what_is_done() -> None:
    route = Route(["What it does", "Camera", "Claude"], "First steps")
    route.show_at(1, done=(0,))
    shown(route)
    assert [spoken(stop) for stop in route.stops] == ["What it does, done", "Camera", "Claude"]
    assert pixels(picture(route.stops[1]), DAY.mark) and not pixels(picture(route.stops[0]), DAY.mark)


def test_the_way_behind_is_heavier_than_the_way_ahead() -> None:
    route = Route(["What it does", "Keyboard and mouse", "Claude", "Another Mac"], "First steps")
    route.show_at(2, done=(0, 1))
    shown(route)
    image, pitch = picture(route), route.stops[0].height()

    def thread(below: int) -> dict[int, int]:
        """The colours half way between two stops, and how wide each of them is."""

        y = pitch * (below + 1)
        above, under = (Counter(image.pixelColor(x, row).rgb() for x in range(24)) for row in (y - 4, y + 4))
        assert above == under, "one line, though each of the two draws half of it"
        return under

    behind, ahead = thread(0), thread(2)
    assert behind[DAY.ink.rgb()] == 4 and not ahead[DAY.ink.rgb()]
    assert ahead[DAY.rule.rgb()] == 2 and thread(1) == behind
    centre = [image.pixelColor(12, pitch * at + pitch // 2) for at in range(4)]
    assert centre == [DAY.ink, DAY.ink, DAY.paper, DAY.paper], "full where something was answered"
    assert image.pixelColor(12, 1) == image.pixelColor(12, 4 * pitch - 2) == DAY.paper, "it begins and ends"
    route.show_at(2, done=(0, 3))
    image = picture(route)
    assert thread(0) == behind and thread(1) == thread(2) == ahead, "a question that was passed is not done"


def test_the_names_on_the_way_show_where_one_is_and_was() -> None:
    route = Route(["What it does", "Claude", "Another Mac", "One more"], "First steps")
    route.show_at(1, done=(0,))
    window = shown(route)
    route.stops[3].setAttribute(Qt.WidgetAttribute.WA_UnderMouse)
    was, here, ahead, pointed = [one.contrast for one in read(window)]
    assert here > was + 3 and was > ahead + 1 and pointed == pytest.approx(here, rel=0.02)
