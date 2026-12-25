"""The line of the example day, under the words of every stop."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Final

from PySide6.QtCore import QRect, QSize
from PySide6.QtGui import QPainter, QPaintEvent, QPixmap, QShowEvent

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import GUTTER
from cortex.apps.desktop_shell.theme.motion import FirstLook, Slide
from cortex.apps.desktop_shell.theme.palette import ground_of, palette_of
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.timetable import Timetable, height_of
from cortex.apps.desktop_shell.ui.typeset import typeset
from cortex.apps.desktop_shell.views.setup.example import LINE, Shown, example, nothing_yet
from cortex.libs.design.timetable import BEFORE, Drawing, Frame
from cortex.services.presentation.words import Calendar

_LABEL: Final = face("label")


class ExampleLine(Timetable):
    """What is new at a stop draws itself along the line. Going back takes it away at once.

    The hours begin where the words of the page do, and before them stand the names of the Macs,
    under those of the stops. Here one Mac alone has its name, too: whoever sees such a line for the
    first time cannot know what it is.
    """

    HEIGHT: Final = height_of("page", 2)
    """It has room for the second Mac from the beginning, so that nothing has to move when it comes."""
    LEAST: Final = 700
    """In a narrower window the words on it have no room beside one another."""

    def __init__(self, begin: int, first: FirstLook, calendar: Callable[[], Calendar]) -> None:
        """``begin`` is where the words of the page do. ``first`` says whether the line draws itself
        when it comes into sight."""

        super().__init__(nothing_yet().table, "page", margin=GUTTER)
        self._begin, self._first, self._calendar = begin, first, calendar
        self._stop, self._shown = LINE, nothing_yet()
        self._before: QPixmap | None = None
        """What was to be seen before, and still is where the new has not come yet."""
        self._comes = Slide(self, lambda _: self.update(), at=1.0)

    def show_at(self, stop: int) -> None:
        goes_on, self._stop = stop > self._stop, stop
        self._tell(example(stop, self._hour), draws=goes_on)

    def _hour(self, hour: int) -> str:
        return self._calendar().of_day(hour)

    def _tell(self, shown: Shown, *, draws: bool) -> None:
        draws = draws and self.isVisible()
        self._comes.jump(0.0 if draws else 1.0)
        self._before = QPixmap(self._layer.picture()) if draws else None
        self._shown = shown
        self.set_table(shown.table)
        if draws:
            self._comes.draw(1.0, then=self._be_there)

    def _be_there(self) -> None:
        self._before = None
        self.update()

    @called_by_qt
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if self._first.at("an example"):
            shown = self._shown
            self._tell(nothing_yet(self._hour), draws=False)
            self._tell(shown, draws=True)

    # -- layout -------------------------------------------------------------

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.LEAST, self.HEIGHT)

    def drawing(self) -> Drawing:
        return replace(super().drawing(), begin=self._begin, room=self._begin - GUTTER - BEFORE)

    def _frame(self) -> Frame:
        return replace(super()._frame(), left=self._begin, names=())

    # -- drawing ------------------------------------------------------------

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        before, now = self._before, self._layer.picture()
        if before is None or before.size() != now.size():
            super().paintEvent(event)
            return
        front, whole = round(self._begin + (self.width() - self._begin) * self._comes.at), self.rect()
        with QPainter(self) as painter:
            for picture, part in (
                (now, QRect(0, 0, front, whole.height())), (before, whole.adjusted(front, 0, 0, 0)),
            ):
                painter.setClipRect(part)
                painter.drawPixmap(0, 0, picture)

    def _draw(self, painter: QPainter, shown: float) -> None:
        super()._draw(painter, shown)
        (left, right), table, ink = self.drawing().hours, self._table, palette_of(self).ink_2
        for said in self._shown.says:
            words = typeset(said.words, _LABEL)
            x = left + (said.at - table.start) / (table.end - table.start) * (right - left)
            x = min(x - words.width / 2 if said.middle else x, right - words.width)
            y = self._look.head + said.below - _LABEL.baseline
            words.draw(painter, round(x), y, ink, halo=ground_of(self))


__all__ = ["ExampleLine"]
