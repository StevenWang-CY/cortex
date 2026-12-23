"""How a day stands in the list: by the clock on the wall, under hours that all days share, and
for whoever may see the screen. No Qt."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from cortex.libs.schemas.views import PastDay, Tick, Timetable
from cortex.services.presentation.day import for_all_to_see
from cortex.services.presentation.hours import named
from cortex.services.presentation.words import HOUR_MS, MINUTE_MS, Calendar


@dataclass(frozen=True, slots=True)
class Row:
    """A day as it was told, and its line by the clock on the wall.

    ``line`` has only what is drawn in the list. Its times are milliseconds after the midnight
    the day began with, so that all days can stand under the same hours, also one on which the
    clocks were changed.
    """

    day: PastDay
    line: Timetable
    bare: bool
    """It is as others may see it. There is more to it."""

    @property
    def is_today(self) -> bool:
        return self.day.table.now is not None

    @property
    def spoken(self) -> str:
        """The whole row, for those who listen."""

        name = ", ".join(part for part in (self.day.label, self.day.detail) if part)
        return f"{name}. {self.day.table.spoken}"


def row_of(day: PastDay, known: Row | None, calendar: Calendar, *, bare: bool) -> Row:
    """The same day told again is the same row, and nothing is drawn anew for it."""

    if bare:
        day = for_all_to_see(day, calendar)
    if known is not None and (known.day, known.bare) == (day, bare):
        return known
    midnight, table = date.fromisoformat(day.date), day.table

    def clock(at: int) -> int:
        moment = calendar.moment(at)
        hours = 24 * (moment.date() - midnight).days + moment.hour
        return hours * HOUR_MS + round((moment.minute + moment.second / 60) * MINUTE_MS)

    line = Timetable(
        start=clock(table.start), end=clock(table.end), lanes=table.lanes, spoken="",
        strokes=tuple(
            stroke.model_copy(update={"start": clock(stroke.start), "end": clock(stroke.end)})
            for stroke in table.strokes
        ),
    )
    return Row(day, line, bare)


# -- one scale for all ------------------------------------------------------


def scale_of(rows: Sequence[Row]) -> tuple[int, int]:
    """From when to when all days are drawn. One that was told later may need more room."""

    if not rows:
        return 0, 24 * HOUR_MS
    return min(row.line.start for row in rows), max(row.line.end for row in rows)


def ruler(rows: Sequence[Row], calendar: Calendar) -> Timetable:
    """The hours at the head of the list: a day without a date and without lines. They have
    their names by the rule that holds for one day."""

    start, end = scale_of(rows)
    hours = named(start // HOUR_MS, end // HOUR_MS)
    return Timetable(start=start, end=end, spoken="", ticks=_ticks(hours, calendar))


def quiet_hours(quiet: tuple[int, int] | None, calendar: Calendar) -> tuple[Tick, ...]:
    """The hours in which Cortex says nothing because of a finding."""

    return _ticks(range(quiet[0], quiet[1] + 1), calendar) if quiet else ()


def _ticks(hours: Iterable[int], calendar: Calendar) -> tuple[Tick, ...]:
    return tuple(Tick(at=hour * HOUR_MS, label=calendar.of_day(hour % 24)) for hour in hours)


__all__ = ["Row", "quiet_hours", "row_of", "ruler", "scale_of"]
