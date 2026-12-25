"""Things move along the lines or not at all, and at rest nothing is running."""

from __future__ import annotations

from collections.abc import Callable, MutableMapping
from typing import Final

from PySide6.QtCore import QEasingCurve, QPointF, QSignalBlocker, QVariantAnimation
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell import mac_native
from cortex.apps.desktop_shell.theme.tokens import DRAW_MS, EASE, LEAVE_MS, SETTLE_MS

SLOW_MS: Final = 400
"""Cortex answers at once, mostly before anybody could read that there is a wait. After so long it
has become one, and not before that anything looks different."""


def reduced() -> bool:
    """Whether this person asked macOS for less motion. Read each time: it can change."""

    return mac_native.prefers_reduced_motion()


def _settling() -> QEasingCurve:
    x1, y1, x2, y2 = EASE
    curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
    curve.addCubicBezierSegment(QPointF(x1, y1), QPointF(x2, y2), QPointF(1, 1))
    return curve


_SETTLING: Final = _settling()
_LINEAR: Final = QEasingCurve(QEasingCurve.Type.Linear)


class Slide:
    """A number between two states of a widget, on its way or at rest.

    Told a new goal while moving, it goes there from where it is. A widget that
    nobody can see, and a person who asked for less motion, get the end at once.
    """

    def __init__(self, owner: QWidget, step: Callable[[float], None], at: float = 0.0) -> None:
        self.at = at
        self._owner = owner
        self._step = step
        self._then: Callable[[], None] | None = None
        self._run: QVariantAnimation | None = None

    @property
    def moving(self) -> bool:
        return self._run is not None and self._run.state() is QVariantAnimation.State.Running

    def settle(self, goal: float, then: Callable[[], None] | None = None) -> None:
        """Arrive: quick, and gentle at the end."""

        self._go(goal, SETTLE_MS, _SETTLING, then)

    def leave(self, goal: float, then: Callable[[], None] | None = None) -> None:
        """Faster than arriving, and without a curve."""

        self._go(goal, LEAVE_MS, _LINEAR, then)

    def draw(self, goal: float, then: Callable[[], None] | None = None) -> None:
        """The line of the day drawing itself, at one pace, as its hours went. Nothing else takes this
        long."""

        self._go(goal, DRAW_MS, _LINEAR, then)

    def jump(self, goal: float) -> None:
        """Be there."""

        self._halt()
        self._set(goal)

    def _go(
        self, goal: float, milliseconds: int, curve: QEasingCurve, then: Callable[[], None] | None
    ) -> None:
        self._halt()
        if goal == self.at or not self._owner.isVisible() or reduced():
            self._set(goal)
            if then is not None:
                then()
            return
        if self._run is None:
            self._run = QVariantAnimation(self._owner)
            self._run.valueChanged.connect(self._set)
            self._run.finished.connect(self._arrive)
        self._then = then
        # Qt works out a value after each of these, half in the old way and half in the new one.
        with QSignalBlocker(self._run):
            self._run.setDuration(milliseconds)
            self._run.setEasingCurve(curve)
            self._run.setStartValue(self.at)
            self._run.setEndValue(goal)
        self._run.start()

    def _halt(self) -> None:
        self._then = None
        if self._run is not None:
            self._run.stop()

    def _set(self, value: float) -> None:
        self.at = value
        self._step(value)

    def _arrive(self) -> None:
        then, self._then = self._then, None
        if then is not None:
            then()


class FirstLook:
    """Lets the day's line draw itself once a day, and never again that day.

    Ask only when somebody can see it: whoever asks first has had the first look.
    """

    KEY: Final = "drawn"

    def __init__(self, kept: MutableMapping[str, str]) -> None:
        self._kept = kept

    def at(self, day: str) -> bool:
        first = self._kept.get(self.KEY) != day
        if first:
            self._kept[self.KEY] = day
        return first
