"""What had to be cut, in full under the pointer."""

from __future__ import annotations

from functools import cache
from html import escape

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QHelpEvent
from PySide6.QtWidgets import QToolTip, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt


def show_whole(part: QWidget, whole: str, *, cut: bool) -> None:
    """Have the pointer show ``whole`` on ``part`` if there was no room for all of it.

    The part keeps the plain words, for macOS reads them out to those who listen.
    """

    if cut:
        part.installEventFilter(_pointer())
    part.setToolTip(whole if cut else "")


def formatted(words: str) -> str:
    """Titles come from web pages, and Qt would obey a "<b>" in one of them. So it is given a
    page of our own making, which it also breaks into lines."""

    return f"<span>{escape(words)}</span>"


class _Pointer(QObject):
    """Has rested on a part for a moment."""

    @called_by_qt
    def eventFilter(self, part: QObject, event: QEvent) -> bool:  # noqa: N802
        if (
            isinstance(event, QHelpEvent) and event.type() is QEvent.Type.ToolTip
            and isinstance(part, QWidget) and part.toolTip()
        ):
            QToolTip.showText(event.globalPos(), formatted(part.toolTip()), part)
            return True
        return False


@cache
def _pointer() -> _Pointer:
    """One for all parts. The first of them comes from the thread that draws."""

    return _Pointer()
