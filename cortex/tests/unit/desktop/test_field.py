"""A line to type in: what counts, what is in force, and that its words look like all others."""

from __future__ import annotations

import random
import sys
from collections.abc import Callable

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QAccessible, QColor, QImage, QInputMethodEvent, QTextCharFormat
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget

from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.theme.typeface import Role, face
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.ui.typeset import natural_width
from cortex.tests.support.desktop import (
    assert_nothing_clipped,
    assert_readable,
    inked,
    picture,
    pixels,
    plain,
    pump,
    shown,
    until,
)
from cortex.tests.support.reading import read

LONG = "Rewrite the section on failure models so that a reader who has never seen a fencing token understands"
CHINESE = "把分布式系统那一章写完"
MIXED = "写完 chapter two 的初稿"


def field(text: str = "write chapter two", **more: object) -> tuple[Field, list[str]]:
    """One that has the keyboard, and what it tells the view."""

    made = Field("Goal", text, **more)  # type: ignore[arg-type]
    heard: list[str] = []
    made.committed.connect(lambda said: heard.append(said))
    shown(made)
    made.line.setFocus()
    made.line.selectAll()
    return made, heard


def press(made: Field, key: Qt.Key) -> None:
    QTest.keyClick(made.line, key)


# -- what counts ------------------------------------------------------------


def test_what_was_typed_counts_on_return_and_when_going_elsewhere() -> None:
    goal, heard = field()
    QTest.keyClicks(goal.line, "answer the reviewers")
    assert heard == []
    press(goal, Qt.Key.Key_Return)
    assert heard == ["answer the reviewers"]
    goal.line.clearFocus()
    assert heard == ["answer the reviewers"], "once"
    goal.line.setFocus()
    goal.line.selectAll()
    QTest.keyClicks(goal.line, "rest")
    goal.line.clearFocus()
    assert heard == ["answer the reviewers", "rest"]


@pytest.mark.parametrize("way", ["another window", "put away"])
def test_what_was_typed_counts_for_those_who_leave_the_window(way: str) -> None:
    """Somebody writes down a goal and clicks into the editor. That is to work."""

    goal, heard = field()
    QTest.keyClicks(goal.line, "answer the reviewers")
    if way == "another window":
        other = shown(Text("the editor"))
        other.activateWindow()
        until(other.isActiveWindow)
    else:
        goal.window().hide()
    pump()
    assert heard == ["answer the reviewers"] and goal.text == "answer the reviewers"


def test_escape_brings_back_what_was_there_and_the_next_one_leaves() -> None:
    goal, heard = field()
    QTest.keyClicks(goal.line, "something else")
    press(goal, Qt.Key.Key_Escape)
    assert goal.text == "write chapter two" and goal.window().isVisible()
    goal.line.clearFocus()
    assert heard == []
    goal.line.setFocus()
    press(goal, Qt.Key.Key_Escape)
    assert not goal.window().isVisible()


def test_after_return_there_is_nothing_to_take_back() -> None:
    goal, _ = field()
    QTest.keyClicks(goal.line, "answer the reviewers")
    press(goal, Qt.Key.Key_Return)
    press(goal, Qt.Key.Key_Escape)
    assert not goal.window().isVisible() and goal.text == "answer the reviewers"


def test_nobody_takes_the_words_from_whoever_is_typing() -> None:
    goal, heard = field()
    QTest.keyClicks(goal.line, "something el")
    goal.show_text("from the other Mac")
    assert goal.text == "something el"
    press(goal, Qt.Key.Key_Escape)
    assert goal.text == "from the other Mac" and heard == []
    goal.show_text("once more")
    assert goal.text == "once more", "looking at it is not typing"


# -- what is in force -------------------------------------------------------


def test_what_was_refused_is_not_in_force() -> None:
    relay, heard = field("relay.example.org")
    QTest.keyClicks(relay.line, "nonsense")
    press(relay, Qt.Key.Key_Return)
    relay.refuse("That is not an address.")
    assert relay.text == "nonsense" and relay.trouble.isVisible(), "it stays, to be corrected"
    press(relay, Qt.Key.Key_Return)
    assert heard == ["nonsense", "nonsense"], "the same may be tried again"
    assert not relay.trouble.isVisible(), "nobody has refused it this time"
    relay.refuse("That is not an address.")
    press(relay, Qt.Key.Key_Escape)
    assert relay.text == "relay.example.org" and not relay.trouble.isVisible()
    assert relay.window().isVisible(), "this Escape had something to take back"
    press(relay, Qt.Key.Key_Escape)
    assert not relay.window().isVisible()


