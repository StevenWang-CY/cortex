"""The day, from strokes and marks to the document every surface draws."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta

from cortex.libs.schemas.views import (
    DaysView,
    DayView,
    Lane,
    Mark,
    PastDay,
    PickUp,
    Quieted,
    Stroke,
    Tick,
    Timetable,
)
from cortex.services.presentation.words import (
    HOUR_MS,
    MINUTE_MS,
    Calendar,
    count,
    duration,
    listed,
    sentence,
    short_duration,
)

NIGHT_ENDS = 4
"""A day begins at four in the morning. Working past midnight is still today."""

BREAK_MS = 5 * MINUTE_MS
WALK_MS = 10 * MINUTE_MS
"""Getting from one Mac to another within this time is not a break."""

_SHORTEST_MS = MINUTE_MS
_DAY_SHOWS = (8, 18)


@dataclass(frozen=True, slots=True)
class Stay:
    """The person was at a Mac, by its id."""

    mac: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class MacLane:
    id: str
    label: str
    here: bool = False
    away_since: int | None = None


@dataclass(frozen=True, slots=True)
class Facts:
    """Everything the day is made of."""

    now: int
    macs: Sequence[MacLane]
    stays: Sequence[Stay]
    marks: Sequence[tuple[str, int]] = ()
    goal: str = ""
    goal_since: int = 0
    quieted: Quieted | None = None
    pick_up: Sequence[PickUp] = ()
    continue_from: str | None = None
    hide_words: bool = False
    recent_goals: Sequence[str] = ()


# -- days -------------------------------------------------------------------


def day_of(unix_ms: int, calendar: Calendar) -> date:
    return (calendar.moment(unix_ms) - timedelta(hours=NIGHT_ENDS)).date()


def _at(day: date, hour: int, calendar: Calendar) -> int:
    """Unix milliseconds of an hour counted from that day's midnight, across DST."""

    beyond, hour = divmod(hour, 24)
    local = datetime.combine(day + timedelta(days=beyond), time(hour), calendar.zone)
    return int(local.timestamp() * 1000)


def next_morning(now: int, calendar: Calendar) -> int:
    """When a day that was ended is over."""

    return _at(day_of(now, calendar) + timedelta(days=1), NIGHT_ENDS, calendar)


# -- stays ------------------------------------------------------------------


def tidy(stays: Iterable[Stay]) -> list[Stay]:
    """One person is in one place. Join touching stays, and let a later one win.

    Two Macs may each report a few minutes the other also claims, because the
    clock at one is a little wrong, or a touch on the way out counted.
    """

    line: list[Stay] = []
    for stay in sorted(stays, key=lambda s: (s.start, s.end)):
        if stay.end <= stay.start:
            continue
        last = line[-1] if line else None
        if last is None or stay.start > last.end:
            line.append(stay)
        elif stay.mac == last.mac:
            line[-1] = replace(last, end=max(last.end, stay.end))
        elif stay.end > last.end:
            line[-1] = replace(last, end=stay.start)
            line.append(stay)
        # A stay wholly inside another one, elsewhere, was a passing touch.
    return [stay for stay in line if stay.end - stay.start >= _SHORTEST_MS]


def _total(stays: Iterable[Stay]) -> int:
    return sum(stay.end - stay.start for stay in stays)


def _stretch(stays: Sequence[Stay]) -> int:
    """Where the present stretch of work began, across Macs."""

    start = stays[-1].start
    for earlier, later in zip(reversed(stays[:-1]), reversed(stays), strict=False):
        if later.start - earlier.end > (WALK_MS if earlier.mac != later.mac else BREAK_MS):
            break
        start = earlier.start
    return start


# -- the drawing ------------------------------------------------------------


