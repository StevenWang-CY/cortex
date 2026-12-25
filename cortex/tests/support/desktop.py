"""Real Qt without a screen, and what every window is asked.

``cortex/tests/conftest.py`` chooses the platform before Qt starts: offscreen,
with the Mac's 72 dots to the inch, so that a pixel in a test is a pixel in the
app. The questions below work on any window, whoever built it.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, fields
from itertools import pairwise
from typing import Final

import numpy as np
import shiboken6
from PySide6.QtCore import (
    QAbstractAnimation,
    QCoreApplication,
    QEvent,
    QObject,
    QPoint,
    QRect,
    Qt,
    QTimer,
)
from PySide6.QtGui import QAccessible, QColor, QImage, QPaintEvent, QTextDocument
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSlider,
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QComboBox,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QScrollBar,
    QStyle,
    QStyleOptionButton,
    QStyleOptionComboBox,
    QWidget,
)

from cortex.apps.desktop_shell.font_assets import install_application_fonts
from cortex.apps.desktop_shell.theme.focus import Ring
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.page import bring_into_view
from cortex.apps.desktop_shell.ui.pressable import Pressable
from cortex.apps.desktop_shell.ui.tip import formatted
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.tests.support.reading import Read, read

CONTROLS = (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit)
_QTS_OWN = (QCheckBox, QRadioButton, QPushButton, QLabel)

_kept: list[QWidget] = []
"""Windows a test opened. Python would throw away one that has no name in the test."""


def application() -> QApplication:
    """The one application of this process. It knows the font of the app."""

    found = QApplication.instance()
    running = found if isinstance(found, QApplication) else QApplication(["cortex-tests"])
    install_application_fonts()
    return running


def pump(turns: int = 4) -> None:
    """Let everything that waits for its turn happen, deletions included."""

    for _ in range(turns):
        QApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def until(condition: Callable[[], bool], seconds: float = 30) -> None:
    """Let time pass until something is so. A busy machine may take its time: only a test that
    fails waits for so long."""

    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "it never happened"
        pump(1)
        time.sleep(0.002)


def passes(seconds: float) -> None:
    """Let so much time pass, and everything that is due by then happen."""

    end = time.monotonic() + seconds
    until(lambda: time.monotonic() > end)
    pump()


def shown(*parts: QWidget | QLayout, width: int = 400, height: int | None = None) -> AppWindow:
    """Parts in a window of the app, below one another, on the screen and active."""

    window = AppWindow("Test", (width, 100), (1, 1))
    column = Column(window, side=24, top=20, bottom=20)
    for index, part in enumerate(parts):
        column.put(part, 16 if index else 0)
    window.show()
    # A test may want one that is higher than the screen.
    window.resize(width, height or column.heightForWidth(width))
    window.activateWindow()
    _kept.append(window)
    pump()
    return window


def notice_the_wait(window: QWidget) -> None:
    """Every button in it that has been pressed and not answered shows that by now."""

    for button in window.findChildren(Button):
        button.notice()
    pump()


# -- pictures ---------------------------------------------------------------


def picture(part: QWidget) -> QImage:
    """What the screen shows where this part is, ground and neighbours included."""

    pump()
    window = part.window()
    whole = window.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
    return whole if part is window else whole.copy(place(part, window))


def _values(image: QImage) -> np.ndarray:
    """One number for each pixel, as ``QColor.rgba`` has it."""

    assert image.format() is QImage.Format.Format_ARGB32
    return np.frombuffer(image.constBits(), np.uint32).reshape(image.height(), image.width())


def pixels(image: QImage, colour: QColor) -> list[QPoint]:
    """Where exactly this colour is."""

    return [QPoint(int(x), int(y)) for y, x in np.argwhere(_values(image) == colour.rgba())]


def inked(image: QImage) -> QRect:
    """The box around everything dark, edges of letters included."""

    values = _values(image)
    dark = np.argwhere(((values >> 8) & 0xFF) < 150)
    assert len(dark), "there is nothing to see"
    (top, left), (bottom, right) = dark.min(axis=0), dark.max(axis=0)
    return QRect(QPoint(int(left), int(top)), QPoint(int(right), int(bottom)))


def contrast(one: QColor, other: QColor) -> float:
    def light(colour: QColor) -> float:
        parts = [
            part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4
            for part in (colour.redF(), colour.greenF(), colour.blueF())
        ]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    low, high = sorted((light(one), light(other)))
    return (high + 0.05) / (low + 0.05)


# -- questions about a whole window -----------------------------------------


def parts(root: QWidget) -> list[QWidget]:
    """Everything in the window that can be seen. The inside of Qt's own fields belongs to them."""

    return [
        part for part in root.findChildren(QWidget)
        if part.isVisibleTo(root) and not isinstance(part.parentWidget(), QAbstractSpinBox | QComboBox)
    ]