def test_what_was_refused_is_sent_again_only_by_the_person() -> None:
    relay, heard = field("relay.example.org")
    QTest.keyClicks(relay.line, "nonsense")
    relay.line.clearFocus()
    relay.refuse("That is not an address.")
    for _ in range(2):
        relay.line.setFocus()
        relay.line.clearFocus()
    assert heard == ["nonsense"] and relay.text == "nonsense" and relay.trouble.isVisible()


def test_after_a_refusal_escape_goes_back_to_the_last_one_that_was_taken() -> None:
    relay, heard = field("one")
    for text in ("two", "three"):
        relay.line.selectAll()
        QTest.keyClicks(relay.line, text)
        press(relay, Qt.Key.Key_Return)
    relay.refuse("No.")
    press(relay, Qt.Key.Key_Escape)
    assert heard == ["two", "three"] and relay.text == "two"


def test_what_was_refused_waits_for_the_person_and_not_for_the_next_document() -> None:
    relay, _ = field("relay.example.org")
    QTest.keyClicks(relay.line, "nonsense")
    relay.line.clearFocus()
    relay.refuse("That is not an address.")
    relay.show_text("relay.example.org")
    assert relay.text == "nonsense" and relay.trouble.isVisible(), "nothing has changed since"
    relay.show_text("relay.example.com")
    assert relay.text == "relay.example.com" and not relay.trouble.isVisible()


def test_trouble_is_said_under_the_line_until_somebody_types() -> None:
    goal, _ = field()
    goal.refuse("That is not an address.")
    pump()
    assert goal.trouble.isVisible()
    found = QAccessible.queryAccessibleInterface(goal.line)
    assert found.text(QAccessible.Text.Description) == "That is not an address."
    QTest.keyClicks(goal.line, "x")
    assert not goal.trouble.isVisible()
    assert found.text(QAccessible.Text.Description) == ""


# -- how it looks -----------------------------------------------------------


def test_the_line_under_the_text_shows_where_the_keyboard_is() -> None:
    goal, _ = field(label="On now")

    def line() -> list[QColor]:
        image = picture(goal._rule)
        return [image.pixelColor(100, y) for y in range(image.height())]

    assert line() == [DAY.ink, DAY.ink]
    goal.line.clearFocus()
    assert line() == [DAY.lane, DAY.paper], "thinner, and paler"


def use(line: QLineEdit) -> None:
    """Somebody types, with the cursor behind the last letter."""

    line.setFocus()
    QTest.keyClick(line, Qt.Key.Key_End)
    assert line.hasFocus() and not line.hasSelectedText()


@pytest.mark.parametrize("typing", [False, True], ids=["at rest", "typing"])
def test_letters_stand_on_the_edge_and_on_the_line_of_the_label(typing: bool) -> None:
    plain_one, beside = Field("Plain", "HHH"), Text("HHH")
    goal = Field("Goal", "HHH", label="HHH", role="head")
    shown(plain_one, beside, goal)

    def first_letter(part: QWidget) -> QRect:
        image = picture(part)
        return inked(image.copy(0, 0, 9, image.height()))

    def foot(part: QWidget) -> int:
        return part.mapTo(goal, QPoint(0, 0)).y() + first_letter(part).bottom()

    if typing:
        use(plain_one.line)
    assert abs(first_letter(plain_one.line).left() - first_letter(beside).left()) <= 1
    if typing:
        use(goal.line)
    assert abs(foot(goal.findChildren(Text)[0]) - foot(goal.line)) <= 1


def ink(part: QWidget, width: int) -> tuple[float, int]:
    """How much of so many pixels is ink, and where it ends."""

    image = picture(part).convertToFormat(QImage.Format.Format_RGB32)
    green = np.frombuffer(image.constBits(), np.uint32).reshape(image.height(), image.width()) >> 8 & 0xFF
    dark = (DAY.paper.green() - green.astype(float)).clip(0) / (DAY.paper.green() - DAY.ink.green())
    return float(dark[:, :width].sum()), int(np.nonzero(dark.sum(axis=0) > 0.3)[0].max())


@pytest.mark.skipif(sys.platform != "darwin", reason="the Chinese face is the Mac's")
@pytest.mark.parametrize("typing", [False, True], ids=["at rest", "typing"])
@pytest.mark.parametrize("role", ["title", "head", "body"])
@pytest.mark.parametrize("words", [CHINESE, MIXED, "finish the parser test"], ids=["Chinese", "mixed", "Latin"])
def test_words_in_a_field_look_like_all_others(words: str, role: Role, typing: bool) -> None:
    """Qt takes Chinese letters from another font, larger and half as bold again."""

    text, made = Text(words, role), Field("Goal", words, role=role)
    shown(text, made)
    if typing:
        use(made.line)
    width = int(natural_width(words, face(role))) - 1
    (much, reaches), (other, also) = ink(text, width), ink(made.line, width)
    assert abs(also - reaches) <= 4, f"it ends at {also} px instead of {reaches}"
    # The system chooses the letters for its own face, and thickens them like all others.
    assert other == pytest.approx(much, rel=0.02 if not typing else 0.25 if role == "body" else 0.12)


