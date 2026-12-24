"""What is kept of all this, and what whoever keeps it has to do."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Protocol

FiveRow = tuple[int, int, bool]
"""From when, how undivided in hundredths, and whether most of it was an aside. If that is all that
is known of it, the number is 1, and nobody asks for it."""
PieceRow = tuple[int, int, int, str, int, str]
"""From, until, how many seconds of it are known, and a digest of the thing. If it still goes
on: until when they may come back to it, and a digest of the work that tools belong to."""
HardRow = tuple[int, int, str, int, bool]
"""From, until, the kind of fact, its number, still open."""
SaidRow = tuple[int, int, str, int]
"""From, until, what the person said, and when."""


class Rows(Protocol):
    """At hand at once, and on the disk a moment later.

    Times are Unix milliseconds. Whoever asks for a time gets each row that reaches into it.
    """

    async def load(self) -> tuple[Sequence[PieceRow], Sequence[HardRow]]:
        """Take up what is on the disk. Returns what was still open there, in order."""

    def keep(
        self, fives: Iterable[FiveRow], pieces: Iterable[PieceRow], hard: Iterable[HardRow]
    ) -> None:
        """Take this to be written in one transaction, and do not wait for it.

        Five minutes that are there already are replaced, and so is everything that was
        open. What is open is not told to anybody.
        """

    def say(self, row: SaidRow) -> None: ...
    def unsay(self, start_ms: int, end_ms: int, answer: str) -> None: ...

    def fives(self, start_ms: int, end_ms: int) -> Iterable[FiveRow]: ...
    def pieces(self, start_ms: int, end_ms: int) -> Iterable[tuple[int, int, int]]: ...
    def hard(self, start_ms: int, end_ms: int) -> Iterable[tuple[int, int, str, int]]: ...
    def said(self, start_ms: int, end_ms: int) -> Iterable[SaidRow]: ...

    async def erase(self, start_ms: int, end_ms: int) -> None:
        """Returns once nothing of it is left in the file."""

    def erased(self) -> AbstractAsyncContextManager[None]:
        """While somebody else erases every row: write nothing, and then have nothing."""

    async def written(self) -> None:
        """Returns once everything is written, or could not be."""