def place(part: QWidget, root: QWidget) -> QRect:
    return QRect(part.mapTo(root, QPoint(0, 0)), part.size())


def clipped(root: QWidget) -> list[str]:
    """What cannot be seen in full, however far a person scrolls.

    Words that end in three dots are fine if the whole is there under the pointer.
    """

    found = []
    for seen in read(root):
        name = f"{type(seen.part).__name__} {seen.words[:40]!r}"
        if not seen.whole:
            found.append(f"{name} at {seen.box.getRect()} does not fit into {seen.part.size().toTuple()}")
        elif _is_cut(seen) and not _told_in_full(seen):
            found.append(f"{name} is cut and nobody can read the rest")
    for part in parts(root):
        least, above = part.minimumSizeHint(), part.parentWidget()
        if isinstance(part, CONTROLS) and not part.size().expandedTo(least) == part.size():
            found.append(f"{type(part).__name__} {_words(part)[:40]!r} needs {least.toTuple()}, has {part.size().toTuple()}")
        if above is None or above.rect().contains(part.geometry()):
            continue
        if _scrolls(part) and part.width() <= above.width():
            continue
        found.append(
            f"{type(part).__name__} {_words(part)[:40]!r} at {part.geometry().getRect()} reaches out of"
            f" {type(above).__name__} {above.size().toTuple()}"
        )
    return found


def _is_cut(seen: Read) -> bool:
    """Whether the three dots are ours. "Doing it…" has some of its own."""

    dotted = seen.words.startswith("…") or seen.words.endswith("…")
    return dotted and _close(seen.words) not in _close(f"{_words(seen.part)} {_text(seen.part)}")


def _told_in_full(seen: Read) -> bool:
    kept, tip = _close(seen.words.strip("…")), _close(plain(seen.part.toolTip()))
    return kept in tip and len(tip) > len(kept)


def plain(tip: str) -> str:
    """What a person reads under the pointer, if this is the tip of a part."""

    page = QTextDocument()
    page.setHtml(formatted(tip))
    return page.toPlainText()


def assert_nothing_clipped(root: QWidget) -> None:
    found = clipped(root)
    assert not found, "clipped:\n  " + "\n  ".join(found)


def highlights(root: QWidget) -> list[QWidget]:
    """The parts that show the highlighter, found in the picture and not by asking them."""

    found: list[QWidget] = []
    for point in pixels(picture(root), palette_of(root).mark):
        if any(place(part, root).contains(point) for part in found):
            continue
        part = root.childAt(point)
        if part is not None:
            found.append(part)
    return found


def main_buttons(root: QWidget) -> list[Button]:
    return [part for part in parts(root) if isinstance(part, Button) and part.kind == "main"]


def assert_quiet(root: QWidget) -> None:
    """One highlight at the most, and one main button at the most."""

    marked = highlights(root)
    assert len(marked) <= 1, f"{len(marked)} highlights: {[_words(part) for part in marked]}"
    filled = [button.words for button in main_buttons(root)]
    assert len(filled) <= 1, f"several main buttons: {filled}"