def _hours(days: Mapping[date, Sequence[Stay]], now: int, calendar: Calendar) -> tuple[int, int]:
    """The even hours that show all of these days, on one scale."""

    first, last = _DAY_SHOWS
    for day, stays in days.items():
        midnight = _at(day, 0, calendar)
        for stay in stays:
            first = min(first, (stay.start - midnight) // HOUR_MS)
            last = max(last, -((midnight - stay.end) // HOUR_MS))
        if day == day_of(now, calendar):
            last = max(last, (now - midnight) // HOUR_MS + 1)
    return first - first % 2, last + last % 2


def _table(
    day: date,
    stays: Sequence[Stay],
    marks: Sequence[tuple[str, int]],
    macs: Sequence[MacLane],
    hours: tuple[int, int],
    now: int | None,
    calendar: Calendar,
) -> Timetable:
    first, last = hours
    every = 2 if last - first <= 14 else 4
    lanes = {mac.id: index for index, mac in enumerate(macs)}
    return Timetable(
        start=_at(day, first, calendar),
        end=_at(day, last, calendar),
        now=now,
        ticks=tuple(
            Tick(at=_at(day, hour, calendar), label=calendar.hour(_at(day, hour, calendar)))
            for hour in range(first, last + 1, every)
        ),
        lanes=tuple(_lane(mac, calendar) for mac in macs),
        strokes=tuple(
            Stroke(lane=lanes[stay.mac], start=stay.start, end=stay.end)
            for stay in stays
            if stay.mac in lanes
        ),
        marks=tuple(Mark(lane=lanes[mac], at=at) for mac, at in sorted(marks, key=lambda m: m[1])
                    if mac in lanes),
        spoken=_spoken(stays, macs, calendar),
    )


def _lane(mac: MacLane, calendar: Calendar) -> Lane:
    away = mac.away_since
    note = None if away is None else f"away since {calendar.clock(away)}"
    return Lane(label=mac.label, note=note, here=mac.here)


def _spoken(stays: Sequence[Stay], macs: Sequence[MacLane], calendar: Calendar) -> str:
    if not stays:
        return "No work recorded."
    labels = {mac.id: mac.label for mac in macs}
    parts = [
        f"{calendar.clock(stay.start)} to {calendar.clock(stay.end)}"
        + (f" on {labels.get(stay.mac, 'another Mac')}" if len(macs) > 1 else "")
        for stay in stays
    ]
    return sentence(f"{short_duration(_total(stays))} of work: {listed(parts)}")


# -- the words --------------------------------------------------------------


def _headline(facts: Facts, today: Sequence[Stay], before: Sequence[Stay], calendar: Calendar) -> tuple[str, bool, str]:
    """Title, whether it is the goal, and the line under it."""

    now, goal = facts.now, " ".join(facts.goal.split())
    if facts.quieted is not None and facts.quieted.kind != "quiet":
        if facts.quieted.kind == "day" and today:
            span = f"{calendar.clock(today[0].start)} to {calendar.clock(today[-1].end)}"
            return "Done for today.", False, f"{short_duration(_total(today))}, from {span}."
        return sentence(facts.quieted.title), False, facts.quieted.detail
    if not today:
        if goal:
            return goal, True, "Nothing yet today."
        if before:
            return "Nothing yet today.", False, sentence(
                f"you stopped {calendar.when(before[-1].end, now)}"
            )
        return "Nothing yet today.", False, "Your day will draw itself here."
    on_break = now - today[-1].end >= BREAK_MS
    if goal:
        if on_break:
            return goal, True, f"You left it at {calendar.clock(today[-1].end)}."
        since = max(facts.goal_since, today[0].start)
        worked = _total(
            replace(stay, start=max(stay.start, since)) for stay in today if stay.end > since
        )
        if worked < BREAK_MS:
            return goal, True, "Just begun."
        return goal, True, sentence(f"{duration(worked)} on it, since {calendar.clock(since)}")
    so_far = f"{short_duration(_total(today))} today"
    used = {stay.mac for stay in today}
    if len(used) > 1:
        so_far += f", on {count(len(used), 'Mac')}"
    if on_break:
        return f"On a break since {calendar.clock(today[-1].end)}.", False, f"{so_far}."
    return f"Working since {calendar.clock(_stretch(today))}.", False, f"{so_far}."


# -- the documents ----------------------------------------------------------


def _by_day(facts: Facts, calendar: Calendar) -> dict[date, list[Stay]]:
    """Stays by the day they began on, the latest day first."""

    days: dict[date, list[Stay]] = {}
    for stay in tidy(facts.stays):
        days.setdefault(day_of(stay.start, calendar), []).append(stay)
    return dict(sorted(days.items(), reverse=True))


def _past_day(
    day: date,
    label: str,
    stays: Sequence[Stay],
    facts: Facts,
    hours: tuple[int, int],
    calendar: Calendar,
) -> PastDay:
    today = day_of(facts.now, calendar)
    macs = [replace(mac, away_since=None) for mac in facts.macs]
    return PastDay(
        date=day.isoformat(),
        label="Today" if day == today else label,
        detail=calendar.short_date(day),
        total=short_duration(_total(stays)),
        table=_table(
            day, stays, (), macs, hours, facts.now if day == today else None, calendar
        ),
    )


def compose_day(facts: Facts, calendar: Calendar, *, rev: int) -> DayView:
    days = _by_day(facts, calendar)
    today = day_of(facts.now, calendar)
    stays = days.get(today, [])
    before = next((past for day, past in days.items() if day < today), [])
    title, is_goal, detail = _headline(facts, stays, before, calendar)
    recent = {day: past for day, past in list(days.items())[:5] if today - day < timedelta(days=8)}
    scale = _hours(recent, facts.now, calendar)
    return DayView(
        rev=rev,
        title=title,
        title_is_goal=is_goal,
        detail=detail,
        day=today.isoformat(),
        date=calendar.long_date(today),
        table=_table(
            today, stays, [m for m in facts.marks if day_of(m[1], calendar) == today],
            facts.macs, _hours({today: stays}, facts.now, calendar), facts.now, calendar,
        ),
        pick_up=tuple(facts.pick_up[:6]),
        continue_from=facts.continue_from,
        week=tuple(
            _past_day(day, calendar.weekday(day)[:3], past, facts, scale, calendar)
            for day, past in reversed(recent.items())
        ),
        quieted=facts.quieted,
        hide_words=facts.hide_words,
        recent_goals=tuple(facts.recent_goals[:12]),
    )


def compose_days(
    facts: Facts, calendar: Calendar, *, before: str | None = None, limit: int = 14
) -> DaysView:
    """Past days for the page that lists them, all on one scale."""

    days = _by_day(facts, calendar)
    scale = _hours(days, facts.now, calendar)
    wanted = [day for day in days if before is None or day.isoformat() < before]
    page = wanted[:limit]
    return DaysView(
        days=tuple(
            _past_day(day, calendar.weekday(day), days[day], facts, scale, calendar)
            for day in page
        ),
        before=page[-1].isoformat() if len(wanted) > limit else None,
    )
