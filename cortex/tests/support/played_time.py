"""Time that a test lets pass without waiting for it, in a real event loop.

Whenever nobody has anything to do, the clock jumps to the next timer. Every such jump is a
moment at which a Mac would have had to wake up, so they are written down. Threads and
connections are real: as long as somebody works in a thread, or something is on its way from
one end of a connection to the other, no time passes.
"""

from __future__ import annotations

import asyncio
import selectors
import threading
from collections.abc import Callable, Coroutine
from datetime import datetime
from typing import Any, TypeVar

from cortex.application.clock import FakeClock
from cortex.services.keeping.local_time import this_mac

T = TypeVar("T")

_A_MOMENT = 0.001
"""Real seconds for whatever nobody can know of here, a new connection for instance."""
_ON_ITS_WAY = 0.2
"""The same for what was written and not read yet. It is there long before, also on a Mac that has
much to do. Only what goes to somebody outside of this loop is never read here."""
_FOR_EVER = 300.0
"""Real seconds. A story that hangs ends then. What takes 5 here took 45 on an Intel Mac of GitHub's."""


class PlayedTime:
    """``clock`` goes with the clock of the event loop. It is nine in the morning, wherever this Mac is,
    so a story of some hours ends on the day on which it began."""

    def __init__(self) -> None:
        nine = datetime(2030, 3, 18, 9, tzinfo=this_mac().zone)
        self.clock = FakeClock(
            wall_unix_ms=round(nine.timestamp() * 1000), mono_ns=1_000_000 * 1_000_000_000
        )
        self.woke: list[float] = []
        """When the Mac would have woken up, in seconds on that clock."""

    def __call__(self) -> float:
        return self.clock.mono_ns / 1_000_000_000

    async def passes(self, seconds: float) -> list[float]:
        """Let it pass. Returns when somebody woke the Mac up meanwhile."""

        before, end = len(self.woke), self() + seconds
        await asyncio.sleep(seconds)
        return [at for at in self.woke[before:] if at < end - 1e-6]

    def jump(self, seconds: float) -> None:
        self.clock.advance(
            wall_ms=round(seconds * 1000), monotonic_ns=round(seconds * 1_000_000_000)
        )
        self.woke.append(self())


class _Loop(asyncio.SelectorEventLoop):
    def __init__(self, time: PlayedTime) -> None:
        super().__init__(_Selector(self))
        self.played = time
        self.at_work = 0
        """So many are at work in a thread."""
        self.on_its_way = 0
        """Bytes that were written to a connection here and that nobody here has read yet."""

    def time(self) -> float:
        return self.played()

    def run_in_executor(self, executor: Any, func: Any, *args: Any) -> Any:  # type: ignore[override]
        self.at_work += 1
        future = super().run_in_executor(executor, func, *args)
        future.add_done_callback(lambda _: setattr(self, "at_work", self.at_work - 1))
        return future

    def _make_socket_transport(self, sock: Any, protocol: Any, *args: Any, **named: Any) -> Any:
        """Count what goes in at one end of a connection and comes out at the other."""

        transport = super()._make_socket_transport(sock, protocol, *args, **named)  # type: ignore[misc]
        write, hear = transport.write, protocol.data_received

        def writes(data: Any) -> None:
            self.on_its_way += len(data)
            write(data)

        def hears(data: bytes) -> None:
            self.on_its_way -= len(data)
            hear(data)

        transport.write, protocol.data_received = writes, hears
        return transport


class _Selector(selectors.DefaultSelector):
    def __init__(self, loop: _Loop) -> None:
        super().__init__()
        self._loop = loop

    def select(self, timeout: float | None = None) -> list[tuple[selectors.SelectorKey, int]]:
        if timeout is not None and timeout <= 0:
            return super().select(0)
        if self._loop.at_work or timeout is None:
            return super().select(0.05)
        ready = super().select(_ON_ITS_WAY if self._loop.on_its_way > 0 else _A_MOMENT)
        if not ready:
            self._loop.on_its_way = 0
            self._loop.played.jump(timeout)
        return ready


def in_played_time(story: Callable[[PlayedTime], Coroutine[Any, Any, T]]) -> T:
    """Run it from beginning to end."""

    time = PlayedTime()

    async def told() -> T:
        this, loop = asyncio.current_task(), asyncio.get_running_loop()
        assert this is not None
        too_long = threading.Timer(_FOR_EVER, lambda: loop.call_soon_threadsafe(this.cancel))
        too_long.start()
        try:
            return await story(time)
        finally:
            too_long.cancel()

    with asyncio.Runner(loop_factory=lambda: _Loop(time)) as runner:
        return runner.run(told())


__all__ = ["PlayedTime", "in_played_time"]
