"""The day, from everything it is made of to the document every surface draws."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta

from cortex.libs.schemas.views import (
    DaysView,
    DayView,
    Lane,
    PastDay,
    PickUp,
    Stroke,
    Timetable,
)
from cortex.link.strokes import BREAK_MS
from cortex.services.presentation.facts import Facts, Stay, Stretch
from cortex.services.presentation.hours import day_of
from cortex.services.presentation.line import (
    NOTHING_RECORDED,
    TheirDay,
    hard_going,
    longest,
    on_the_line,
    scale,
    table,
    their_day,
    total,
    when_there,
    without,
    without_breaks,
)
from cortex.services.presentation.words import (
    LOOKED_ON,
    MINUTE_MS,
    Calendar,
    duration,
    sentence,
    short_duration,
)

QUESTION = "What are you working on?"
_SOMETHING_MS = 10 * MINUTE_MS
"""Until there is so much of a day, the question is all there is to say about it."""
_LONG_MS = 40 * MINUTE_MS
"""From when on a piece of time is mentioned at the end of the day."""
RECENT = 5
"""So many days at most have a small line in the document of today, itself among them."""


# -- the words --------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Head:
    """The first line of the day, and the one sentence under it."""

    title: str
    detail: str
    is_goal: bool = False
    asks: bool = False


def _headline(facts: Facts, today: Sequence[Stay], before: Sequence[Stay], calendar: Calendar) -> _Head:
    now, goal = facts.now, " ".join(facts.goal.split())
    if facts.quieted is not None and facts.quieted.kind != "quiet":
        title, detail = sentence(facts.quieted.title), facts.quieted.detail
        if facts.is_over and today:
            span = calendar.span(today[0].start, today[-1].end)
            detail = sentence(f"{duration(total(today))}, from {span}")
        return _Head(title, detail)
    if facts.hide_words:
        return _Head(*LOOKED_ON)
    if goal:
        return _Head(goal, _about_the_goal(facts, today, calendar), is_goal=True)
    if not today:
        detail = "Your day will draw itself here."
        if before:
            detail = f"You stopped {calendar.when(before[-1].end, now)}."
        return _Head(QUESTION, detail, asks=True)
    how = _at_it_since(without_breaks(today)[-1], facts, calendar)
    if now - today[-1].end >= BREAK_MS:
        how = f"On a break since {calendar.clock(today[-1].end)}."
    if total(today) < _SOMETHING_MS:
        return _Head(QUESTION, how, asks=True)
    return _Head(how, sentence(f"{duration(total(today))} today"))


def _at_it_since(stretch: Sequence[Stay], facts: Facts, calendar: Calendar) -> str:
    """Whoever has watched a film for most of the time since their last break is no less there, but
    nobody would call that working."""

    works = 2 * total(without(stretch, facts.asides)) >= total(stretch)
    return f"{'Working' if works else 'Here'} since {calendar.clock(stretch[0].start)}."


def _about_the_goal(facts: Facts, today: Sequence[Stay], calendar: Calendar) -> str:
    if not facts.goal_written:
        return "It holds only until Cortex is started again."
    if not today:
        # Whoever has just named it wants no report about it.
        begins = facts.now - facts.goal_since < BREAK_MS
        return _last_on_it(facts, calendar) or ("Just begun." if begins else "Nothing yet today.")
    since = max(facts.goal_since, today[0].start)
    on_it = without(today, [Stretch(0, since), *facts.asides])
    if (worked := total(on_it)) >= BREAK_MS:
        when = f"since {calendar.clock(since)}"
        if facts.now - today[-1].end >= BREAK_MS:
            # They may be on a break, or listening to a lecture about it. Nobody can tell.
            when = f"until {calendar.clock(on_it[-1].end)}"
        return sentence(f"{duration(worked)} on it, {when}")
    # Whoever has chatted ever since they named it has not begun, or it is just that.
    begun = "Just begun." if facts.now - since < BREAK_MS else f"Since {calendar.clock(since)}."
    return _last_on_it(facts, calendar) or begun


def _last_on_it(facts: Facts, calendar: Calendar) -> str:
    """People remember what they did before as shorter than it was."""

    before = facts.goal_before
    if before is None or before.end - before.start < _SOMETHING_MS:
        return ""
    long = duration(before.end - before.start)
    day, today = day_of(before.end, calendar), _today(facts, calendar).date
    if day >= today:
        morning = calendar.moment(before.end).hour < 12 <= calendar.moment(facts.now).hour
        return sentence(f"{long} on it {'this morning' if morning else 'earlier today'}")
    return sentence(f"last on it {calendar.seen_from(day, today)}, for {long}")


def _told(facts: Facts, today: Sequence[Stay], calendar: Calendar) -> tuple[str, ...]:
    """What the day was like, once it is over. What is missing is never mentioned: no
    sentence says that a day had no long piece in it."""

    if not facts.is_over:
        return ()
    here = {mac.id for mac in facts.macs if mac.here}
    stays = [stay for stay in today if stay.mac in here]
    said = []
    for piece in longest(on_the_line(facts.pieces, stays), 1):
        # Once somebody has set the clock, a piece may seem longer than all of the day.
        long = min(piece.end - piece.start, total(stays))
        if long >= _LONG_MS:
            said.append(f"with one thing for {duration(long)}, from {calendar.clock(piece.start)}")
    said += [hard_going(part, calendar) for part in longest(on_the_line(facts.hard, stays), 1)]
    return tuple(sentence(one) for one in said)


def _begin(facts: Facts) -> PickUp | None:
    if facts.begin is None or not facts.is_over:
        return None
    note = "Tomorrow begins here" if facts.begin.chosen else None
    return PickUp(id=facts.begin.id, title=facts.begin.place, detail="Begin tomorrow here", note=note)


# -- the documents ----------------------------------------------------------


def _for_all_to_see(facts: Facts) -> Facts:
    """What is left while others may see the screen: when somebody worked, and that it is quiet.

    It is left out here, and not by whoever draws it, so that it never gets there.
    """

    if not facts.hide_words:
        return facts
    return replace(
        facts, goal="", goal_before=None, pick_up=(), continue_from=None, begin=None,
        recent_goals=(), readings=(), pieces=(), hard=(), asides=(),
        macs=[replace(mac, label="this Mac" if mac.here else "another Mac") for mac in facts.macs],
        quieted=facts.quieted and facts.quieted.model_copy(update={"detail": ""}),
    )


def _today(facts: Facts, calendar: Calendar) -> TheirDay:
    """Whoever has ended the day is still at the one that they have ended."""

    ended = facts.stopped if facts.is_over else None
    return their_day(facts.stays, facts.now if ended is None else ended, calendar)


def _by_day(facts: Facts, calendar: Calendar) -> dict[date, tuple[list[Stay], Facts]]:
    """The stays of each day, the latest day first, and the facts with nothing but what was said on
    it. Time without a break belongs to the day on which it began."""

    days: dict[date, list[Stay]] = {}
    marks: dict[date, list[tuple[str, int]]] = {}
    stretches = without_breaks(facts.stays)
    for stretch in stretches:
        days.setdefault(day_of(stretch[0].start, calendar), []).extend(stretch)
    begins = [stretch[0].start for stretch in stretches]
    for mac, at in facts.marks:
        place = bisect_right(begins, at) - 1
        within = place >= 0 and at < stretches[place][-1].end + BREAK_MS
        marks.setdefault(day_of(begins[place] if within else at, calendar), []).append((mac, at))
    return {
        day: (days[day], replace(facts, marks=marks.get(day, ())))
        for day in sorted(days, reverse=True)
    }


def for_all_to_see(day: PastDay, calendar: Calendar) -> PastDay:
    """The same for a day that was told already, for a window that has it and is not alone any
    more. What may stay is named here."""

    table = day.table
    names = ["this Mac" if lane.here else "another Mac" for lane in table.lanes]
    where = [names[stroke.lane] if len(names) > 1 else "" for stroke in table.strokes]
    whole = duration(sum(stroke.end - stroke.start for stroke in table.strokes))
    return day.model_copy(update={"table": Timetable(
        start=table.start, end=table.end, now=table.now, agreed=table.agreed, ticks=table.ticks,
        marks=table.marks,
        lanes=tuple(
            Lane(label=name, here=lane.here) for lane, name in zip(table.lanes, names, strict=True)
        ),
        strokes=tuple(
            Stroke(lane=stroke.lane, start=stroke.start, end=stroke.end) for stroke in table.strokes
        ),
        spoken=when_there(whole, zip(table.strokes, where, strict=True), calendar),
    )})


def emptied(day: PastDay) -> PastDay:
    """The same day once it is erased, for a window that has it open: one on which nothing was kept."""

    nothing = dict.fromkeys(("strokes", "underlined", "marks", "parts"), ())
    table = day.table.model_copy(update={**nothing, "spoken": NOTHING_RECORDED})
    return day.model_copy(update={"total": "", "table": table})


def _past_day(
    day: date,
    label: str,
    of_it: tuple[Sequence[Stay], Facts],
    marker: _Marker,
    hours: tuple[int, int],
    calendar: Calendar,
    *,
    pressed: bool,
) -> PastDay:
    (stays, facts), is_today = of_it, day == marker.date
    return PastDay(
        date=day.isoformat(),
        label="Today" if is_today else label,
        detail=calendar.short_date(day),
        total=short_duration(total(stays)),
        table=table(
            day, stays, facts, hours, calendar, pressed=pressed,
            now=marker.now if is_today else None, agreed=marker.agreed if is_today else None,
        ),
    )


@dataclass(frozen=True, slots=True)
class _Marker:
    """Where the marker stands on the day that somebody is at."""

    date: date
    now: int | None
    """Nowhere, if that day is over."""
    agreed: int | None = None
    """When a pause is over, if that is still on this day."""


def _marker(facts: Facts, today: TheirDay, stays: Sequence[Stay]) -> _Marker:
    """In a day that was stopped time stands still, so nothing of it is drawn anew until it goes on."""

    if facts.now >= today.until:
        # A night that was ended after four.
        return _Marker(today.date, None)
    if facts.stopped is None:
        return _Marker(today.date, facts.now)
    # If another Mac has stopped it, this one may have heard of that a little later.
    stopped = max([facts.stopped, *(stay.end for stay in stays[-1:])])
    until = facts.quieted.until if facts.quieted is not None and not facts.is_over else None
    is_on_it = until is not None and stopped < until <= today.until
    return _Marker(today.date, stopped, until if is_on_it else None)


def compose_day(facts: Facts, calendar: Calendar, *, rev: int) -> DayView:
    facts = _for_all_to_see(facts)
    today, days = _today(facts, calendar), _by_day(facts, calendar)
    stays, of_today = days.get(today.date, ([], replace(facts, marks=())))
    before = next((past for day, (past, _) in days.items() if day < today.date), [])
    head = _headline(facts, stays, before, calendar)
    recent = {
        day: past
        for day, past in list(days.items())[:RECENT] if today.date - day < timedelta(days=8)
    }
    marker = _marker(facts, today, stays)
    moments = marker.now, marker.agreed
    hours = scale({day: past for day, (past, _) in recent.items()}, today.date, moments, calendar)
    until = facts.quieted.until if facts.quieted is not None and facts.is_over else None
    return DayView(
        rev=rev,
        title=head.title,
        title_is_goal=head.is_goal,
        asks=head.asks,
        detail=head.detail,
        told=_told(facts, stays, calendar),
        begin=_begin(facts),
        day=today.date.isoformat(),
        until=until or today.until,
        date=calendar.long_date(today.date),
        hours24=calendar.hours24,
        table=table(
            today.date, stays, of_today, scale({today.date: stays}, today.date, moments, calendar),
            calendar, now=marker.now, agreed=marker.agreed, pressed=True,
        ),
        # Whoever has ended the day is offered no more work.
        pick_up=() if facts.is_over else tuple(facts.pick_up[:6]),
        continue_from=None if facts.is_over else facts.continue_from,
        week=tuple(
            _past_day(day, calendar.weekday(day)[:3], past, marker, hours, calendar, pressed=False)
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

    facts = _for_all_to_see(facts)
    today, days = _today(facts, calendar), _by_day(facts, calendar)
    stays, _ = days.get(today.date, ([], facts))
    marker = _marker(facts, today, stays)
    hours = scale(
        {day: past for day, (past, _) in days.items()}, today.date, (marker.now, marker.agreed), calendar
    )
    wanted = [day for day in days if before is None or day.isoformat() < before]
    page = wanted[:limit]
    return DaysView(
        days=tuple(
            _past_day(day, calendar.weekday(day), days[day], marker, hours, calendar, pressed=True)
            for day in page
        ),
        before=page[-1].isoformat() if len(wanted) > limit else None,
    )
