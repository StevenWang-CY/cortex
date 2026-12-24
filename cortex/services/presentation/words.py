"""How Cortex speaks: short, exact, and never about the person's condition."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo

MINUTE_MS = 60_000
HOUR_MS = 60 * MINUTE_MS

LOOKED_ON = "Others may see this screen.", "Your goal and your pages are hidden meanwhile."
"""A title and a line under it, in place of everything that is nobody else's business."""

_ONES = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen"
).split()
_TENS = "- - twenty thirty forty fifty sixty seventy eighty ninety".split()
_MONTHS = (
    "January February March April May June July August September October November December"
).split()
_DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()


def number(value: int) -> str:
    """Spelled out below a hundred, as in running text."""

    if not 0 <= value < 100:
        return str(value)
    if value < 20:
        return _ONES[value]
    tens, ones = divmod(value, 10)
    return _TENS[tens] + (f"-{_ONES[ones]}" if ones else "")


def count(value: int, one: str, many: str | None = None) -> str:
    """"one tab", "two tabs"."""

    return f"{number(value)} {one if value == 1 else many or one + 's'}"


def duration(milliseconds: int) -> str:
    """For sentences: "one hour twenty", "twelve minutes"."""

    minutes = max(0, milliseconds) // MINUTE_MS
    hours, minutes = divmod(minutes, 60)
    if not hours:
        return count(minutes, "minute") if minutes else "less than a minute"
    spoken = count(hours, "hour")
    return f"{spoken} {number(minutes)}" if minutes else spoken


def ago(milliseconds: int) -> str:
    """For sentences: "a moment ago", "twelve minutes ago". From an hour on nobody counts the
    minutes: "an hour ago", "two and a half hours ago"."""

    minutes = max(0, milliseconds) // MINUTE_MS
    if minutes < 60:
        return f"{count(minutes, 'minute')} ago" if minutes else "a moment ago"
    halves = (minutes + 15) // 30
    hours, half = divmod(halves, 2)
    if hours == 1:
        return "an hour and a half ago" if half else "an hour ago"
    return f"{number(hours)}{' and a half' if half else ''} hours ago"


def short_duration(milliseconds: int) -> str:
    """For columns: "5 h 10", "48 min"."""

    hours, minutes = divmod(max(0, milliseconds) // MINUTE_MS, 60)
    return f"{hours} h {minutes:02d}" if hours else f"{minutes} min"


def listed(names: Sequence[str]) -> str:
    """"a", "a and b", "a, b and c"."""

    if len(names) < 2:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def sentence(text: str) -> str:
    """Begin with a capital and end with a full stop. A name such as parser.py, npm2 or
    iTerm keeps its first letter."""

    text = " ".join(text.split())
    if not text:
        return ""
    if re.match(r"[^\W\d_A-Z]+['’,;:-]*(?![\w@/]|\.\w)", text):
        text = text[0].upper() + text[1:]
    return text if text[-1] in ".!?…" else text + "."


def sentences(text: str) -> tuple[str, ...]:
    """Each by itself. A stop inside a name has no space behind it."""

    return tuple(part for part in re.split(r"(?<=[.!?])\s+(?=[^\sa-z])", text.strip()) if part)


@dataclass(frozen=True, slots=True)
class Calendar:
    """Times and dates as this person reads them."""

    zone: tzinfo
    hours24: bool = True

    def moment(self, unix_ms: int) -> datetime:
        return datetime.fromtimestamp(unix_ms / 1000, UTC).astimezone(self.zone)

    def clock(self, unix_ms: int) -> str:
        """"14:02", or "2:02 pm"."""

        at = self.moment(unix_ms)
        if self.hours24:
            return f"{at.hour}:{at.minute:02d}"
        return f"{at.hour % 12 or 12}:{at.minute:02d} {'am' if at.hour < 12 else 'pm'}"

    def span(self, start: int, end: int) -> str:
        """"9:15 to 11:40"."""

        return f"{self.clock(start)} to {self.clock(end)}"

    def hour(self, unix_ms: int) -> str:
        """For the head of a timetable: "14", or "2 pm"."""

        return self.of_day(self.moment(unix_ms).hour)

    def of_day(self, hour: int) -> str:
        """The same for an hour from 0 to 24. With am and pm nobody knows which twelve is which, so
        these two have their names: "noon" and "midnight"."""

        if self.hours24:
            return str(hour)
        if hour % 12 == 0:
            return "noon" if hour % 24 else "midnight"
        return f"{hour % 12} {'am' if hour % 24 < 12 else 'pm'}"

    def long_date(self, day: date) -> str:
        return f"{_DAYS[day.weekday()]} {day.day} {_MONTHS[day.month - 1]}"

    def short_date(self, day: date) -> str:
        return f"{day.day} {_MONTHS[day.month - 1][:3]}"

    def weekday(self, day: date) -> str:
        return _DAYS[day.weekday()]

    def when(self, unix_ms: int, now: int) -> str:
        """"at 14:02", "yesterday at 18:40", "on Monday at 9:15", "on 3 Dec"."""

        apart = self.moment(now).date() - self.moment(unix_ms).date()
        if apart <= timedelta(0):
            return f"at {self.clock(unix_ms)}"
        day = self.which_day(unix_ms, now)
        return day if apart >= timedelta(days=7) else f"{day} at {self.clock(unix_ms)}"

    def until_day(self, unix_ms: int, now: int) -> str:
        """"later today", "tomorrow", "Monday", "24 January"."""

        day = self.moment(unix_ms).date()
        ahead = (day - self.moment(now).date()).days
        if ahead < 2:
            return "tomorrow" if ahead == 1 else "later today"
        return self.weekday(day) if ahead < 7 else f"{day.day} {_MONTHS[day.month - 1]}"

    def which_day(self, unix_ms: int, now: int) -> str:
        """"today", "yesterday", "on Monday", "on 3 Dec"."""

        day = self.moment(unix_ms).date()
        apart = (self.moment(now).date() - day).days
        if apart < 2:
            return "yesterday" if apart == 1 else "today"
        return f"on {self.weekday(day) if apart < 7 else self.short_date(day)}"
