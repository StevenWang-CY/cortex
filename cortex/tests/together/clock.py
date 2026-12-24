"""Time that goes on as ever while somebody presses something, and jumps while nothing happens."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime
from math import inf
from typing import Any

from cortex.application.clock import FakeClock

SECOND = 1_000_000_000


class Running(FakeClock):
    """Begins at a moment, goes on like a real clock, and can jump ahead."""

    def __init__(self, begins: datetime) -> None:
        super().__init__(wall_unix_ms=round(begins.timestamp() * 1000), mono_ns=1_000_000 * SECOND)
        self._begun = time.monotonic_ns()

    def unix_ms(self) -> int:
        return super().unix_ms() + self._gone_by() // 1_000_000

    def monotonic_ns(self) -> int:
        return super().monotonic_ns() + self._gone_by()

    def continuous_ns(self) -> int:
        return super().continuous_ns() + self._gone_by()

    def jump(self, seconds: float) -> None:
        self.advance(wall_ms=round(seconds * 1000), monotonic_ns=round(seconds * SECOND))

    def ahead_ms(self) -> int:
        """So much it is ahead of the clock of the computer, which all other programs go by."""

        return self.unix_ms() - time.time_ns() // 1_000_000

    def _gone_by(self) -> int:
        return time.monotonic_ns() - self._begun


class Loop(asyncio.SelectorEventLoop):
    """The one of the daemon. Its timers go by that clock."""

    def __init__(self, clock: Running) -> None:
        super().__init__()
        self._goes_by = clock
        self.at_work = 0
        """So many are at work in a thread."""

    def time(self) -> float:
        return self._goes_by.monotonic_ns() / SECOND

    def run_in_executor(self, executor: Any, func: Any, *args: Any) -> Any:  # type: ignore[override]
        self.at_work += 1
        future = super().run_in_executor(executor, func, *args)
        future.add_done_callback(lambda _: setattr(self, "at_work", self.at_work - 1))
        return future

    def next_timer(self) -> float:
        """When somebody has something to do again, on the clock of this loop."""

        timers = self._scheduled  # type: ignore[attr-defined]
        return min((timer.when() for timer in timers if not timer.cancelled()), default=inf)


__all__ = ["Loop", "Running"]
