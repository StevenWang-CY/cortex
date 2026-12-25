"""What had to be cut: under the pointer, and for those who listen."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtGui import QAccessible, QHelpEvent, QTextDocument
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.rows import Entry, Item
from cortex.apps.desktop_shell.ui.text import Text
from cortex.tests.support.desktop import shown

LONG = "Tom & Ann's <b>notes</b> on time, clocks, and the ordering of events in a distributed system"


@pytest.fixture(params=["words", "a row", "a line to type in"])
def part(request: pytest.FixtureRequest) -> QWidget:
    made: dict[str, QWidget] = {
        "words": Text(LONG, "row", most=1), "a row": Entry(Item("notes", LONG)),
        "a line to type in": (field := Field("Notes", LONG)).line,
    }
    shown(field if request.param == "a line to type in" else made[request.param])
    return made[request.param]


def rest_on(part: QWidget) -> None:
    """The pointer stands still there for a moment."""

    at = part.rect().center()
    QApplication.sendEvent(part, QHelpEvent(QEvent.Type.ToolTip, at, part.mapToGlobal(at)))


def test_those_who_listen_hear_words_and_no_markup(part: QWidget) -> None:
    """What a part has for a tip is read out as what it is about."""

    said = QAccessible.queryAccessibleInterface(part).text(QAccessible.Text.Description)
    assert said == part.toolTip() == LONG


def test_the_pointer_shows_all_of_it_as_it_was_written(part: QWidget) -> None:
    """The title of a web page is not obeyed, and it is broken into lines."""

    rest_on(part)
    [tip] = [one for one in QApplication.topLevelWidgets() if one.inherits("QTipLabel") and one.isVisible()]
    page = QTextDocument()
    page.setHtml(QToolTip.text())
    assert page.toPlainText() == LONG
    assert tip.height() > 2 * tip.fontMetrics().height() and tip.width() < 500
    QToolTip.hideText()


def test_what_is_there_in_full_is_not_said_twice() -> None:
    words = Text(LONG, "row", most=1)
    window = shown(words)
    window.resize(1200, 100)
    rest_on(words)
    assert words.toolTip() == "" and not QToolTip.isVisible()
