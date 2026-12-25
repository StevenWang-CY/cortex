"""One hour among the quiet hours, for the keyboard and for those who listen."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from PySide6.QtCore import Qt
from PySide6.QtGui import QFocusEvent, QKeyEvent, QPaintEvent

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.ui.pressable import Pressable
from cortex.apps.desktop_shell.views.settings.week import Place, is_quiet

if TYPE_CHECKING:
    from cortex.apps.desktop_shell.views.settings.quiet_hours import QuietHours

HOW: Final = "Arrows go to other hours, Space draws or wipes, Shift goes on."
_WAYS: Final[dict[int, Place]] = {
    Qt.Key.Key_Left: (0, -1), Qt.Key.Key_Right: (0, 1), Qt.Key.Key_Up: (-1, 0), Qt.Key.Key_Down: (1, 0),
}
_PRESSES: Final = {Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter}


class Hour(Pressable):
    """It stands where the keyboard is. The hand draws past it, and there is nothing to see of it."""

    def __init__(self, whole: QuietHours) -> None:
        super().__init__()
        self.setParent(whole)
        self._whole = whole
        self.place: Place = (0, 0)
        self.setCheckable(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setWhatsThis(HOW)
        self.clicked.connect(whole.turn)

    def stand_at(self, place: Place) -> None:
        self.place = place
        self.setGeometry(self._whole.box(place).adjusted(1, 4, -1, -4))
        self.tell()

    def tell(self) -> None:
        """Say again which hour it is, and whether it is quiet."""

        self.setAccessibleName(self._whole.name(self.place))
        self.setChecked(is_quiet(self._whole.week, self.place))

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        """The line under it is all there is to see."""

    @called_by_qt
    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        super().focusInEvent(event)
        self._whole.follow_keyboard(seen=ring_of(self).around is self)

    @called_by_qt
    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        super().focusOutEvent(event)
        if self is self._whole.here:
            self._whole.lift()
            self._whole.follow_keyboard(seen=False)

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        way, key = _WAYS.get(event.key()), event.key()
        if key == Qt.Key.Key_Escape and self._whole.give_up():
            return
        if key in _PRESSES and ring_of(self).around is not self:
            # After a stroke by hand nobody sees that the keyboard is here. Space moves the page.
            event.ignore()
            return
        if way is None:
            super().keyPressEvent(event)
            return
        day, hour = self.place
        drawing = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        self._whole.go((day + way[0], hour + way[1]), drawing=drawing)

    @called_by_qt
    def keyReleaseEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Shift:
            self._whole.lift()
        super().keyReleaseEvent(event)


__all__ = ["HOW", "Hour"]