def assert_in_the_colours_of_the_design(root: QWidget) -> None:
    """Nothing is darker or lighter than all the colours there are, as a forgotten pen would be.

    What lies between them is a mixture: the edge of a letter, or of a corner.
    """

    image, palette = picture(root), palette_of(root)
    known = [colour for one in fields(palette) if isinstance(colour := getattr(palette, one.name), QColor)]
    values = _values(image)
    solid = values[values >> 24 == 0xFF]
    for part, shift in (("red", 16), ("green", 8), ("blue", 0)):
        there, allowed = solid >> shift & 0xFF, [getattr(colour, part)() for colour in known]
        assert min(allowed) - 1 <= there.min() and there.max() <= max(allowed) + 1, (
            f"{part} runs from {there.min()} to {there.max()}, in the design from {min(allowed)} to {max(allowed)}"
        )


def assert_readable(root: QWidget) -> None:
    """All that a part has to say stands in the picture: uncovered, and clear against its ground."""

    written: dict[QWidget, list[str]] = {}
    for seen in read(root):
        written.setdefault(seen.part, []).append(seen.words)
        assert seen.clear >= 0.97, f"something lies over {seen.words!r}, or it is not there"
        assert seen.contrast >= 4.5, f"{seen.words!r} has a contrast of {seen.contrast:.1f}"
    for part in parts(root):
        if (words := _text(part)) and part not in written:
            assert _drawn_by_qt(part), f"{type(part).__name__} does not show its words: {words!r}"
            found = _strongest(picture(part).copy(_where_the_words_are(part)))
            assert found >= 4.5, f"{words!r} has a contrast of {found:.1f}"
        elif words and isinstance(part, QLabel):
            shown = [_close(one).rstrip("…") for one in written[part]]
            assert any(_close(words).startswith(one) for one in shown), f"{words!r} is shown as {written[part]}"


def _drawn_by_qt(part: QWidget) -> bool:
    """What the system draws, and a line while somebody types in it."""

    return isinstance(part, QLineEdit | QComboBox | QAbstractSpinBox) or type(part) in _QTS_OWN


def _where_the_words_are(part: QWidget) -> QRect:
    """In a control of Qt's own: beside its box, before its arrow."""

    style = part.style()
    if isinstance(part, QCheckBox | QRadioButton):
        button = QStyleOptionButton()
        part.initStyleOption(button)
        beside = QStyle.SubElement.SE_CheckBoxContents
        if isinstance(part, QRadioButton):
            beside = QStyle.SubElement.SE_RadioButtonContents
        return style.subElementRect(beside, button, part)
    if isinstance(part, QComboBox):
        box = QStyleOptionComboBox()
        part.initStyleOption(box)
        return style.subControlRect(
            QStyle.ComplexControl.CC_ComboBox, box, QStyle.SubControl.SC_ComboBoxEditField, part
        )
    typed = part.findChild(QLineEdit)
    return typed.geometry() if typed is not None else part.rect()