def test_a_long_text_shows_its_beginning_and_the_whole_under_the_pointer() -> None:
    goal = Field("Goal", LONG, role="head")
    window = shown(goal)

    def seen() -> str:
        [words] = [one.words for one in read(window) if one.part is goal.line]
        return words

    assert seen().endswith("…") and LONG.startswith(seen()[:-1]) and plain(goal.line.toolTip()) == LONG
    assert_nothing_clipped(window)
    assert_readable(window)
    goal.line.setFocus()
    QTest.keyClick(goal.line, Qt.Key.Key_End)
    goal.line.clearFocus()
    assert seen().startswith("Rewrite"), "also after somebody was at the end of it"
    goal.show_text("Rest")
    assert seen() == "Rest" and not goal.line.toolTip()


def test_a_click_goes_to_the_letter_that_was_clicked() -> None:
    """What is seen and what Qt thinks is there must be the same, whatever was typed before."""

    goal = Field("Goal", LONG, role="head")
    shown(goal)
    goal.line.setFocus()
    QTest.keyClick(goal.line, Qt.Key.Key_End)
    picture(goal.line)
    goal.line.clearFocus()
    picture(goal.line)
    wanted = LONG.index("section") + 3
    across = round(natural_width(LONG[:wanted], face("head")))
    QTest.mouseClick(goal.line, Qt.MouseButton.LeftButton, pos=QPoint(across, goal.line.height() // 2))
    assert abs(goal.line.cursorPosition() - wanted) <= 1


def test_a_click_finds_its_letter_after_a_document_too() -> None:
    goal = Field("Goal", "write", role="head")
    shown(goal)
    goal.show_text(LONG)
    picture(goal.line)
    wanted = LONG.index("section") + 3
    across = round(natural_width(LONG[:wanted], face("head")))
    QTest.mouseClick(goal.line, Qt.MouseButton.LeftButton, pos=QPoint(across, goal.line.height() // 2))
    assert abs(goal.line.cursorPosition() - wanted) <= 1


def test_the_words_stay_where_they_are_while_another_window_is_in_front() -> None:
    goal, _ = field(LONG, role="head")
    QTest.keyClick(goal.line, Qt.Key.Key_End)
    before, at = picture(goal.line), goal.line.cursorPosition()
    other = shown(Text("Elsewhere"))
    until(other.isActiveWindow)
    assert goal.line.cursorPosition() == at
    left = inked(before.copy(0, 0, 200, before.height()))
    assert inked(picture(goal.line).copy(0, 0, 200, before.height())) == left


def test_what_is_selected_stands_under_the_highlighter() -> None:
    goal, _ = field("HHHH", role="head")
    image = picture(goal.line)
    assert goal.line.selectedText() == "HHHH"
    behind = image.copy(0, 6, 40, 16)
    assert pixels(behind, DAY.mark) and pixels(behind, DAY.on_mark) and not pixels(behind, DAY.paper)
    goal.line.deselect()
    assert not pixels(picture(goal.line), DAY.mark)


@pytest.mark.parametrize("typing", [False, True], ids=["at rest", "typing"])
def test_a_hint_is_paler_than_words(typing: bool) -> None:
    code, other = Field("Code", hint="HHHH"), Field("Code", "HHHH")
    window = shown(code, other)
    if typing:
        use(code.line)
    # The cursor stands at the very beginning.
    pale, dark = (picture(one.line).copy(3, 0, 60, one.line.height()) for one in (code, other))
    darkest = [min(image.pixelColor(x, y).lightness() for x in range(60) for y in range(image.height())) for image in (pale, dark)]
    assert darkest[0] >= DAY.ink_3.lightness() - 3 and darkest[1] < DAY.ink_2.lightness()
    assert_readable(window)


def test_a_secret_is_never_shown() -> None:
    token = Field("Token", "sk-very-secret-" * 12, secret=True)
    window = shown(token)
    assert not [one for one in read(window) if "secret" in one.words]
    assert "secret" not in token.line.toolTip()
    pictures = []
    for text in ("iiiiiiii", "WWWWWWWW"):
        token.show_text(text)
        pictures.append(picture(token.line))
    assert pictures[0] == pictures[1] and inked(pictures[0]).width() > 20, "one secret looks like another"


def test_a_field_can_be_given_the_keyboard_and_belongs_to_its_label() -> None:
    goal = Field("Goal", label="On now")
    shown(goal)
    goal.setFocus()
    assert goal.line.hasFocus()
    [label] = goal.findChildren(Text)[:1]
    found = QAccessible.queryAccessibleInterface(goal.line).relations(QAccessible.RelationFlag.Label)
    assert [one[0].object() for one in found] == [label]


def test_tab_selects_what_is_there_as_in_any_field() -> None:
    before, goal = Button("One"), Field("Goal", "write chapter two")
    shown(before, goal)
    before.setFocus()
    QTest.keyClick(before, Qt.Key.Key_Tab)
    assert goal.line.hasFocus() and goal.line.selectedText() == "write chapter two"


def test_a_view_can_listen_while_somebody_types() -> None:
    """A button for sixteen letters waits for the sixteenth."""

    made, _ = field("")
    heard: list[str] = []
    made.typed.connect(lambda text: heard.append(text))
    QTest.keyClicks(made.line, "ab")
    made.show_text("told by a document")
    assert heard == ["a", "ab"]


# -- composing --------------------------------------------------------------

Composing = QInputMethodEvent.AttributeType


def composed(preedit: str, commit: str = "") -> Callable[[QLineEdit], None]:
    """What macOS sends while somebody writes "xie" and chooses a letter for it."""

    def send(line: QLineEdit) -> None:
        under = QTextCharFormat()
        under.setFontUnderline(True)
        event = QInputMethodEvent(preedit, [
            QInputMethodEvent.Attribute(Composing.TextFormat, 0, len(preedit), under),
            QInputMethodEvent.Attribute(Composing.Cursor, len(preedit), 1),
        ])
        event.setCommitString(commit)
        QApplication.sendEvent(line, event)

    return send


def test_what_is_being_composed_is_underlined() -> None:
    goal, _ = field("", role="head")
    seen = []
    for step in (composed("xie"), composed("", "xie")):
        step(goal.line)
        image = picture(goal.line)
        rows = ([image.pixelColor(x, y).green() < 150 for x in range(40)] for y in range(image.height()))
        seen.append(max(map(sum, rows)))
    assert seen[0] > 20 > seen[1], "a line as long as the word, until it is one"


def key(which: Qt.Key, more: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> Callable[[QLineEdit], None]:
    return lambda line: QTest.keyClick(line, which, more)


STEPS: list[Callable[[QLineEdit], None]] = [
    composed("x"), composed("xie"), composed("", "写"), composed("wan"), composed("", "完"), composed(""),
    composed("ㅎ"), composed("ㄱ", "한"), composed("", "글"),
    lambda line: QTest.keyClicks(line, "ab "), key(Qt.Key.Key_Backspace), key(Qt.Key.Key_Left),
    key(Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier), key(Qt.Key.Key_Home), key(Qt.Key.Key_End),
    lambda line: line.selectAll(), lambda line: line.undo(), lambda line: line.redo(),
    lambda line: line.insert("第二章 of 2"), lambda line: line.setText("写完 it"),
]


def told_by(line: QLineEdit, steps: list[Callable[[QLineEdit], None]]) -> list[tuple[object, ...]]:
    """What it says and how it stands after each step."""

    line.setFocus()
    line.setText("begin")
    heard: list[object] = []
    line.textChanged.connect(lambda text: heard.append(("changed", text)))
    line.textEdited.connect(lambda text: heard.append(("edited", text)))
    line.selectionChanged.connect(lambda: heard.append("selection"))
    line.cursorPositionChanged.connect(lambda old, new: heard.append((old, new)))
    found = []
    for step in steps:
        heard.clear()
        step(line)
        found.append((
            tuple(heard), line.text(), line.cursorPosition(), line.selectedText(),
            line.isUndoAvailable(), line.isRedoAvailable(), line.isModified(),
            line.inputMethodQuery(Qt.InputMethodQuery.ImCursorPosition),
        ))
    return found


@pytest.mark.parametrize("seed", range(12))
def test_chinese_is_composed_as_in_any_other_field(seed: int) -> None:
    """Our letters come in by the door of the input method. Nobody else may notice."""

    made, theirs = Field("Goal", role="head"), QLineEdit()
    shown(made, theirs, height=200)
    steps = random.Random(seed).choices(STEPS, k=60)
    assert told_by(made.line, steps) == told_by(theirs, steps)


@pytest.mark.skipif(sys.platform != "darwin", reason="the Chinese face is the Mac's")
def test_what_stands_there_keeps_its_size_while_more_is_composed() -> None:
    goal = Field("Goal", CHINESE, role="head")
    shown(goal)
    goal.line.setFocus()
    QTest.keyClick(goal.line, Qt.Key.Key_End)

    def reach() -> float:
        return goal.line.cursorRect().center().x()

    alone = reach()
    composed("x")(goal.line)
    assert 5 < reach() - alone < 16, "only the new letter was added"
    composed("", "写")(goal.line)
    assert reach() - alone == pytest.approx(17, abs=2), "one more letter of the same size"
