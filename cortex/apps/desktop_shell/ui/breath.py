"""One line that rises and falls, and a dot that runs along it.

The line shows a whole breath at once, so a person sees what comes next. Only
the dot is drawn again as it moves.
"""

from __future__ import annotations

import math
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QHideEvent, QPainter, QPainterPath, QPaintEvent, QPen, QPixmap, QShowEvent
from PySide6.QtWidgets import QLabel

from cortex.apps.desktop_shell.theme import motion
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.ui.layer import Layer

Way = Literal["up", "level", "down"]

_STROKE: Final = 7
_DOT: Final = 11.0
_ROOM: Final = 16.5
"""Above the highest point and below the lowest, for the dot. The half puts the edges
of the line on whole pixels."""
_FRAME_MS: Final = 16


@dataclass(frozen=True, slots=True)
class Phase:
    way: Way
    seconds: float


@dataclass(frozen=True, slots=True)
class Moment:
    """Where one is in a breath: the phase, how far along it, and how high the line is."""

    phase: int
    along: float
    level: float
    left: float
    """Seconds until the next phase."""


def moment(cycle: Sequence[Phase], seconds: float) -> Moment:
    """Breath follows breath. Heights run from 0 to 1 without a jump."""

    whole = sum(phase.seconds for phase in cycle)
    at = seconds % whole
    begun, ground = 0.0, 0.0
    for index, phase in enumerate(cycle):
        within = at - begun
        if within < phase.seconds or index == len(cycle) - 1:
            share = min(1.0, within / phase.seconds)
            return Moment(
                index, (begun + within) / whole, _height(phase.way, ground, share), phase.seconds - within
            )
        ground = _height(phase.way, ground, 1.0)
        begun += phase.seconds
    raise ValueError("a breath needs at least one phase")


def _height(way: Way, ground: float, share: float) -> float:
    if way == "level":
        return ground
    goal = 1.0 if way == "up" else 0.0
    return ground + (goal - ground) * (1 - math.cos(math.pi * share)) / 2


class Breath(QLabel):
    """``entered`` tells the phase that begins, so that the view can say it in words."""

    entered = Signal(int)

    def __init__(self, cycle: Sequence[Phase], what: str) -> None:
        """``what`` this is, for those who listen."""

        super().__init__()
        # A label with a picture is announced as a picture, a plain widget not at all.
        self.setPixmap(QPixmap(1, 1))
        self.setAccessibleName(what)
        self._cycle = tuple(cycle)
        self._moment = moment(self._cycle, 0)
        self._line = Layer(self, self._draw_line)
        self._began = 0.0
        self._still = False
        self._unseen = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    @property
    def running(self) -> bool:
        return self._timer.isActive()

    def start(self) -> None:
        """Begin with the first phase. With Reduce Motion the dot waits at the end of each."""

        self._still = motion.reduced()
        self._began = time.monotonic()
        self._timer.start(_FRAME_MS)
        self.entered.emit(0)
        self.go_to(0.0)

    def stop(self) -> None:
        self._unseen = False
        self._timer.stop()

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        """Nobody sees it, so nothing runs. The breath goes on."""

        super().hideEvent(event)
        # It can be hidden twice: put into the Dock, and closed from there.
        self._unseen = self._unseen or self.running
        self._timer.stop()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if self._unseen:
            self._unseen = False
            self._timer.start(_FRAME_MS)
            self._tick()

    def go_to(self, seconds: float) -> None:
        """Put the dot where it is after so many seconds."""

        before, self._moment = self._moment, moment(self._cycle, seconds)
        if self._still:
            self._timer.start(max(1, math.ceil(self._moment.left * 1000)))
        self.update(self._around(before))
        self.update(self._around(self._moment))
        if before.phase != self._moment.phase:
            self.entered.emit(self._moment.phase)

    def _tick(self) -> None:
        self.go_to(time.monotonic() - self._began)

    # -- drawing ------------------------------------------------------------

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(720, 220)

    def _point(self, at: Moment) -> QPointF:
        """On the line; when nothing may move, at the end of the phase."""

        along, level = at.along, at.level
        if self._still:
            phase = self._cycle[at.phase]
            whole = sum(part.seconds for part in self._cycle)
            along += at.left / whole
            level = 1.0 if phase.way == "up" else 0.0 if phase.way == "down" else level
        return QPointF(along * self.width(), self._y(level))

    def _y(self, level: float) -> float:
        low, high = self.height() - _ROOM, _ROOM
        return low + (high - low) * level

    def _around(self, at: Moment) -> QRect:
        centre, reach = self._point(at), _DOT + 1
        return QRectF(centre.x() - reach, centre.y() - reach, 2 * reach, 2 * reach).toAlignedRect()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.drawPixmap(0, 0, self._line.picture())
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(palette_of(self).mark)
            painter.drawEllipse(self._point(self._moment), _DOT, _DOT)

    def _draw_line(self, painter: QPainter) -> None:
        palette = palette_of(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(QRectF(0, math.floor(self._y(0)), self.width(), 1), palette.lane)
        painter.strokePath(self._curve(), QPen(
            palette.ink, _STROKE, c=Qt.PenCapStyle.FlatCap, j=Qt.PenJoinStyle.RoundJoin
        ))

    def _curve(self) -> QPainterPath:
        whole = sum(phase.seconds for phase in self._cycle)
        path = QPainterPath(QPointF(0, self._y(0)))
        steps = max(2, self.width() // 4)
        for step in range(1, steps + 1):
            # The very end belongs to this breath, not to the next one.
            at = moment(self._cycle, min(step / steps, 1 - 1e-9) * whole)
            path.lineTo(QPointF(at.along * self.width(), self._y(at.level)))
        return path