def _strongest(image: QImage) -> float:
    """The contrast between the ground of a picture and what stands out most from it."""

    values, often = np.unique(_values(image), return_counts=True)
    ground = QColor.fromRgba(int(values[often.argmax()]))
    kept = [QColor.fromRgba(int(value)) for value in values[often >= max(2, often.sum() // 2000)]]
    return max(contrast(colour, ground) for colour in kept)


# -- the keyboard, and those who listen -------------------------------------


def chain(root: QWidget, key: Qt.Key = Qt.Key.Key_Tab) -> list[QWidget]:
    """Where Tab stops, in order, beginning with the first. It is really pressed.

    In a field for a time it goes from the hour to the minutes first. One that is still
    there after some more is not left at all.
    """

    before = root.focusWidget()
    root.setFocus()
    found: list[QWidget] = []
    stayed = 0
    while len(found) < 1000 and stayed < 8:
        QTest.keyClick(root.focusWidget() or root, key)
        at = root.focusWidget()
        if found and at is found[-1]:
            stayed += 1
            continue
        if at is None or at is root or at in found:
            break
        found.append(at)
        stayed = 0
    (before or root).setFocus()
    pump()
    return found


def assert_order_follows_the_page(root: QWidget) -> None:
    """Tab goes down the page and to the right, reaches everything, and comes back the same way."""

    order = chain(root)
    areas = [part for part in order if isinstance(part, QScrollArea)]
    assert not areas, "a scroll area is no place to stop"
    for one, other in pairwise(order):
        if not _is_ahead(place(one, root), place(other, root)):
            # On a page that scrolls, the end of it has gone out of sight since Tab was there.
            bring_into_view(one)
            pump()
            at, then = place(one, root), place(other, root)
            assert _is_ahead(at, then), f"Tab goes from {_words(one)!r} back to {_words(other)!r}"
    missed = [_words(part) for part in parts(root) if _wants_the_keyboard(part) and part not in order]
    assert not missed, f"Tab never comes to {missed}"
    assert chain(root, Qt.Key.Key_Backtab) == order[::-1], "Shift-Tab goes another way"


def _is_ahead(one: QRect, other: QRect) -> bool:
    same_line = one.top() < other.bottom() and other.top() < one.bottom()
    ahead = other.left() >= one.left() if same_line else other.top() >= one.top()
    # The next column begins at the top again.
    return ahead or other.left() > one.right()


def assert_the_ring_crosses_no_words(root: QWidget) -> None:
    """Wherever Tab goes, the ring lies around one thing and through nothing."""

    words = _in_sight(root)
    for stop in parts(root):
        if not isinstance(stop, Pressable) or not _wants_the_keyboard(stop):
            continue
        if stop.visibleRegion().boundingRect() != stop.rect():
            # As the page does when the keyboard comes there.
            bring_into_view(stop)
            words = _in_sight(root)
        inner = place(stop, root).adjusted(-Ring.GAP, -Ring.GAP, Ring.GAP, Ring.GAP)
        outer = inner.adjusted(-Ring.THICK, -Ring.THICK, Ring.THICK, Ring.THICK)
        for seen, box in words:
            assert inner.contains(box) or not outer.intersects(box), (
                f"the ring around {_words(stop)!r} runs through {seen.words!r}"
            )


def _in_sight(root: QWidget) -> list[tuple[Read, QRect]]:
    """Reading scrolls through a page. What is cut off now is not where a ring could cross it."""

    words = []
    for seen in read(root):
        there = seen.part.visibleRegion().boundingRect() & seen.box
        if not there.isEmpty():
            words.append((seen, there.translated(place(seen.part, root).topLeft())))
    return words


def _wants_the_keyboard(part: QWidget) -> bool:
    return (
        bool(part.focusPolicy() & Qt.FocusPolicy.TabFocus)
        and part.focusProxy() is None and part.isEnabled()
    )


def spoken(part: QWidget) -> str:
    """What macOS reads out."""

    found = QAccessible.queryAccessibleInterface(part)
    return found.text(QAccessible.Text.Name) if found is not None else ""


def role(part: QWidget) -> QAccessible.Role:
    found = QAccessible.queryAccessibleInterface(part)
    assert found is not None
    return found.role()


def assert_all_named(root: QWidget) -> None:
    """Every control has a name, and nothing with a name is passed over.

    VoiceOver skips a plain widget, whatever its name is.
    """

    for part in parts(root):
        if isinstance(part, CONTROLS) and not isinstance(part, QScrollBar):
            assert spoken(part), f"{type(part).__name__} at {place(part, root).getRect()} has no name"
        if part.accessibleName() and part.isWindow() is False:
            assert role(part) not in (QAccessible.Role.Client, QAccessible.Role.Border), (
                f"{type(part).__name__} {part.accessibleName()!r} is never read out"
            )


# -- rest -------------------------------------------------------------------


@dataclass
class Count:
    paints: int = 0
    timers: int = 0
    layouts: int = 0
    styled: int = 0
    who: list[str] = field(default_factory=list)


class _Counter(QObject):
    def __init__(self, count: Count) -> None:
        super().__init__()
        self._count = count

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        kind, who = event.type(), type(watched).__name__
        if kind is QEvent.Type.Paint and isinstance(watched, QWidget):
            self._count.paints += 1
            self._count.who.append(who)
        elif kind is QEvent.Type.Timer and not _is_a_cache_of_qt(watched):
            self._count.timers += 1
            if isinstance(watched, QTimer):
                # Without a name for it nobody finds one that rings once in a hundred runs.
                who = f"{type(watched.parent()).__name__}, {watched.interval()} ms"
            self._count.who.append(f"timer of {who}")
        elif kind is QEvent.Type.LayoutRequest:
            self._count.layouts += 1
            self._count.who.append(f"layout of {who}")
        elif kind is QEvent.Type.StyleChange:
            self._count.styled += 1
        return False


def _is_a_cache_of_qt(watched: QObject) -> bool:
    """Qt itself looks now and then which pixmaps and fonts nobody uses, as long as there are any.

    The cache for fonts has no name of its own: it is an object without a parent, and no class of
    ours is as plain as that.
    """

    name = watched.metaObject().className()
    return name == "QPMCache" or name == "QObject" and watched.parent() is None


A_MOMENT: Final = 100
"""Milliseconds. Whatever starts itself again and again to move something does so sooner."""


def _restless(root: QWidget) -> list[str]:
    """What will move in a moment, though nothing has happened. To wait for it would take longer than
    a quick Mac needs for the twenty turns in which :func:`assert_at_rest` counts."""

    timers = [timer for timer in root.findChildren(QTimer) if timer.isActive() and timer.interval() <= A_MOMENT]
    moving = [one for one in root.findChildren(QAbstractAnimation) if one.state() is QAbstractAnimation.State.Running]
    return [
        *(f"timer of {type(timer.parent()).__name__}, {timer.interval()} ms" for timer in timers),
        *(f"movement of {type(one.parent()).__name__}" for one in moving),
    ]


@contextmanager
def counted() -> Iterator[Count]:
    """How often anything is painted or arranged, or any timer rings, while the block runs."""

    running = QApplication.instance()
    assert running is not None
    count = Count()
    counter = _Counter(count)
    running.installEventFilter(counter)
    try:
        yield count
    finally:
        running.removeEventFilter(counter)


class Painted(QObject):
    """Which piece of a widget Qt has asked it to draw, each time.

    A picture cannot tell: taking one draws everything.
    """

    def __init__(self, widget: QWidget) -> None:
        super().__init__(widget)
        self.boxes: list[QRect] = []
        widget.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if isinstance(event, QPaintEvent):
            self.boxes.append(event.rect())
        return False


def assert_at_rest(root: QWidget) -> None:
    """Nobody touches the window, so nothing in it works: no paint, no timer, no arranging.

    A text cursor may blink. And what somebody has just begun may still come to its one moment, such
    as the sign that it takes a while: on a slow Mac just while this looks. So it looks again, and
    what never stops is there each time.
    """

    here = root.focusWidget()
    typing = isinstance(here, QLineEdit)
    for _ in range(5):
        pump(10)
        with counted() as count:
            pump(20)
        if not count.who:
            break
    assert count.layouts == 0, f"never done with arranging: {count.who[:5]}"
    assert typing or (count.paints, count.timers) == (0, 0), count.who
    assert not (left := _restless(root)), left


def close_all(but: Collection[QWidget] = ()) -> None:
    """Take every window away, as if the test had never been. With the last page of the first day
    the main window comes, so whatever came meanwhile goes as well."""

    _kept.clear()
    for _ in range(2):
        for window in QApplication.topLevelWidgets():
            if window not in but and shiboken6.isValid(window):
                window.close()
                window.deleteLater()
        pump()


def _text(part: QWidget) -> str:
    """What a part was given to show."""

    if isinstance(part, Pressable):
        return part.words
    if isinstance(part, QLineEdit):
        return part.displayText() or part.placeholderText()
    if isinstance(part, QComboBox):
        return part.currentText()
    text = getattr(part, "text", None)
    said = text() if callable(text) else ""
    return said if isinstance(said, str) else ""


def _words(part: QWidget) -> str:
    return part.accessibleName() or _text(part)


def _close(words: str) -> str:
    """Without the spaces, which a line break may have taken."""

    return "".join(words.split())


def _scrolls(part: QWidget) -> bool:
    """The content of a page is meant to be longer than its window."""

    above = part.parentWidget()
    return above is not None and isinstance(above.parentWidget(), QScrollArea)
