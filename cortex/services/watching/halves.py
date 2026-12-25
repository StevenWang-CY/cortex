"""What was measured in the half hour before some moment, as a few numbers.

They come from the rows that are kept for each five minutes, whenever somebody asks: when an answer
of theirs is learned, and when it is to be guessed how it is now. So both are made alike, an answer
from last month has the numbers of last month, and what is erased is not learned from any more.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from statistics import fmean, median
from typing import Protocol

from cortex.services.presentation.words import Calendar
from cortex.storage.seen_store import SeenRow

HALF_HOUR_MS = 30 * 60_000
FIVE_MS = 5 * 60_000
LEAST = 3
"""So many of the six five minutes have to be known, or it was no half hour of work."""
A_BREAK = 2
"""So many five minutes without anything known in between, and before that they had a break."""

Numbers = dict[str, float]
"""By name. What was not measured is not in it."""


class Estimated(Protocol):
    """The rows of the estimate."""

    def fives(self, start_ms: int, end_ms: int) -> Sequence[tuple[int, int, bool]]: ...
    def hard(self, start_ms: int, end_ms: int) -> Sequence[tuple[int, int, str, int]]: ...


class Seen(Protocol):
    def between(self, start_ms: int, end_ms: int) -> Sequence[SeenRow]: ...


class Halves:
    def __init__(self, estimated: Estimated, seen: Seen, calendar: Callable[[], Calendar]) -> None:
        self._estimated = estimated
        self._seen = seen
        self._calendar = calendar

    def before(self, moment: int) -> Numbers | None:
        """The half hour that ended then, or ``None`` if they hardly worked in it."""

        start = moment - HALF_HOUR_MS
        fives = [five for five in self._estimated.fives(start, moment) if five[0] >= start - FIVE_MS]
        seen = self._seen.between(start - FIVE_MS + 1, moment)
        if max(len(fives), sum(row.there >= 20 for row in seen)) < LEAST:
            return None
        found: Numbers = {"hour": self._hour(moment), "worked": self._worked(moment)}
        work = [percent for _, percent, aside in fives if not aside]
        if work:
            found["undivided"] = fmean(work) / 100
        found["stuck"] = float(bool(self._estimated.hard(start, moment)))
        for name, values, unit in (
            ("away", _known(100 - row.at_screen for row in seen if row.at_screen is not None), 100),
            ("pulse", _known(row.pulse for row in seen), 10),
            ("breathing", _known(row.breathing for row in seen), 10),
            ("closed", _known(row.eyes_closed for row in seen), 1000),
        ):
            if len(values) >= 2:
                found[name] = median(values) / unit
        return found

    def _hour(self, moment: int) -> float:
        at = self._calendar().moment(moment)
        return at.hour + at.minute / 60

    def _worked(self, moment: int) -> float:
        """Minutes of work since the last break, as far as they are known. At most four hours."""

        there = {start // FIVE_MS for start, _, _ in self._estimated.fives(moment - 8 * HALF_HOUR_MS, moment)}
        last, empty, worked = moment // FIVE_MS, 0, 0
        for five in range(last, last - 48, -1):
            if five in there:
                worked, empty = worked + 1, 0
            elif (empty := empty + 1) > A_BREAK:
                break
        return worked * 5.0


def _known(values: Iterable[int | None]) -> list[int]:
    return [value for value in values if value is not None]


__all__ = ["HALF_HOUR_MS", "Halves", "Numbers"]
