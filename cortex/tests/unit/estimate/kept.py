"""Rows in memory, and an estimate on a clock that the test turns."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from cortex.application.clock import FakeClock
from cortex.services.estimate import Estimate

NINE = 1_800_000_000_000 // 86_400_000 * 86_400_000 + 9 * 3_600_000
"""Nine in the morning, UTC."""


class Kept:
    """What a store keeps, without a disk."""

    def __init__(self) -> None:
        self.by_five: dict[int, tuple[int, bool]] = {}
        self.rows: list[tuple[int, int, int, str]] = []
        self.hard_rows: list[tuple[int, int, str, int]] = []
        self.words: list[tuple[int, int, str, int]] = []
        self.still: tuple[list, list] = ([], [])
        self.writes = 0

    async def load(self):
        return self.still

    def keep(self, fives, pieces, hard) -> None:
        self.writes += 1
        self.by_five.update({at: (percent, aside) for at, percent, aside in fives})
        self.rows += [row[:4] for row in pieces if not row[4]]
        self.hard_rows += [row[:4] for row in hard if not row[4]]
        self.still = [row for row in pieces if row[4]], [row for row in hard if row[4]]

    def say(self, row) -> None:
        self.unsay(*row[:3])
        self.words.append(row)

    def unsay(self, *name) -> None:
        self.words = [row for row in self.words if row[:3] != name]

    def fives(self, start_ms, end_ms):
        return [
            (at, *value) for at, value in sorted(self.by_five.items())
            if at < end_ms and at + 300_000 > start_ms
        ]

    def pieces(self, start_ms, end_ms):
        return [row[:3] for row in _reach(self.rows, start_ms, end_ms)]

    def hard(self, start_ms, end_ms):
        return _reach(self.hard_rows, start_ms, end_ms)

    def said(self, start_ms, end_ms):
        return _reach(self.words, start_ms, end_ms)

    async def erase(self, start_ms, end_ms) -> None:
        for at, *_ in self.fives(start_ms, end_ms):
            del self.by_five[at]
        for name in ("rows", "hard_rows", "words"):
            gone = _reach(getattr(self, name), start_ms, end_ms)
            setattr(self, name, [row for row in getattr(self, name) if row not in gone])
        self.still = tuple(
            [row for row in rows if row not in _reach(rows, start_ms, end_ms)] for rows in self.still
        )

    @asynccontextmanager
    async def erased(self) -> AsyncIterator[None]:
        yield
        await self.erase(0, 1 << 60)

    async def written(self) -> None:
        pass


def _reach(rows, start_ms, end_ms):
    return [row for row in rows if row[0] < end_ms and row[1] > start_ms]


class Desk:
    """Somebody at a Mac, one second after the other."""

    def __init__(self, wall_ms: int = NINE, rows: Kept | None = None) -> None:
        self.clock = FakeClock(wall_unix_ms=wall_ms, mono_ns=5_000_000_000_000)
        self.rows = Kept() if rows is None else rows
        self.estimate = Estimate(self.rows, self.clock, digest)

    @property
    def wall_ms(self) -> int:
        return self.clock.unix_ms()

    @property
    def seconds(self) -> float:
        return self.clock.continuous_ns() / 1_000_000_000

    def pass_by(self, seconds: float) -> None:
        self.clock.advance(wall_ms=round(seconds * 1000), monotonic_ns=round(seconds * 1e9))

    def work(self, seconds: int, every: int = 10) -> None:
        """Be there, and touch something every few seconds."""

        for _ in range(seconds // every):
            self.pass_by(every)
            self.estimate.here()

    def at(
        self, thing: str | None, seconds: int = 0, role: str = "work", *,
        reading: bool = False, every: int = 10,
    ) -> None:
        self.estimate.turn(thing, role, reading=reading)
        self.estimate.here()
        self.work(seconds, every)


def digest(name: str) -> str:
    return f"#{name}"
