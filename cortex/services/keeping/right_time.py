"""Whether the clock on the wall can be believed, for whoever erases something because of its age.

After a repair or an empty battery it may be months ahead for an hour, and so it is when somebody
tries something with the date. Whatever goes in that hour is gone for good. So a clock that is far
ahead of when it was believed last is not believed, until it has stood there for a day, or until
Cortex is started again on another day.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from cortex.application.clock import Clock
from cortex.libs.ports.store import Store
from cortex.services.keeping.record import Record

_HOUR_MS = 3_600_000
_DAY_MS = 24 * _HOUR_MS
FAR_MS = 2 * _DAY_MS
APART_MS = 30 * _DAY_MS
"""Two starts that are farther apart say nothing about each other: it may have been set in between.
What goes too early after two that are nearer goes a month too early at most, and without them
nothing would ever go from a Mac on which Cortex runs for an hour a week."""


class RightTime:
    """Ask it every hour or so. Whoever has never asked before waits for a day."""

    def __init__(self, store: Store, clock: Clock) -> None:
        self._record = Record(store, "clock", lambda: self._kept)
        self._clock = clock
        self._kept: dict[str, Any] = {}
        """When it was believed last, and since when it is not. Unix milliseconds."""
        self._found: tuple[int, int] | None = None
        """When it was found far ahead here: what it said, and what one said that nobody can set."""

    async def is_believed(self) -> bool:
        self._kept = self._kept or await self._record.read()
        now, steady = self._clock.unix_ms(), self._clock.continuous_ns() // 1_000_000
        near = now - self._kept.get("believed", 0) <= FAR_MS
        if near or self._has_stood(now, steady):
            self._kept, self._found = {"believed": now}, None
            await self._record.write()
            return True
        if self._found is None:
            self._kept, self._found = {**self._kept, "doubted": now}, (now, steady)
            await self._record.write()
        return False

    def _has_stood(self, now: int, steady: int) -> bool:
        if self._found is None:
            apart = now - self._kept.get("doubted", 0)
            return 0 < apart <= APART_MS and _day(now) != _day(now - apart)
        at, then = self._found
        if abs((now - at) - (steady - then)) > _HOUR_MS:
            # Somebody has set it once more.
            self._found = None
            return False
        return steady - then >= _DAY_MS


def _day(unix_ms: int) -> date:
    return datetime.fromtimestamp(unix_ms / 1000).date()


__all__ = ["APART_MS", "FAR_MS", "RightTime"]
