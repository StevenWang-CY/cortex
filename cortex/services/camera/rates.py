"""A second reading that bears out the first.

Of all readings that are sure nearly all are right. But of somebody who can hardly be read
few are sure, and among those the wrong ones weigh more. What helps is another one, from
other seconds, that says about the same.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from cortex.services.camera.answers import Nothing, Value

ABOUT_THE_SAME = 15.0
"""Beats a minute. The heart of somebody who sits changes by less from one look to another."""
OFTEN = 1 / 3
"""Of the readings while somebody breathes along so many have to be sure. Where there is no
pulse to be seen one in thirty is, and in a few minutes two of these may agree."""


def borne_out(said: Value | Nothing, earlier: Iterable[float]) -> bool:
    """Whether one of these earlier rates is about the same as this one."""

    return isinstance(said, Value) and any(
        abs(rate - said.value) <= ABOUT_THE_SAME for rate in earlier
    )


@dataclass(frozen=True, slots=True)
class _Reading:
    begin: float
    end: float
    value: Value

    def apart(self, other: _Reading) -> bool:
        """Whether they have looked at different seconds."""

        return self.begin >= other.end or self.end <= other.begin


class Rates:
    """The readings while somebody breathes along, in the order in which they come."""

    def __init__(self) -> None:
        self._all = 0
        self._sure: list[_Reading] = []

    def add(self, begin: float, end: float, said: Value | Nothing) -> None:
        self._all += 1
        if isinstance(said, Value):
            self._sure.append(_Reading(begin, end, said))

    @property
    def last(self) -> Value | None:
        """The last one that can be told while it goes on."""

        _, after = self.before_and_after()
        return after if isinstance(after, Value) else None

    def before_and_after(self) -> tuple[Value | Nothing, Value | Nothing]:
        """The first and the last that another bears out. They have no second in common, for
        whoever bears out the first is borne out by it."""

        good = [reading for reading in self._sure if self._borne_out(reading)]
        if not good or len(self._sure) < OFTEN * self._all:
            return Nothing("not sure"), Nothing("not sure")
        return good[0].value, good[-1].value

    def _borne_out(self, reading: _Reading) -> bool:
        others = (other.value.value for other in self._sure if other.apart(reading))
        return borne_out(reading.value, others)
