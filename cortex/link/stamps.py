"""Time that several machines can agree on.

There are two questions, and they need two answers.

*   **What came after what?** A :class:`Stamp` is a hybrid logical clock reading
    (Kulkarni et al., 2014). It stays close to wall time, so people can read it,
    and it respects cause and effect: a reply is always stamped after what it
    answers, however wrong the clocks are.
*   **What time of day is it?** A pause lasts until three o'clock, a day begins
    at midnight. Only a clock on a wall can say so, and any clock may be wrong.
    :class:`Daytime` holds this Mac's against the relay's.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MAX_APART_MS = 5 * 60_000
"""Two clocks further apart than this do not show the same time."""

LATEST_MS = 4_102_444_800_000
"""The year 2100. A relay that knows of anything later is wrong, and not every date after it can be
written on a page."""

_LAST_MOMENT = 1 << 53
"""No date a clock can show. JSON would not carry it to another language whole."""
_MAX_TICK = 1 << 20


@dataclass(frozen=True, slots=True)
class Instant:
    """Now, on both clocks: what the wall says, and time that counts sleep."""

    wall_ms: int
    steady_ms: int


@dataclass(frozen=True, slots=True, order=True)
class Stamp:
    """One moment. Stamps are totally ordered; the Mac's name breaks ties."""

    wall_ms: int
    tick: int
    mac: str

    def to_json(self) -> list[Any]:
        return [self.wall_ms, self.tick, self.mac]

    @classmethod
    def from_json(cls, value: object) -> Stamp:
        if (
            not isinstance(value, list | tuple)
            or len(value) != 3
            or not isinstance(value[0], int)
            or not isinstance(value[1], int)
            or not isinstance(value[2], str)
            or isinstance(value[0], bool)
            or isinstance(value[1], bool)
            or not 0 <= value[0] < _LAST_MOMENT
            or not 0 <= value[1] < _MAX_TICK
            or not value[2]
        ):
            raise ValueError("malformed stamp")
        return cls(value[0], value[1], value[2])


class HybridClock:
    """Hands out stamps for one Mac and learns from everyone else's.

    A stamp from a Mac whose clock is ahead is learned like any other. To refuse
    it would shut out all that Mac says from then on, its pauses too. To read it
    without learning from it would let it win over every later change. This way
    the order stays right, and only the likeness to wall time is lost for a while.
    """

    __slots__ = ("common", "last", "mac")

    def __init__(self, mac: str, *, last: Stamp | None = None, common: Stamp | None = None) -> None:
        self.mac = mac
        self.last = last or Stamp(0, 0, mac)
        """The latest moment known. Keep it, and pass it back after a restart."""
        self.common = common or Stamp(0, 0, mac)
        """The latest moment in what everybody can read."""

    def stamp(self, wall_ms: int) -> Stamp:
        """Return a stamp later than every stamp made or seen so far."""

        wall, tick = self.last.wall_ms, self.last.tick + 1
        if wall_ms > wall:
            wall, tick = wall_ms, 0
        elif tick == _MAX_TICK:
            wall, tick = wall + 1, 0
        self.last = Stamp(wall, tick, self.mac)
        return self.last

    def witness(self, stamp: Stamp) -> None:
        """Learn from a stamp everybody can see, so that ours come after it."""

        seen = Stamp(stamp.wall_ms, stamp.tick, self.mac)
        self.common = max(self.common, seen)
        self.last = max(self.last, seen)

    def next_to_all(self) -> Stamp:
        """Just after everything that everybody can read, whatever time it is here."""

        return Stamp(self.common.wall_ms, self.common.tick + 1, self.mac)

    def turn_back(self, to: Stamp) -> None:
        """Take back all stamps later than ``to``. Nobody else has seen them."""

        self.last = max(to, self.common)


class Daytime:
    """What time of day it is, by this Mac's clock and by the relay's.

    Either may be wrong, and from here nobody can tell which. So whatever cannot
    be taken back waits until both agree that it is time: a pause ends, or old
    days are thrown away, by whichever clock is behind. And while they are far
    apart nothing is said to the other Macs, because what a Mac says is full of
    times of day.
    """

    __slots__ = ("_asked", "_range")

    def __init__(self) -> None:
        self._asked = 0
        self._range: tuple[int, int] | None = None
        """The relay's time less this Mac's steady time: at least, and at most."""

    def ask(self, now: Instant) -> None:
        """This Mac asks to be let in. The relay's greeting will say what time it is."""

        self._asked = now.steady_ms

    def answer(self, relay_ms: int, now: Instant) -> None:
        """The greeting is here. Written after the question and before now.

        Between the two may lie hours, if the lid was closed meanwhile.
        """

        self._range = relay_ms - now.steady_ms, relay_ms - self._asked

    def apart(self, now: Instant) -> int:
        """How far this Mac's clock is ahead, or behind if negative. Zero if they agree."""

        if self._range is None:
            return 0
        least, most = (offset + now.steady_ms for offset in self._range)
        # No clock keeps time exactly. In a month they may drift by three quarters of an hour.
        allowed = MAX_APART_MS + (now.steady_ms - self._asked) // 1_000
        if now.wall_ms > most + allowed:
            return now.wall_ms - most
        if now.wall_ms < least - allowed:
            return now.wall_ms - least
        return 0

    def known(self) -> bool:
        """Whether the relay's clock has been heard at all."""

        return self._range is not None

    def earliest(self, now: Instant) -> int:
        """The time of day by whichever clock is behind."""

        if self._range is None:
            return now.wall_ms
        return min(now.wall_ms, self._range[0] + now.steady_ms)

    def there(self, now: Instant) -> int:
        """The time of day by the relay's clock, which is the same one for all Macs. Until it has
        been heard, it is that of this Mac."""

        return now.wall_ms if self._range is None else self._range[0] + now.steady_ms

    def latest(self, now: Instant) -> int:
        """The time of day by whichever clock is ahead."""

        if self._range is None:
            return now.wall_ms
        return max(now.wall_ms, self._range[1] + now.steady_ms)


__all__ = ["LATEST_MS", "MAX_APART_MS", "Daytime", "HybridClock", "Instant", "Stamp"]
