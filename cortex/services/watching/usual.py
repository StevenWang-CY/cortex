"""What is usual for somebody of what the camera reads: of their pulse, their breathing, and for how much
of the time their eyes are closed.

Nobody's pulse says anything beside that of other people. Beside what it is on their own days it does.
So each day of the last four weeks has a middle, and the middle of these is usual. Before there are five
such days nothing is.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from statistics import median
from typing import Final, Literal, Protocol

from cortex.services.presentation.hours import day_of
from cortex.services.presentation.words import Calendar
from cortex.storage.seen_store import SeenRow

DAY_MS: Final = 24 * 60 * 60_000
WEEKS: Final = 28
"""Days that are looked at."""
DAYS: Final = 5
"""So many of them have to be known,"""
A_DAY: Final = 6
"""and one is if so many five minutes of it are."""

Kind = Literal["pulse", "breathing", "closed"]
KINDS: Final[dict[Kind, tuple[Callable[[SeenRow], int | None], int]]] = {
    "pulse": (lambda row: row.pulse, 10),
    "breathing": (lambda row: row.breathing, 10),
    "closed": (lambda row: row.eyes_closed, 1000),
}
"""Where each stands in a row, and in which parts."""


class Rows(Protocol):
    def between(self, start_ms: int, end_ms: int) -> Sequence[SeenRow]: ...


def known(rows: Sequence[SeenRow], kind: Kind) -> list[tuple[int, float]]:
    """When it could be read, and what."""

    get, parts = KINDS[kind]
    return [(row.start_ms, value / parts) for row in rows if (value := get(row)) is not None]


class Usual:
    def __init__(self, rows: Rows, calendar: Callable[[], Calendar]) -> None:
        self._rows = rows
        self._calendar = calendar
        self._known: tuple[tuple[object, ...], dict[str, float]] | None = None

    def before(self, began: int) -> dict[str, float]:
        """What was usual before the day that began then. What cannot be told is not in it."""

        rows, calendar = self._rows.between(began - WEEKS * DAY_MS, began), self._calendar()
        of = (began, len(rows), calendar)
        if self._known is None or self._known[0] != of:
            found = {str(kind): _middle(rows, kind, calendar) for kind in KINDS}
            self._known = of, {kind: value for kind, value in found.items() if value is not None}
        return self._known[1]


def _middle(rows: Sequence[SeenRow], kind: Kind, calendar: Calendar) -> float | None:
    days: defaultdict[object, list[float]] = defaultdict(list)
    for at, value in known(rows, kind):
        days[day_of(at, calendar)].append(value)
    middles = [median(values) for values in days.values() if len(values) >= A_DAY]
    return median(middles) if len(middles) >= DAYS else None


__all__ = ["KINDS", "Kind", "Usual", "known"]
