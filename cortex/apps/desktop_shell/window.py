"""The window of the app. It has three places, and is as wide as the one somebody is at needs."""

from __future__ import annotations

import json
from collections.abc import MutableMapping
from typing import TYPE_CHECKING, Any, Final, Literal

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QGuiApplication, QHideEvent, QKeySequence, QShortcut, QShowEvent
from PySide6.QtWidgets import QSizePolicy, QStackedLayout, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import GUTTER, TIGHT
from cortex.apps.desktop_shell.ui.arrange import Bar, Column
from cortex.apps.desktop_shell.ui.mark import Brand
from cortex.apps.desktop_shell.ui.places import Places
from cortex.apps.desktop_shell.ui.window import AppWindow

if TYPE_CHECKING:
    from cortex.apps.desktop_shell.views.days.page import DaysPage
    from cortex.apps.desktop_shell.views.settings.page import SettingsPage
    from cortex.apps.desktop_shell.views.today.page import TodayPage

Place = Literal["today", "days", "settings"]

_NAMES: Final[dict[Place, str]] = {"today": "Today", "days": "Days", "settings": "Settings"}
_KEY: Final = "window"
_FRAME: Final = (
    Qt.WindowType.Window | Qt.WindowType.CustomizeWindowHint | Qt.WindowType.WindowTitleHint
    | Qt.WindowType.WindowSystemMenuHint | Qt.WindowType.WindowCloseButtonHint
    | Qt.WindowType.WindowMinimizeButtonHint | Qt.WindowType.WindowMaximizeButtonHint
)
"""That of every window, but it cannot be given a screen of its own."""
_NO_LIMIT: Final = 0xFFFFFF
"""What Qt calls ``QWIDGETSIZE_MAX``."""
_FAR: Final = 20_000
"""No screen is so large, and none begins so far away."""


