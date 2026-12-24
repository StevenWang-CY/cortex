"""Two kinds of window: the app's own, and a sheet on top of everybody else's."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Final

from PySide6.QtCore import QMargins, QPoint, QRect, QRectF, QSize, Qt, Signal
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
Size = tuple[int, int]
ANY: Final[Size] = (0xFFFFFF, 0xFFFFFF)
"""No limit. Qt calls it ``QWIDGETSIZE_MAX``."""
_INTO_THE_BAR: Final = 8
"""Of the title bar, so many pixels down: that is what somebody holds a window by."""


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
        self.setStyleSheet(sheet(palette_of(self)))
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

    All of it is on the screen, title bar included: where somebody has put it, or as near to that
    as there is room, and no larger than the screen. Command-W puts it away. It stays there, and
    so does the session.
    """

    def __init__(
        self, title: str, size: Size, least: Size | None = None, *,
        palette: Kind | None = None,
    ) -> None:
        """``palette`` is that of the day or of the night, whatever the system shows.

        What Qt draws itself has the colours of the program even then.
        """

        super().__init__("paper", palette)
        self.setWindowTitle(title)
        self._placed = False
        self._home = self._stands = QPoint()
        """Where somebody has put it, and where it makes room for itself."""
        self._given = size
        """How large it was made here. Any other size is somebody's own."""
        self.set_size(size, least)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Close), self, self.close)

    def come_forward(self) -> None:
        """Somebody asks for it, wherever it is by now. It may lie in the Dock."""

        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    @property
    def can_be_seen(self) -> bool:
        """Some of it, at least: it is neither in the Dock nor behind the windows of others."""

        handle = self.windowHandle()
        return self.isVisible() and not self.isMinimized() and handle is not None and handle.isExposed()

    # -- how large it is, and where -----------------------------------------

    def fit(self) -> None:
        """Be on the screen as a whole, on whichever it opens."""

        self.set_size(self.size().toTuple(), self._least, self._most)

    def set_size(self, size: Size, least: Size | None = None, most: Size = ANY) -> None:
        """Be so large, as far as there is room. ``least`` and ``most`` are for whoever pulls at
        the edges."""

        self._least, self._most = least or size, most
        wanted, smallest, largest = QSize(*size), QSize(*self._least), QSize(*most)
        room, frame = self._room(), self.frameGeometry().size() - self.size()
        if self._placed:
            wanted, smallest = (one.boundedTo(room.size() - frame) for one in (wanted, smallest))
        wanted = wanted.expandedTo(smallest)
        self._given = wanted.toTuple()
        # In one step, so that nobody sees it in another size on the way.
        self.setMinimumSize(smallest.boundedTo(self.size()))
        self.setMaximumSize(largest.expandedTo(self.size()))
        if self._placed:
            # Whoever hears of the new size may ask for the next one, and where this one is at home.
            self._stands = _within(QRect(self.home, wanted + frame), room)
            self.setGeometry(QRect(self._stands + self.geometry().topLeft() - self.pos(), wanted))
        else:
            self.resize(wanted)
        self.setMinimumSize(smallest)
        self.setMaximumSize(largest)

    @property
    def chosen_size(self) -> Size | None:
        """What somebody has made of it, if they have."""

        now: Size = self.size().toTuple()
        return now if now != self._given else None

    @property
    def home(self) -> QPoint:
        """Where somebody has put it. Where it only makes room for itself is not that place."""

        if self.pos() != self._stands:
            self._home = self._stands = self.pos()
        return self._home

    def first_place(self) -> QPoint:
        """Where it opens: in the middle."""

        box = QRect(QPoint(0, 0), self.frameGeometry().size())
        box.moveCenter(self.screen().availableGeometry().center())
        return box.topLeft()

    def _room(self) -> QRect:
        """What there is for windows on the screen it stands on. After a move Qt itself knows
        about another screen only later."""

        screen = QGuiApplication.screenAt(self.pos() + QPoint(self.width() // 2, _INTO_THE_BAR))
        return (screen or self.screen()).availableGeometry()

    @called_by_qt
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        if not event.spontaneous():
            if not self._placed:
                self._placed = True
                self.move(self.first_place())
            self.fit()
        super().showEvent(event)

    # -- how it looks -------------------------------------------------------

    def _dress_native(self) -> None:
        mac_native.dress(self, ground_of(self).name(), dark=palette_of(self).kind == "night")

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        with QPainter(self) as painter:
            painter.fillRect(event.rect(), ground_of(self))


class FloatingSheet(_Window):
    """Lies over other programs' windows, at the top right of the screen in use.

    It never takes the keyboard by itself. It is always exactly as high as what
    is on it, at once and not one change later, if that stands in arrangements of
    ``arrange``: Qt's own layouts pass a change on one turn later, each of them.
    What is higher than the screen scrolls. ``column`` is where the parts go.
    """

    WIDTH: Final = 380
    SIDE: Final = 22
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
        self.page = Page(side=self.SIDE, top=20, bottom=18, round_by=SHEET_RADIUS)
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
        if self._leaving or not self.isVisible():
            self._home = self._place_in(room)
        self._leaving = False
        if not self.isVisible():
            self._presence.jump(0.0)
            self.show()
        self._presence.settle(1.0)

    def _place_in(self, room: QRect) -> QPoint:
        """At the top right. If a window of ours can be seen there, beside that, with the same upper
        edge, on the side where there is more room: it may be about what stands in it."""

        box = QRect(room.right() + 1 - self.MARGIN - self.WIDTH, room.top() + self.MARGIN, self.width(), self.height())
        around = QMargins(self.MARGIN, self.MARGIN, self.MARGIN, self.MARGIN)
        for window in _THERE:
            frame = window.frameGeometry()
            if not isinstance(window, AppWindow) or not window.can_be_seen or not frame.intersects(box):
                continue
            left, right = frame.left() - room.left(), room.right() - frame.right()
            box.moveLeft(frame.left() - self.MARGIN - self.WIDTH if left >= right else frame.right() + 1 + self.MARGIN)
            box.moveTop(frame.top())
            if max(left, right) >= self.WIDTH + 2 * self.MARGIN:
                return _within(box, room.marginsRemoved(around))
        return QPoint(room.right() + 1 - self.MARGIN - self.WIDTH, room.top() + self.MARGIN)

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

