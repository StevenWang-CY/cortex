"""Handing the keyboard on, when a view takes away what has it.

Left alone, Qt gives it to whatever comes next. That may be a button that somebody who
presses Return twice would never have pressed.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme import focus
from cortex.apps.desktop_shell.ui.ask import Ask


def is_by_key(at: QWidget | None) -> bool:
    """Whether somebody has come here with the keyboard, and sees a ring."""

    return at is not None and focus.ring_of(at).around is at


def give_keyboard(to: QWidget, *, by_key: bool) -> None:
    """With a ring for those who had one, also if it has the keyboard already."""

    to = to.focusProxy() or to
    to.clearFocus()
    to.setFocus(Qt.FocusReason.TabFocusReason if by_key else Qt.FocusReason.OtherFocusReason)


def hand_on(gone: QWidget, to: QWidget) -> None:
    """``gone`` is about to go. Whoever is there with the keyboard goes on at ``to``, or at the
    window if that is not there either."""

    window = gone.window()
    at = window.focusWidget()
    if at is None or not (at is gone or gone.isAncestorOf(at)):
        return
    by_key, there = is_by_key(at), to if to.isVisibleTo(window) else window
    give_keyboard(there, by_key=by_key)
    deafen(there)


def deafen(part: QWidget) -> None:
    """For a moment ``part`` hears neither Return nor Space, nor the second half of a double click.

    It has just come under the keyboard or the pointer, or means something else since the last
    press. What is pressed twice was meant for what stood there before.
    """

    if Ask.JUST_NOW:
        _Deaf(part.focusProxy() or part)


class _Deaf(QObject):
    def __init__(self, part: QWidget) -> None:
        super().__init__(part)
        part.installEventFilter(self)
        over = QTimer(self, singleShot=True, interval=round(1000 * Ask.JUST_NOW))
        over.timeout.connect(self.deleteLater)
        over.start()

    @called_by_qt
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() is QEvent.Type.MouseButtonDblClick:
            return True
        return isinstance(event, QKeyEvent) and event.type() is QEvent.Type.KeyPress and event.key() in (
            Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space,
        )


__all__ = ["deafen", "give_keyboard", "hand_on", "is_by_key"]
