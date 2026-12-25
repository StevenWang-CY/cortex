"""The ring that shows where the keyboard is, and only to those who use it."""

from __future__ import annotations

from typing import Final

import shiboken6
from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, Qt
from PySide6.QtGui import QFocusEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QAbstractScrollArea, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.palette import palette_of

_BY_KEY: Final = {
    Qt.FocusReason.TabFocusReason,
    Qt.FocusReason.BacktabFocusReason,
    Qt.FocusReason.ShortcutFocusReason,
}
_FOR_NOW: Final = {
    Qt.FocusReason.ActiveWindowFocusReason,
    Qt.FocusReason.PopupFocusReason,
    Qt.FocusReason.MenuBarFocusReason,
}
_FOLLOWED: Final = {
    QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.Hide,
    QEvent.Type.ParentChange,
}


class Ring(QWidget):
    """Drawn outside the thing it is around, as on the web and by macOS itself.

    A view may delete that thing at any time, or something around it. The ring lets go
    as soon as Qt says that it is gone, and touches only what is still there: an error
    in an event of Qt can end the program, not only the drawing.
    """

    GAP: Final = 3
    THICK: Final = 2

    def __init__(self, stage: QWidget) -> None:
        super().__init__(stage)
        self._stage = stage
        self._around: QWidget | None = None
        self._followed: list[QWidget] = []
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        # Otherwise it would come up together with a window that is not on the screen yet.
        self.hide()

    @property
    def around(self) -> QWidget | None:
        return self._around

    def show_around(self, widget: QWidget) -> None:
        """The one before has been left: Qt tells that first."""

        self._around = widget
        widget.destroyed.connect(self.leave)
        at: QWidget | None = widget
        while at is not None and at is not self._stage:
            self._followed.append(at)
            at.installEventFilter(self)
            at = at.parentWidget()
        self.follow()

    def leave(self) -> None:
        for widget in self._followed:
            if shiboken6.isValid(widget):
                widget.removeEventFilter(self)
        if self._around is not None and shiboken6.isValid(self._around):
            self._around.destroyed.disconnect(self.leave)
        self._followed.clear()
        self._around = None
        self.hide()

    @called_by_qt
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() in _FOLLOWED:
            self.follow()
        return False

    def follow(self) -> None:
        """Be where the thing is now, if it is there and has the keyboard."""

        widget = self._around
        if widget is None or not (widget.isVisible() and widget.hasFocus()):
            self.hide()
            return
        reach = self.GAP + self.THICK
        at = widget.mapTo(self._stage, QPoint(0, 0))
        self.setGeometry(
            at.x() - reach, at.y() - reach, widget.width() + 2 * reach, widget.height() + 2 * reach
        )
        self.raise_()
        self.show()

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(palette_of(self).ink, self.THICK))
            half = self.THICK / 2
            radius = self.GAP + self.THICK + half
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(half, half, -half, -half), radius, radius)


def arrived(widget: QWidget, event: QFocusEvent) -> None:
    """Call when ``widget`` gets the focus."""

    ring = ring_of(widget)
    if event.reason() in _BY_KEY:
        ring.show_around(widget)
    elif event.reason() in _FOR_NOW and ring.around is widget:
        ring.follow()
    else:
        ring.leave()


def left(widget: QWidget, event: QFocusEvent) -> None:
    """Call when ``widget`` loses it. Another window in front does not count as moving on."""

    ring = ring_of(widget)
    if ring.around is not widget:
        return
    if event.reason() in _FOR_NOW:
        ring.hide()
    else:
        ring.leave()


def ring_of(widget: QWidget) -> Ring:
    """One ring for each window, and one for each page that scrolls inside it."""

    stage = _stage(widget)
    found = stage.findChild(Ring, options=Qt.FindChildOption.FindDirectChildrenOnly)
    return found if found is not None else Ring(stage)


def _stage(widget: QWidget) -> QWidget:
    at = widget
    while (above := at.parentWidget()) is not None and not at.isWindow():
        if isinstance(above.parentWidget(), QAbstractScrollArea) and at is not widget:
            return at
        at = above
    return at
