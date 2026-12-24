"""What every page of Settings is made of: a first line, sections, and rows that hold at once."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Final, cast

from PySide6.QtCore import QEvent, QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QShowEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import GUTTER, HAIR, SECTION, TIGHT
from cortex.apps.desktop_shell.theme.typeface import Role
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.ask import Answer, Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.page import Page, bring_into_view
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import LiveText, Text, say
from cortex.apps.desktop_shell.ui.typeset import Block
from cortex.apps.desktop_shell.views.keyboard import hand_on
from cortex.apps.desktop_shell.views.seen import Seen
from cortex.apps.desktop_shell.views.settings.store import MOMENT, Store, as_said
from cortex.apps.desktop_shell.views.waiting import Waiting

SIDE: Final = GUTTER
TOP: Final = SECTION
"""As on every page of the window: whoever goes from one to the other finds the first line where
it was."""
WIDEST: Final = 640 + 2 * SIDE
"""A control that is further away from its words than this belongs to nothing any more."""
_BOTTOM: Final = 44
_MEASURE: Final = 440
"""A line of running text longer than this makes the eye lose its place."""
_IN_A_ROW: Final = 590
"""The words of a row are so wide beside a switch, and mostly they are one sentence. So may be what
stands above the rows."""
_COPIED: Final = "Copied"
_COPIED_MS: Final = 2_000
WAITS: Final = "One moment…"
"""On a button that was pressed, until there is an answer."""


class Leaf(Page):
    """One page. Its first line is the answer to what somebody came to find out."""

    place_wanted = Signal(str)
    """Another page of Settings, by its name in ``PLACES``."""
    remedy_wanted = Signal(str)
    """While Cortex is not there: a ``Remedy``."""
    back = Signal()
    """Somebody has come to this page, or back to its window. What macOS and other programs have
    to say may be something else by now."""

    def __init__(self, first_line: str = "", about: str = "", *, aloud: bool = False) -> None:
        """``aloud``: another first line is news to those who listen."""

        super().__init__(side=SIDE, top=TOP, bottom=_BOTTOM)
        self.content.setMaximumWidth(WIDEST)
        self.seen = Seen(self)
        self.first_line = _FirstLine(first_line, self.seen, aloud=aloud)
        self.about = Paragraph(about)
        self.column.put(self.first_line)
        self.column.put(self.about, TIGHT)

    def add(self, part: QWidget, gap: int = SECTION) -> None:
        self.column.put(part, gap)

    def have(self, part: QWidget, there: bool) -> None:
        """Show a part of the page, or take it out.

        If the keyboard was in it, that goes to the first line: nothing can be pressed there by
        mistake, and Tab goes on from there.
        """

        if not there:
            hand_on(part, self.first_line)
        present(part, there)

    @called_by_qt
    def event(self, event: QEvent) -> bool:
        if event.type() is QEvent.Type.WindowActivate and self.isVisible():
            self.back.emit()
        return super().event(event)

    @called_by_qt
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if not event.spontaneous() and self.isActiveWindow():
            self.back.emit()


class _FirstLine(LiveText):
    """Those who listen hear another one once, and only while the page can be seen."""

    def __init__(self, text: str, seen: Seen, *, aloud: bool) -> None:
        super().__init__(text, "lead")
        self._seen = seen
        self._is_news = aloud
        self._heard = ""

    def tell(self, text: str, spoken: str = "") -> bool:
        self._aloud = self._is_news and self._seen.now and text not in (MOMENT, self._heard)
        if self._aloud:
            self._heard = text
        return super().tell(text, spoken)


class Section(Group):
    """Things that belong together, under a heading of their own. All of it can be hidden."""

    def __init__(self, title: str, about: str = "") -> None:
        super().__init__(title)
        self.heading, self.about = LiveText(title, "head"), Paragraph(about, widest=_IN_A_ROW)
        self.column = Column(self)
        self.column.put(self.heading)
        self.column.put(self.about, 2)

    def add(self, *parts: QWidget, gap: int = 0) -> None:
        """One directly under the other. ``gap`` stands before the first."""

        for index, part in enumerate(parts):
            self.column.put(part, 0 if index else gap)


class Paragraph(Text):
    """Running text, never wider than somebody likes to read."""

    def __init__(self, text: str = "", *, widest: int = _MEASURE) -> None:
        self._widest = widest
        super().__init__(text, "body", "ink_2")

    def _set(self, width: int) -> Block:
        return super()._set(min(width, self._widest))


class CopyButton(Button):
    """Puts something on the clipboard, and says so for a moment. Nothing beside it moves."""

    def __init__(self, label: str, what: Callable[[], str]) -> None:
        super().__init__(_COPIED)
        self._what = what
        after = self.sizeHint().width()
        self.setText(label)
        self.setMinimumWidth(max(after, self.sizeHint().width()))
        self.clicked.connect(self._copy)
        self._over = QTimer(self, singleShot=True, interval=_COPIED_MS)
        self._over.timeout.connect(lambda: self.setText(label))

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self._what())
        self.setText(_COPIED)
        say(self, _COPIED)
        self._over.start()


# -- what did not work ------------------------------------------------------


class Reason(LiveText):
    """Why a press came to nothing. It stands right under what was pressed."""

    def __init__(self) -> None:
        super().__init__("", "body", "ink", aloud=True)

    def give(self, why: str, *, in_view: bool = True) -> None:
        """Say it, or with no words say that all is well again.

        Without ``in_view`` the page stays where it is: what comes by itself moves nothing.
        """

        if self.tell(why) and why and in_view:
            # Once it has found its place, which may be below the edge of the page.
            QTimer.singleShot(0, self, lambda: bring_into_view(self))


# -- rows -------------------------------------------------------------------


class Told(Row):
    """A row that can also say why something did not work, right under its words, and what to
    press then. ``acted`` tells that it was pressed.

    Without a help its height is that of a row with a switch, whatever its control is.
    """

    acted = Signal()

    def __init__(
        self, title: str, help: str = "", control: QWidget | None = None, *,
        role: Role = "body", marked: str = "",
    ) -> None:
        super().__init__(title, help, control, role=role, marked=marked)
        self.trouble = Reason()
        self.button = Button("")
        self.button.clicked.connect(self.acted)
        layout, bar = self.layout(), Bar()
        bar.put(self.button)
        assert layout is not None
        self._whole, self._words = layout, cast(Column, layout.itemAt(0))
        self._around = layout.contentsMargins()
        self._is_asked = isinstance(control, Ask)
        self._words.put(self.trouble, HAIR)
        self._words.put(bar, HAIR)
        self._fit()

    def put(self, part: QWidget) -> None:
        """Something more about it, under its words."""

        self._words.put(part, HAIR)

    def tell(self, why: str, act: str = "", *, in_view: bool = True) -> None:
        self.button.setText(act)
        self.trouble.give(why, in_view=in_view)

    def set_help(self, text: str) -> None:
        super().set_help(text)
        self._fit()

    def _fit(self) -> None:
        """The words of a question stand higher in it than a switch, and those it is about beside them."""

        if self._is_asked and not self.help.text():
            self._whole.setContentsMargins(0, 6, 0, 5)
            self._words.setContentsMargins(0, 1, 0, 0)
        else:
            self._whole.setContentsMargins(self._around)
            self._words.setContentsMargins(0, 0, 0, 0)


def follow(
    part: QWidget, store: Store, name: str, show: Callable[[Any], None],
    tell: Callable[[str, bool], None],
) -> None:
    """Keep a part up with one setting for as long as it is there.

    ``show`` gets the value, without anybody having pressed anything. ``tell`` gets the reason
    why the last change did not hold, and whether somebody has just made it.
    """

    _Follower(part, store, name, show, tell)


class _Follower(QObject):
    """It also waits for the answer to a change, and not for ever."""

    def __init__(
        self, part: QWidget, store: Store, name: str, show: Callable[[Any], None],
        tell: Callable[[str, bool], None],
    ) -> None:
        super().__init__(part)
        self._store, self._name = store, name
        self._show, self._tell = show, tell
        self._asked: object | None = None
        self._waiting = Waiting(self)
        self._waiting.lost.connect(lambda: store.give_up(name))
        part.destroyed.connect(store.listen(self._look))
        self._look()

    def _look(self) -> None:
        store, name = self._store, self._name
        asked = store.asked(name)
        if asked is not self._asked:
            self._asked = asked
            if asked is None:
                self._waiting.end()
            else:
                self._waiting.begin()
        self._show(store.value(name))
        self._tell(as_said(store.why_not(name)), store.was_refused(name))


class Setting(Told):
    """Something to choose. What somebody chooses holds at once; if it cannot, it says why."""

    def __init__(
        self, store: Store, name: str, title: str, help: str, control: QWidget,
        show_it: Callable[[Any], None],
    ) -> None:
        super().__init__(title, help, control)
        follow(self, store, name, show_it, lambda why, pressed: self.tell(why, in_view=pressed))


def on_off(store: Store, name: str, title: str, help: str = "") -> Setting:
    """A setting that is on or off."""

    control = Switch()
    control.clicked.connect(lambda on: store.change(name, on))
    # Nobody has chosen yet: then it is on, as in a browser that shows the day on new tabs.
    return Setting(store, name, title, help, control, lambda on: control.setChecked(on is not False))


def one_of(
    store: Store, name: str, title: str, help: str = "", *, question: str,
    answers: Sequence[Answer], says: Callable[[Any], str],
) -> Setting:
    """A setting with a few sensible values. ``says`` is how one that holds is written."""

    control = Ask("", question, answers)
    control.answered.connect(lambda value: store.change(name, value))

    def show(value: Any) -> None:
        words = says(value)
        control.button.setText(words)
        # What reads the same is the same, whatever an earlier version has called it.
        control.holds = next((answer for answer in answers if answer[0] == words), (words, value))

    return Setting(store, name, title, help, control, show)


__all__ = [
    "SIDE", "TOP", "WAITS", "WIDEST", "CopyButton", "Leaf", "Paragraph", "Reason", "Section",
    "Setting", "Told", "follow", "on_off", "one_of",
]
