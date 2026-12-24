"""Two kinds of window: the app's own, and a sheet on top of everybody else's."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Final

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QCursor,
    QGuiApplication,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPaintEvent,
    QPen,
    QShortcut,
    QShowEvent,
)
from PySide6.QtWidgets import QVBoxLayout, QWidget

from cortex.apps.desktop_shell import mac_native
from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import SHEET_RADIUS
from cortex.apps.desktop_shell.theme.motion import Slide
from cortex.apps.desktop_shell.theme.palette import Ground, Kind, ground_of, palette_of, theme
from cortex.apps.desktop_shell.theme.sheet import sheet
from cortex.apps.desktop_shell.ui.keyboard import move_on
from cortex.apps.desktop_shell.ui.page import Page

_THERE: Final[set[QWidget]] = set()
"""Every window until Qt has deleted it. If Python threw away one whose last name has gone, that
could be in the middle of its own layout, and the program would end there."""


class _Window(QWidget):
    """Has a ground and a palette, and changes them with the day. It is there until somebody
    calls ``deleteLater``."""

    def __init__(self, ground: Ground, palette: Kind | None = None) -> None:
        super().__init__()
        self.setProperty("ground", ground)
        self.setProperty("own_palette", palette)
        _THERE.add(self)
        self.destroyed.connect(partial(_THERE.discard, self))
        theme().changed.connect(self._dress)
        self._dress()

    def _dress(self) -> None:
        self.setStyleSheet(sheet(palette_of(self).kind))
        if self.isVisible():
            self._dress_native()

    def _dress_native(self) -> None:
        raise NotImplementedError

    @called_by_qt
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        if self.focusWidget() is None:
            # Qt would hand the keyboard to the first button. Nobody has asked for that,
            # and the first Tab would then go to the second.
            self.setFocus()
        super().showEvent(event)
        self._dress_native()

    # -- the keyboard -------------------------------------------------------

    @called_by_qt
    def focusNextPrevChild(self, forward: bool) -> bool:  # noqa: N802
        return move_on(self, forward=forward)

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """A key that nothing else wanted. If it moves pages, it moves the one there is."""

        pages = (page for page in self.findChildren(Page) if page.isVisible())
        if not any(page.move_by_key(event) for page in pages):
            super().keyPressEvent(event)


class AppWindow(_Window):
    """Paper from edge to edge, the title only in the menu of windows.

    Escape and Command-W put it away. It stays there, and so does the session.
    """

    def __init__(
        self, title: str, size: tuple[int, int], least: tuple[int, int] | None = None, *,
        palette: Kind | None = None,
    ) -> None:
        """``palette`` is that of the day or of the night, whatever the system shows.

        What Qt draws itself has the colours of the program even then.
        """

        super().__init__("paper", palette)
        self.setWindowTitle(title)
        self._placed = False
        self.set_size(size, least)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Close), self, self.close)

    def set_size(self, size: tuple[int, int], least: tuple[int, int] | None = None) -> None:
        """Take another size, as when a place needs more room. It stays on the screen."""

        self.setMinimumSize(*(least or size))
        self.resize(*size)
        room = self.screen().availableGeometry()
        if self._placed:
            self.move(_within(QRect(self.pos(), self.size()), room))

    @called_by_qt
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        if not self._placed:
            self._placed = True
            box = QRect(QPoint(0, 0), self.size())
            box.moveCenter(self.screen().availableGeometry().center())
            self.move(_within(box, self.screen().availableGeometry()))
        super().showEvent(event)

    def _dress_native(self) -> None:
        mac_native.dress(self, ground_of(self).name(), dark=palette_of(self).kind == "night")

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        with QPainter(self) as painter:
            painter.fillRect(event.rect(), ground_of(self))

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)


class FloatingSheet(_Window):
    """Lies over other programs' windows, at the top right of the screen in use.

    It never takes the keyboard by itself. It is always exactly as high as what
    is on it, at once and not one change later, if that stands in arrangements of
    ``arrange``: Qt's own layouts pass a change on one turn later, each of them.
    What is higher than the screen scrolls. ``column`` is where the parts go.
    """

    WIDTH: Final = 380
    MARGIN: Final = 16
    SLIDE: Final = 24

    escaped = Signal()

    def __init__(self, what: str) -> None:
        """``what`` this is, for those who listen."""

        super().__init__("sheet")
        self.setWindowTitle(what)
        self.setAccessibleName(what)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        # Otherwise macOS hides it as soon as another program is in front.
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self._home = QPoint()
        self._leaving = False
        self._presence = Slide(self, self._place)
        self.page = Page(side=22, top=20, bottom=18, round_by=SHEET_RADIUS)
        self.column = self.page.column
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.addWidget(self.page)
        self.page.settled.connect(self.fit)

    # -- size ---------------------------------------------------------------

    def fit(self) -> None:
        """Be as high as the content is now, without waiting until Qt has passed a change on."""

        most = self._screen_room().height() - 2 * self.MARGIN
        self.setFixedSize(self.WIDTH, min(self.page.content.heightForWidth(self.WIDTH), most))

    def _screen_room(self) -> QRect:
        screen = QGuiApplication.screenAt(QCursor.pos()) if not self.isVisible() else None
        return (screen or self.screen()).availableGeometry()

    # -- coming and going ---------------------------------------------------

    def appear(self) -> None:
        """Come in from the right. One that is already there stays where it is."""

        room = self._screen_room()
        self.fit()
        self._leaving = False
        self._home = QPoint(room.right() + 1 - self.MARGIN - self.WIDTH, room.top() + self.MARGIN)
        if not self.isVisible():
            self._presence.jump(0.0)
            self.show()
        self._presence.settle(1.0)

    def leave(self, then: Callable[[], None] | None = None) -> None:
        """Fade, where it is."""

        def gone() -> None:
            self.hide()
            if then is not None:
                then()

        self._leaving = True
        self._presence.leave(0.0, then=gone)

    def take_keyboard(self) -> None:
        """A person asked for it by a shortcut or in the menu."""

        self.activateWindow()
        self.raise_()
        if self.focusWidget() in (None, self):
            self.focusNextChild()

    def _place(self, presence: float) -> None:
        aside = 0 if self._leaving else round(self.SLIDE * (1 - presence))
        self.move(self._home.x() + aside, self._home.y())
        self.setWindowOpacity(presence)

    # -- drawing ------------------------------------------------------------

    def _dress_native(self) -> None:
        mac_native.float_above(self)

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = palette_of(self)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            box = QRectF(self.rect())
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(palette.sheet)
            if palette.kind == "night":
                # A shadow is not seen on a dark window. An edge is.
                painter.setPen(QPen(palette.rule, 1))
                box.adjust(0.5, 0.5, -0.5, -0.5)
            painter.drawRoundedRect(box, SHEET_RADIUS, SHEET_RADIUS)

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.escaped.emit()
            return
        super().keyPressEvent(event)


def _within(box: QRect, room: QRect) -> QPoint:
    """The nearest place for ``box`` that lies inside ``room``."""

    return QPoint(
        max(room.left(), min(box.left(), room.right() + 1 - box.width())),
        max(room.top(), min(box.top(), room.bottom() + 1 - box.height())),
    )