class MainWindow(AppWindow):
    """Today is one narrow column that finds room beside other windows. For the other places
    the window grows to the right, and back at Today it is as it was before.

    It never has a screen for itself: a column of 400 px does not fill one. As large as the
    screen is a size like any other, and belongs to the place that somebody has given it at.

    Whoever builds the app hands the pages in and wires them. Each says in ``SIZE`` what the
    window should offer it, and in ``LEAST`` what all of it can live with.
    """

    def __init__(
        self, today: TodayPage, days: DaysPage, settings: SettingsPage, kept: MutableMapping[str, str]
    ) -> None:
        """``kept`` outlives the app: where the window was left, and how large."""

        super().__init__("Cortex", today.SIZE, today.LEAST)
        self.setWindowFlags(_FRAME)
        self.today, self.days, self.settings = today, days, settings
        self._pages: dict[Place, Any] = {"today": today, "days": days, "settings": settings}
        self._place: Place = "today"
        self._kept = kept
        self._sizes: dict[bool, QSize] = {}
        """How large somebody wants it at Today (``False``), and at the other two."""
        self._left_at: QPoint | None = None
        self._pushed: tuple[QPoint, QPoint] | None = None
        """Where the window stood before it grew over the edge of the screen, and stands since."""

        self.head = _Head()
        for name, place in zip(_NAMES, self.head.places.places, strict=True):
            place.clicked.connect(lambda _=False, name=name: self._press(name))
        self.head.brand.set_held(today.is_still)
        today.still.connect(self.head.brand.set_held)
        body = QWidget()
        body.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self._stack = QStackedLayout(body)
        for page in self._pages.values():
            self._stack.addWidget(page)
        whole = Column(self)
        whole.put(self.head)
        whole.put(body, takes_the_rest=True)

        QShortcut(QKeySequence("Ctrl+,"), self, lambda: self._go("settings"))
        QShortcut(QKeySequence("Ctrl+Shift+P"), self, self._pause_or_resume, autoRepeat=False)
        self._remember()
        self._take_size()

    # -- places -------------------------------------------------------------

    @property
    def place(self) -> Place:
        return self._place

    def show_place(self, place: Place, page: str | None = None) -> None:
        """Go there and come to the front: somebody has asked for it. ``page`` is one of the
        settings, by its name in ``views/settings/page.py``."""

        self._go(place)
        if place == "settings" and page is not None:
            self.settings.open(page)
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def _press(self, place: Place) -> None:
        """The name of the place somebody is at already leads back to its first page."""

        if place != self._place:
            self._go(place)
        elif place == "days":
            self.days.close_day()
        elif place == "settings":
            self.settings.open("general")

    def _pause_or_resume(self) -> None:
        self._go("today")
        self.today.pause_or_resume()

    def _go(self, place: Place) -> None:
        if place == self._place:
            return
        self._note_size()
        self._place = place
        index = list(_NAMES).index(place)
        self.head.places.go(index)
        self._stack.setCurrentIndex(index)
        at = self.focusWidget()
        if at is not None and not self.head.isAncestorOf(at):
            # Qt gives the keyboard to whatever had it on that page last. Nobody has chosen that
            # now, and it may not even be there any more.
            self.setFocus()
        self._take_size()

    # -- how large it is, and where -----------------------------------------

    def _take_size(self) -> None:
        """Be as large as this place needs, or as somebody has made it for this place, and
        stand on the screen as a whole, title bar included."""

        page, wide, before = self._pages[self._place], self._place != "today", self.pos()
        size = self._sizes.get(wide) or QSize(*page.SIZE).expandedTo(QSize(0, self.height()))
        room, frame = self._room(), self.frameGeometry().size() - self.size()
        if self._placed:
            # It may have been made on a larger screen.
            size = size.boundedTo(room.size() - frame)
        size = size.expandedTo(QSize(*page.LEAST))
        self.setMinimumSize(*page.LEAST)
        self.setMaximumWidth(_NO_LIMIT if wide else page.SIZE[0])
        self.resize(size)
        if not self._placed:
            return
        whole = size + frame
        self.move(
            max(room.left(), min(before.x(), room.right() + 1 - whole.width())),
            max(room.top(), min(before.y(), room.bottom() + 1 - whole.height())),
        )
        if wide and self.pos() != before:
            self._pushed = before, self.pos()
        elif not wide and self._pushed is not None:
            home, pushed = self._pushed
            if self.pos() == pushed:
                self.move(home)
            self._pushed = None

    def _room(self) -> QRect:
        """What there is for windows on the screen it stands on. After a move Qt itself knows
        about another screen only later."""

        screen = QGuiApplication.screenAt(self.pos() + QPoint(self.width() // 2, TIGHT))
        return (screen or self.screen()).availableGeometry()

    def _note_size(self) -> None:
        self._sizes[self._place != "today"] = self.size()

    # -- from one day to the next -------------------------------------------

    def _remember(self) -> None:
        """What makes no sense was not kept by this window. It opens as on the first day."""

        try:
            kept = json.loads(self._kept.get(_KEY, "{}"))
            at, narrow, wide = (_two_numbers(kept[name]) for name in ("at", "narrow", "wide"))
        except (ValueError, TypeError, KeyError, RecursionError):
            return
        self._left_at = QPoint(*at)
        self._sizes = {False: QSize(*narrow), True: QSize(*wide)}

    def _keep(self) -> None:
        self._note_size()
        at = self._pushed[0] if self._pushed is not None and self.pos() == self._pushed[1] else self.pos()
        sizes = {
            name: self._sizes.get(wide, QSize(*size)).toTuple()
            for name, wide, size in (("narrow", False, self.today.SIZE), ("wide", True, self.days.SIZE))
        }
        self._kept[_KEY] = json.dumps({"at": at.toTuple(), **sizes})

    @called_by_qt
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if event.spontaneous():
            return
        at, self._left_at = self._left_at, None
        # The screen it was on may be gone. Then it opens in the middle of this one.
        if at is not None and QGuiApplication.screenAt(at + QPoint(self.width() // 2, TIGHT)):
            self.move(at)
        self._take_size()

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        self._keep()
        super().hideEvent(event)

    @called_by_qt
    def event(self, event: QEvent) -> bool:
        if event.type() is QEvent.Type.WindowDeactivate:
            self._keep()
        return super().event(event)


class _Head(QWidget):
    """The mark, and the places. However wide the window is, they stay where they are: whoever
    went somewhere by mistake finds the way back under the pointer."""

    _HIGH: Final = 30

    def __init__(self) -> None:
        super().__init__()
        self.brand = Brand("Cortex")
        self.places = Places(list(_NAMES.values()), "Places", across=True)
        line = QWidget(self)
        bar = Bar(line)
        bar.put(self.brand)
        bar.put(self.places, far=True)
        line.setGeometry(GUTTER, TIGHT, 400 - 2 * GUTTER, self._HIGH)
        self.setFixedHeight(TIGHT + self._HIGH)


def _two_numbers(kept: object) -> tuple[int, int]:
    match kept:
        case [int(one), int(other)] if abs(one) < _FAR and abs(other) < _FAR:
            return one, other
    raise ValueError("no two numbers that a screen could have")


__all__ = ["MainWindow", "Place"]
