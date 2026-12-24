"""What does not fit scrolls, and nothing moves aside for the bar."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent, QResizeEvent
from PySide6.QtWidgets import QFrame, QScrollArea, QScrollBar, QSizePolicy, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.ui.arrange import Column

_BAR: Final = 10
_STEP: Final = 40
"""How far an arrow key moves the page."""
_STAYS: Final = 40
"""What is still to be seen of the page after it was turned."""
_LINGERS_MS: Final = 900


class _Bar(QScrollBar):
    """There while the page moves, a moment longer, and for as long as the pointer is on it."""

    def __init__(self, page: QWidget) -> None:
        super().__init__(Qt.Orientation.Vertical, page)
        self.setProperty("thin", True)
        self.hide()
        self._over = QTimer(self, singleShot=True, interval=_LINGERS_MS)
        self._over.timeout.connect(self._go)

    def come(self) -> None:
        self.setVisible(self.maximum() > self.minimum())
        self._over.start()

    def _go(self) -> None:
        if not self.underMouse():
            self.hide()

    @called_by_qt
    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        super().leaveEvent(event)
        self._over.start()


class Page(QScrollArea):
    """A column of parts. ``column`` is its layout.

    It is as wide as the place it has, and never wider: there is no way to look
    to the right. The bar is there only while somebody scrolls. It lies over the margin,
    so that a line can run from edge to edge and the text keeps its width. Tab goes
    from control to control and never stops at the page itself.
    """

    settled = Signal()
    """The parts have found their places and may need another height."""

    def __init__(self, *, side: int = 0, top: int = 0, bottom: int = 0, round_by: int = 0) -> None:
        """``round_by`` is the radius of the corners the page lies in. The bar keeps out of them."""

        super().__init__()
        self._round_by = round_by
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.content.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.column = Column(self.content, side=side, top=top, bottom=bottom)
        self.setWidget(self.content)
        # Without these the content would paint a ground of its own.
        self.content.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)

        self.bar = _Bar(self)
        inner = self.verticalScrollBar()
        inner.rangeChanged.connect(lambda *_: self._fit_bar())
        inner.valueChanged.connect(self.bar.setValue)
        inner.valueChanged.connect(self.bar.come)
        self.bar.valueChanged.connect(inner.setValue)

    def _fit_bar(self) -> None:
        inner = self.verticalScrollBar()
        self.bar.setRange(inner.minimum(), inner.maximum())
        # Qt tells about a new range before it has set the step that belongs to it.
        self.bar.setPageStep(self.viewport().height())
        self.bar.setSingleStep(inner.singleStep())
        if inner.maximum() == inner.minimum():
            self.bar.hide()

    @called_by_qt
    def viewportEvent(self, event: QEvent) -> bool:  # noqa: N802
        done = super().viewportEvent(event)
        if event.type() is QEvent.Type.LayoutRequest:
            self.settled.emit()
        return done

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.bar.setGeometry(self.width() - _BAR, self._round_by, _BAR, self.height() - 2 * self._round_by)

    # -- the keyboard -------------------------------------------------------

    def move_by_key(self, event: QKeyEvent) -> bool:
        """Scroll, if this is a key for it and there is more to see. Says whether it was."""

        bar, whole = self.verticalScrollBar(), self.viewport().height() - _STAYS
        back = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        ways: dict[int, int] = {
            Qt.Key.Key_Down: _STEP, Qt.Key.Key_Up: -_STEP,
            Qt.Key.Key_PageDown: whole, Qt.Key.Key_PageUp: -whole,
            Qt.Key.Key_Space: -whole if back else whole,
            Qt.Key.Key_End: bar.maximum(), Qt.Key.Key_Home: -bar.maximum(),
        }
        way = ways.get(event.key())
        if way is None or not bar.maximum():
            return False
        bar.setValue(bar.value() + way)
        return True

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """What no control on the page wanted."""

        event.setAccepted(self.move_by_key(event))


def bring_into_view(part: QWidget) -> None:
    """Scroll the page that ``part`` is on until it can be seen."""

    at = part.parentWidget()
    while at is not None:
        if isinstance(at, Page):
            at.ensureWidgetVisible(part)
        at = at.parentWidget()
