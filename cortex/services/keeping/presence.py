"""Whether somebody is at this Mac, and with what.

macOS counts the time since the last key or movement, but not that for which the Mac
slept in between. A laptop that wakes by itself in a bag then looks as if somebody had
touched it a moment ago. One clock goes on during sleep and another does not. Between
them they tell how long it slept, and that is added here, once for everybody who asks.
"""

from __future__ import annotations

from dataclasses import dataclass

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.libs.ports.mac import Mac
from cortex.libs.utils.this_mac import ThisMac

SECOND = 1_000_000_000
THE_SAME = 0.5
"""Seconds. Two looks have seen the same touch if they find it closer together."""


@dataclass(frozen=True, slots=True)
class _Nap:
    """This Mac was found to have slept."""

    noticed: float
    """When, in seconds that do not count sleep."""
    slept: float
    """For how long altogether until then."""


class Presence:
    """Asks the Mac, each time anew. It has no loop, and nothing here is kept."""

    def __init__(self, clock: Clock = SYSTEM_CLOCK, mac: Mac | None = None) -> None:
        self._clock = clock
        self._mac = mac or ThisMac()
        # What was slept before this process began, nobody here knows.
        self._naps = [_Nap(*self._time())]

    def idle(self) -> float | None:
        """Seconds since somebody touched this Mac, or ``None`` if nobody can be there or
        nobody can tell."""

        awake, slept = self._time()
        if slept - self._naps[-1].slept > 1.0:
            self._naps.append(_Nap(awake, slept))
        since = self._mac.since_input() if self._mac.in_use() else None
        if since is None:
            return None
        # The first nap in the list is the last one before the touch. A touch on waking
        # may count as one before the sleep, until the next one a moment later.
        while len(self._naps) > 1 and self._naps[1].noticed <= awake - since:
            del self._naps[0]
        return since + slept - self._naps[0].slept

    def since_hands(self) -> float | None:
        """Seconds since the last key, click or turn of the wheel, however long it slept."""

        idle, hands = self.idle(), self._mac.since_hands()
        # Nobody has touched a key since anybody touched anything.
        return None if idle is None or hands is None else max(idle, hands)

    def in_front(self) -> str:
        """The program that has the keyboard, as macOS names it. Empty if nobody can tell."""

        return self._mac.in_front()

    def _time(self) -> tuple[float, float]:
        awake = self._clock.monotonic_ns()
        return awake / SECOND, (self._clock.continuous_ns() - awake) / SECOND


__all__ = ["THE_SAME", "Presence"]
