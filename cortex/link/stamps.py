"""Time that several machines can agree on.

A :class:`Stamp` is a hybrid logical clock reading (Kulkarni et al., 2014). It
stays close to wall time, so people can read it, and it respects cause and
effect, so a reply is always stamped after what it answers even when the
replying Mac's clock is behind.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MAX_AHEAD_MS = 5 * 60_000
"""How far ahead of this Mac's own clock another Mac's stamp may be.

Without a bound, one Mac with its calendar set to next year would win every
later comparison for a year. Such a stamp is refused at the door instead.
"""

_MAX_TICK = 1 << 20


class ClockTooFarAhead(ValueError):
    """A stamp from the future. The Mac that made it needs its clock set."""

    def __init__(self, stamp: Stamp, wall_ms: int) -> None:
        self.ahead_ms = stamp.wall_ms - wall_ms
        super().__init__(f"stamp from {stamp.mac} is {self.ahead_ms} ms ahead")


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
            or value[0] < 0
            or not 0 <= value[1] < _MAX_TICK
            or not value[2]
        ):
            raise ValueError("malformed stamp")
        return cls(value[0], value[1], value[2])


class HybridClock:
    """Hands out stamps for one Mac and learns from everyone else's."""

    __slots__ = ("_last_tick", "_last_wall", "mac")

    def __init__(self, mac: str, *, last: Stamp | None = None) -> None:
        self.mac = mac
        self._last_wall = last.wall_ms if last else 0
        self._last_tick = last.tick if last else 0

    @property
    def last(self) -> Stamp:
        """The latest moment known. Keep it, and pass it back after a restart."""

        return Stamp(self._last_wall, self._last_tick, self.mac)

    def stamp(self, wall_ms: int) -> Stamp:
        """Return a stamp later than every stamp made or seen so far."""

        if wall_ms > self._last_wall:
            self._last_wall, self._last_tick = wall_ms, 0
        else:
            self._advance()
        return self.last

    def witness(self, stamp: Stamp, wall_ms: int) -> None:
        """Learn from another Mac's stamp, so that ours come after it."""

        if stamp.wall_ms > wall_ms + MAX_AHEAD_MS:
            raise ClockTooFarAhead(stamp, wall_ms)
        if (stamp.wall_ms, stamp.tick) > (self._last_wall, self._last_tick):
            self._last_wall, self._last_tick = stamp.wall_ms, stamp.tick

    def _advance(self) -> None:
        self._last_tick += 1
        if self._last_tick >= _MAX_TICK:
            self._last_wall, self._last_tick = self._last_wall + 1, 0
