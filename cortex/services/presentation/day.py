"""The day, from everything it is made of to the document every surface draws."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta

from cortex.libs.schemas.views import (
    DaysView,
    DayView,
    Finding,
    Lane,
    PastDay,
    PickUp,
    Stroke,
    Timetable,
)
from cortex.services.presentation.facts import Facts, Stay
from cortex.services.presentation.hours import day_of
from cortex.services.presentation.line import (
    BREAK_MS,
    longest,
    on_the_line,
    scale,
    table,
    tidy,
    total,
    work,
    working_since,
)
from cortex.services.presentation.words import (
    LOOKED_ON,
    MINUTE_MS,
    Calendar,
    count,
    duration,
    sentence,
    short_duration,
)

_FIVE_MS = 5 * MINUTE_MS
_WORTH_A_WORD_MS = 25 * MINUTE_MS
_LONG_MS = 40 * MINUTE_MS
"""From when on a piece of time is mentioned: while it lasts, and at the end of the day."""


# -- the words --------------------------------------------------------------


def _headline(facts: Facts, today: Sequence[Stay], before: Sequence[Stay], calendar: Calendar) -> tuple[str, bool, str]:
    """Title, whether it is the goal, and the line under it."""

    now, goal = facts.now, " ".join(facts.goal.split())
    if facts.quieted is not None and facts.quieted.kind != "quiet":
        if _is_over(facts) and today:
            span = calendar.span(today[0].start, today[-1].end)
            title = sentence(facts.quieted.title)
            return title, False, sentence(f"{duration(total(today))}, from {span}")
        return sentence(facts.quieted.title), False, facts.quieted.detail
    if facts.hide_words:
        return LOOKED_ON[0], False, LOOKED_ON[1]
    if goal and not facts.goal_written:
        return goal, True, "It holds only until Cortex is started again."
    if not today:
        if goal:
            return goal, True, _last_on_it(facts, calendar) or "Nothing yet today."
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
        worked = total(
            replace(stay, start=max(stay.start, since)) for stay in today if stay.end > since
        )
        if worked < BREAK_MS:
            return goal, True, _last_on_it(facts, calendar) or "Just begun."
        so_far = sentence(f"{duration(worked)} on it, since {calendar.clock(since)}")
        return goal, True, f"{so_far} {_in_one_piece(facts, since)}".rstrip()
    so_far = f"{duration(total(today))} today"
    used = {stay.mac for stay in today}
    if len(used) > 1:
        so_far += f", on {count(len(used), 'Mac')}"
    if on_break:
        return f"On a break since {calendar.clock(today[-1].end)}.", False, sentence(so_far)
    detail = f"{sentence(so_far)} {_in_one_piece(facts, facts.now)}".rstrip()
    return f"Working since {calendar.clock(working_since(today))}.", False, detail


def _is_over(facts: Facts) -> bool:
    """They have ended the day."""

    return facts.quieted is not None and facts.quieted.kind == "day"


def _last_on_it(facts: Facts, calendar: Calendar) -> str:
    """People remember what they did before as shorter than it was."""

    before = facts.goal_before
    if before is None or before.end - before.start < 2 * _FIVE_MS:
        return ""
    long = duration(before.end - before.start)
    return sentence(f"last on it {calendar.which_day(before.end, facts.now)}, for {long}")


def _in_one_piece(facts: Facts, since: int) -> str:
    """The piece they are in the middle of, once it is worth a word. Every five minutes it
    is five minutes more, so nobody can watch it grow."""

    if not facts.pieces:
        return ""
    piece = max(facts.pieces, key=lambda piece: piece.start)
    long = (facts.now - piece.start) // _FIVE_MS * _FIVE_MS
    if facts.now - piece.end > 2 * MINUTE_MS or long < _WORTH_A_WORD_MS:
        return ""
    return sentence(f"{duration(long)}{' of it' if piece.start >= since else ''} in one piece")


def _told(facts: Facts, today: Sequence[Stay], calendar: Calendar) -> tuple[str, ...]:
    """What the day was like, once it is over. What is missing is never mentioned: no
    sentence says that a day had no long piece in it."""

    if not _is_over(facts):
        return ()
    here = {mac.id for mac in facts.macs if mac.here}
    stays = [stay for stay in today if stay.mac in here]
    said = []
    for piece in longest(on_the_line(facts.pieces, stays), 1):
        if piece.end - piece.start >= _LONG_MS:
            long = duration(piece.end - piece.start)
            said.append(f"the longest piece was {long}, from {calendar.clock(piece.start)}")
    for part in longest(on_the_line(facts.hard, stays), 1):
        said.append(f"{part.what}, from {calendar.clock(part.start)}")
    return tuple(sentence(one) for one in said)


def _begin(facts: Facts) -> PickUp | None:
    if facts.begin is None or not _is_over(facts):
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
        recent_goals=(), readings=(), pieces=(), hard=(),
        macs=[replace(mac, label="this Mac" if mac.here else "another Mac") for mac in facts.macs],
        quieted=facts.quieted and facts.quieted.model_copy(update={"detail": ""}),
    )


def _by_day(facts: Facts, calendar: Calendar) -> dict[date, list[Stay]]:
    """Stays by the day they began on, the latest day first."""

    days: dict[date, list[Stay]] = {}
    for stay in tidy(facts.stays):
        days.setdefault(day_of(stay.start, calendar), []).append(stay)
    return dict(sorted(days.items(), reverse=True))


def for_all_to_see(day: PastDay, calendar: Calendar) -> PastDay:
    """The same for a day that was told already, for a window that has it and is not alone any
    more. What may stay is named here."""

    table = day.table
    names = ["this Mac" if lane.here else "another Mac" for lane in table.lanes]
    where = [names[stroke.lane] if len(names) > 1 else "" for stroke in table.strokes]
    whole = duration(sum(stroke.end - stroke.start for stroke in table.strokes))
    return day.model_copy(update={"table": Timetable(
        start=table.start, end=table.end, now=table.now, ticks=table.ticks, marks=table.marks,
        lanes=tuple(
            Lane(label=name, here=lane.here) for lane, name in zip(table.lanes, names, strict=True)
        ),
        strokes=tuple(
            Stroke(lane=stroke.lane, start=stroke.start, end=stroke.end) for stroke in table.strokes
        ),
        spoken=work(whole, zip(table.strokes, where, strict=True), calendar),
    )})


def _past_day(
    day: date,
    label: str,
    stays: Sequence[Stay],
    facts: Facts,
    hours: tuple[int, int],
    calendar: Calendar,
    *,
    pressed: bool,
) -> PastDay:
    # Where the other Macs are now says nothing about that day.
    facts = replace(facts, macs=[replace(mac, away_since=None) for mac in facts.macs])
    return PastDay(
        date=day.isoformat(),
        label="Today" if day == day_of(facts.now, calendar) else label,
        detail=calendar.short_date(day),
        total=short_duration(total(stays)),
        table=table(day, stays, facts, hours, calendar, pressed=pressed),
    )


def compose_day(facts: Facts, calendar: Calendar, *, rev: int) -> DayView:
    facts = _for_all_to_see(facts)
    days = _by_day(facts, calendar)
    today = day_of(facts.now, calendar)
    stays = days.get(today, [])
    before = next((past for day, past in days.items() if day < today), [])
    title, is_goal, detail = _headline(facts, stays, before, calendar)
    recent = {day: past for day, past in list(days.items())[:5] if today - day < timedelta(days=8)}
    hours = scale(recent, facts.now, calendar)
    return DayView(
        rev=rev,
        title=title,
        title_is_goal=is_goal,
        detail=detail,
        told=_told(facts, stays, calendar),
        begin=_begin(facts),
        day=today.isoformat(),
        date=calendar.long_date(today),
        hours24=calendar.hours24,
        table=table(today, stays, facts, scale({today: stays}, facts.now, calendar), calendar, pressed=True),
        # Whoever has ended the day is offered no more work.
        pick_up=() if _is_over(facts) else tuple(facts.pick_up[:6]),
        continue_from=None if _is_over(facts) else facts.continue_from,
        week=tuple(
            _past_day(day, calendar.weekday(day)[:3], past, facts, hours, calendar, pressed=False)
            for day, past in reversed(recent.items())
        ),
        quieted=facts.quieted,
        hide_words=facts.hide_words,
        recent_goals=tuple(facts.recent_goals[:12]),
    )


def compose_days(
    facts: Facts, calendar: Calendar, *,
    before: str | None = None, limit: int = 14,
    finding: Finding | None = None, quiet: tuple[int, int] | None = None,
) -> DaysView:
    """Past days for the page that lists them, all on one scale.

    ``quiet`` are the hours that a finding keeps free, whether or not it is still told.
    """

    facts = _for_all_to_see(facts)
    days = _by_day(facts, calendar)
    hours = scale(days, facts.now, calendar)
    wanted = [day for day in days if before is None or day.isoformat() < before]
    page = wanted[:limit]
    return DaysView(
        days=tuple(
            _past_day(day, calendar.weekday(day), days[day], facts, hours, calendar, pressed=True)
            for day in page
        ),
        finding=finding if before is None and not facts.hide_words else None,
        quiet=None if facts.hide_words else quiet,
        before=page[-1].isoformat() if len(wanted) > limit else None,
    )
