"""The quiet hours, drawn: a line for each day, and a stroke where Cortex says nothing."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QPointF, Qt, Signal
from PySide6.QtGui import QHideEvent, QMouseEvent, QResizeEvent

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.ui.page import bring_into_view
from cortex.apps.desktop_shell.views.settings.hour import Hour
from cortex.apps.desktop_shell.views.settings.week import (
    DAYS,
    HOURS,
    Place,
    Week,
    drawn,
    is_quiet,
)
from cortex.apps.desktop_shell.views.settings.week_lines import ROW, WeekLines
from cortex.services.presentation.words import Calendar


class QuietHours(WeekLines):
    """Press on a line and draw. Beginning on a stroke wipes instead.

    With the keyboard it is one stop: arrows go from hour to hour, Space draws one or wipes
    it, and Shift with the arrows goes on with that. Above the lines stands which hours the
    pointer or the keyboard is at. ``changed`` tells the whole week, once a stroke is finished.
    Until then Escape takes it back.
    """

    changed = Signal(object)
    by_keyboard = Signal(bool)
    """Somebody is here with the keyboard, and sees a ring."""

    def __init__(self, week: Week, *, calendar: Callable[[], Calendar]) -> None:
        super().__init__("Quiet hours", week, calendar)
        self._pen: bool | None = None
        """What the hand draws: quiet, or its end. ``None`` while it draws nothing."""
        self._before: Week | None = None
        """How the week was before a stroke that is not finished yet."""
        self._last = QPointF()
        self._under: Place | None = None
        self._by_key = False
        self._hours = Hour(self), Hour(self)
        self.here = self._hours[0]
        """The hour where the keyboard is, or was last."""
        self.here.stand_at((0, 9))
        self._hours[1].hide()
        self.setMouseTracking(True)

    @property
    def pale(self) -> Place | None:
        return self._under if self._pen is None else None

    @property
    def pointed_at(self) -> Place | None:
        return self._under or (self.here.place if self._by_key else None)

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.here.stand_at(self.here.place)

    # -- a stroke, from its beginning to its end ----------------------------

    def show_week(self, week: Week) -> None:
        """How it is now. Whoever is drawing at this moment goes on."""

        if self._before is None:
            self._take(week)

    def _take(self, week: Week) -> None:
        if week != self._week:
            self._week = week
            self.here.tell()
            self.update()

    def finish(self) -> None:
        """The stroke counts."""

        if self._before is not None:
            self._pen = self._before = None
            self.update()
            self.changed.emit(self._week)

    def give_up(self) -> bool:
        """The stroke does not count. Says whether there was one."""

        before, self._pen, self._before = self._before, None, None
        if before is None:
            return False
        self._take(before)
        self.update()
        return True

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        """Nobody can finish it any more."""

        self.give_up()
        super().hideEvent(event)

    # -- with the hand ------------------------------------------------------

    @called_by_qt
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        place = self.at(event.position())
        if event.button() is not Qt.MouseButton.LeftButton or place is None:
            super().mousePressEvent(event)
            return
        self.finish()
        self._pen, self._before = not is_quiet(self._week, place), self._week
        self._last = event.position()
        ring_of(self).leave()
        self.follow_keyboard(seen=False)
        self.here.stand_at(place)
        self.here.setFocus(Qt.FocusReason.MouseFocusReason)
        self._draw_to(event.position())

    @called_by_qt
    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._pen is not None and not event.buttons() & Qt.MouseButton.LeftButton:
            # The hand was lifted where nobody could tell.
            self.finish()
        if self._pen is None:
            self._look_at(self.at(event.position()))
        else:
            self._draw_to(event.position())

    @called_by_qt
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._pen is not None and event.button() is Qt.MouseButton.LeftButton:
            self.finish()

    @called_by_qt
    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        super().leaveEvent(event)
        self._look_at(None)

    def _draw_to(self, point: QPointF) -> None:
        """From the last point to this one. A quick hand skips whole days between two events."""

        way = point - self._last
        steps = 1 + int(2 * max(abs(way.x()) / self.room * HOURS, abs(way.y()) / ROW))
        places = {self.at(self._last + way * step / steps) for step in range(steps + 1)}
        self._last = point
        self._look_at(self.at(point))
        self._take(drawn(self._week, [place for place in places if place], bool(self._pen)))

    def _look_at(self, place: Place | None) -> None:
        """Where the pointer is. While the keyboard is used it is nowhere, though it may lie here."""

        if place != self._under:
            self._under = place
            self.setCursor(Qt.CursorShape.ArrowCursor if place is None else Qt.CursorShape.PointingHandCursor)
            self.update()

    # -- with the keyboard --------------------------------------------------

    def turn(self) -> None:
        """Draw the hour where the keyboard is, or wipe it."""

        if self._pen is not None:
            return
        place = self.here.place
        self._look_at(None)
        if self._before is None:
            self._before = self._week
        self._take(drawn(self._week, [place], not is_quiet(self._week, place)))
        self.finish()

    def go(self, place: Place, *, drawing: bool = False) -> None:
        """Move the keyboard to another hour, if there is one. ``drawing``: it will be as this one is."""

        day, hour = place
        if self._pen is not None or not (0 <= day < len(DAYS) and 0 <= hour < HOURS):
            return
        self._look_at(None)
        if drawing:
            before = self._week
            self._take(drawn(before, [place], is_quiet(before, self.here.place)))
            if self._before is None and self._week != before:
                self._before = before
        else:
            self.finish()
        # They take turns, because only another one that gets the keyboard is read out.
        left = self.here
        self.here = next(one for one in self._hours if one is not left)
        self.here.stand_at(place)
        self.here.show()
        self.here.setFocus(Qt.FocusReason.TabFocusReason)
        left.hide()

    def lift(self) -> None:
        """The keyboard is done with what it has drawn. A hand that draws goes on."""

        if self._pen is None:
            self.finish()

    def follow_keyboard(self, *, seen: bool) -> None:
        """``seen``: there is a ring around the hour where it is. Then all of the week is to be
        seen as well, with the hours above it."""

        if seen is not self._by_key:
            self._by_key = seen
            self.by_keyboard.emit(seen)
        self.update()
        if seen:
            bring_into_view(self)

    def name(self, place: Place) -> str:
        """For those who listen."""

        day, hour = place
        quiet = ", quiet" if is_quiet(self._week, place) else ""
        return f"{DAYS[day].capitalize()}, {self.from_to(hour, hour + 1)}{quiet}"


__all__ = ["QuietHours"]
