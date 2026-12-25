"""One day in words: what somebody was on, what Cortex said at this Mac, and the breaks. No Qt.

The line of the day is the frame. Every part of it is in here once: with what this Mac has
kept of it, or as time at another Mac, or as time of which nothing else was kept.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Final

from cortex.libs.schemas.realtime import GoalElsewhere
from cortex.libs.schemas.session_report import BreakRecord, SessionReport, SuggestionRecord
from cortex.libs.schemas.views import PastDay
from cortex.link.shared import goal_key
from cortex.services.presentation.hours import day_of
from cortex.services.presentation.words import (
    MINUTE_MS,
    Calendar,
    count,
    duration,
    number,
    sentence,
)

NO_GOAL: Final = "Without a goal."
NOTHING_KEPT: Final = "Only the times were kept."
UNREADABLE: Final = "Cortex couldn’t read what it kept of this time."
ONE_OF_BOTH: Final = "This was not kept, or Cortex couldn’t read it."
_NO_GAP_MS: Final = 5 * MINUTE_MS
"""A report is written every five minutes. If less is missing beside one, nothing is."""
_TOO_SHORT_MS: Final = MINUTE_MS
"""The clock on the wall would show the same time twice."""
_THE_SAME_MS: Final = 2 * MINUTE_MS
"""So long after a ring the card of a suggestion may have come, and it is still the same one."""
_A_BREAK: Final = "Cortex offered a break."

_BECAME: Final = {
    "kept": "You kept it.",
    "undone": "You took it back.",
    "failed": "It didn’t work.",
    "turned_down": "You said not now.",
    "run_out": "You let it pass.",
}
"""What somebody decided, or how it went. What is on the screen since then nobody knows."""


@dataclass(frozen=True, slots=True)
class Moment:
    """Something that happened during a stay."""

    at: str
    """Empty if nobody has kept when."""
    text: str
    spoke: bool = False
    """Cortex spoke: it has the ring of the timetable."""


@dataclass(frozen=True, slots=True)
class Stay:
    """From when to when, and what happened meanwhile."""

    start: str
    end: str
    moments: tuple[Moment, ...] = ()


@dataclass(frozen=True, slots=True)
class Chapter:
    """Stays that belong together, because they had the same goal or were at the same other Mac."""

    stays: tuple[Stay, ...]
    goal: str = ""
    note: str = ""
    """Said where there is no goal to say."""

    @property
    def spoken(self) -> str:
        """All of it, for those who listen."""

        said = []
        for index, stay in enumerate(self.stays):
            said.append(f"{stay.start} to {stay.end}")
            if index == 0:
                said.append(self.goal or self.note)
            said += [f"At {one.at}: {one.text}" if one.at else one.text for one in stay.moments]
        return " ".join(sentence(part) for part in said)


@dataclass(frozen=True, slots=True)
class _Part:
    """One stay, before those that belong together are joined."""

    start: int
    about: str
    """What has the same belongs together."""
    chapter: Chapter


def tell(
    day: PastDay, reports: Sequence[SessionReport], calendar: Calendar, *,
    unreadable: int = 0, elsewhere: Sequence[GoalElsewhere] = (),
) -> tuple[Chapter, ...]:
    """The day in the order in which it happened. So many reports are there as well and are
    ``unreadable``; nobody can say of when they are. ``elsewhere`` is what the other Macs have
    told of it, the first one first."""

    clock = _Clock(day.date, calendar)
    spoke = [mark.at for mark in day.table.marks if day.table.lanes[mark.lane].here]
    parts = [_session(report, spoke, clock) for report in reports]
    parts += [*_elsewhere(day, elsewhere, clock), *_missing(day, reports, unreadable, clock)]
    return tuple(_joined(sorted(parts, key=lambda part: part.start)))


def _joined(parts: Iterable[_Part]) -> list[Chapter]:
    chapters: list[Chapter] = []
    about = ""
    for part in parts:
        if chapters and part.about == about:
            chapters[-1] = replace(chapters[-1], stays=chapters[-1].stays + part.chapter.stays)
        else:
            chapters.append(part.chapter)
        about = part.about
    return chapters


# -- at this Mac ------------------------------------------------------------


def _session(report: SessionReport, spoke: Sequence[int], clock: _Clock) -> _Part:
    start, end = _unix_ms(report.start_time), _unix_ms(report.end_time)
    goal = " ".join((report.goal_title or "").split())
    happened = [(_unix_ms(one.at), _suggestion(one), True) for one in report.suggestions]
    happened += [(_unix_ms(one.started_at), _break(one), False) for one in report.break_records]
    happened += [(at, _A_BREAK, True) for at in _breaks_offered(report, spoke)]
    moments = [Moment(clock(at), text, spoke) for at, text, spoke in sorted(happened)]
    stay = Stay(*clock.span(start, end), (*moments, *_only_counted(report)))
    return _Part(start, f"goal {goal_key(goal)}", Chapter((stay,), goal, "" if goal else NO_GOAL))


def _suggestion(one: SuggestionRecord) -> str:
    """Why Cortex spoke, the last words of its card, and what became of it.

    The last words of the card tell the end themselves, as far as anybody knows it. Only that
    something was kept is decided after them.
    """

    said, became = sentence(one.said), _BECAME.get(one.became or "", "")
    if said and one.became != "kept":
        became = ""
    return " ".join(part for part in (sentence(one.title), said, became) if part)


def _breaks_offered(report: SessionReport, spoke: Sequence[int]) -> list[int]:
    """When a break was offered: a report has only their number. The line knows when Cortex
    ``spoke``, and each ring that is no suggestion was a break. Without this somebody would look for
    what it had said, and find nothing."""

    if only_counted(report).suggestions:
        return []
    start, end = _unix_ms(report.start_time), _unix_ms(report.end_time)
    left = [at for at in spoke if start <= at <= end]
    for one in report.suggestions:
        shown = _unix_ms(one.at)
        ring = min(left, key=lambda at: abs(at - shown), default=None)
        if ring is not None and abs(ring - shown) <= _THE_SAME_MS:
            left.remove(ring)
    return left[: report.breaks_recommended]


def _break(record: BreakRecord) -> str:
    how_long = duration(round(record.duration_seconds * 1000))
    return sentence(f"{how_long} of breathing")


@dataclass(frozen=True, slots=True)
class Counted:
    """What is known by its number alone. Versions up to 0.6 kept no more of a suggestion."""

    suggestions: int
    taken: int
    breaks: int


def only_counted(report: SessionReport) -> Counted:
    many = max(0, report.interventions_triggered - len(report.suggestions))
    return Counted(
        many, min(many, max(0, report.interventions_accepted)),
        max(0, report.breaks_taken - len(report.break_records)),
    )


def _only_counted(report: SessionReport) -> list[Moment]:
    said, counted = [], only_counted(report)
    if many := counted.suggestions:
        taken = counted.taken
        if many == 1:
            what = "You took it." if taken else "You didn’t take it."
        else:
            what = f"You took {'none' if not taken else 'all of them' if taken == many else number(taken)}."
        said.append(Moment("", f"{sentence(count(many, 'suggestion'))} {what}", spoke=True))
    if counted.breaks:
        said.append(Moment("", sentence(count(counted.breaks, "break"))))
    return said


# -- the rest of the line ---------------------------------------------------


def _elsewhere(day: PastDay, told: Sequence[GoalElsewhere], clock: _Clock) -> list[_Part]:
    """Time at other Macs. The same goal is one chapter, wherever somebody sat for it."""

    parts: list[_Part] = []
    for stroke in day.table.strokes:
        lane = day.table.lanes[stroke.lane]
        if lane.here:
            continue
        where, at = lane.label or "your other Mac", stroke.start
        known: list[tuple[int, int]] = []
        for one in told:
            # A Mac that was linked anew has told of its past once more.
            start, end = max(one.start, at), min(one.end, stroke.end)
            if one.mac == lane.label and end - start >= _TOO_SHORT_MS:
                at = end
                known.append((start, end))
                stay = Stay(*clock.span(start, end), (Moment("", f"On {where}."),))
                goal = " ".join(one.goal.split())
                parts.append(_Part(start, f"goal {goal_key(goal)}", Chapter((stay,), goal)))
        parts += [
            _Part(start, f"mac {stroke.lane}", Chapter(
                (Stay(*clock.span(start, end)),), note=f"Details are on {where}.",
            ))
            for start, end in _gaps(stroke.start, stroke.end, known)
        ]
    return parts


def _missing(
    day: PastDay, reports: Sequence[SessionReport], unreadable: int, clock: _Clock
) -> list[_Part]:
    """Time at this Mac that is in no report: it was erased, or there was none in time, or
    there is one that cannot be read."""

    known = sorted((_unix_ms(report.start_time), _unix_ms(report.end_time)) for report in reports)
    gaps = [
        gap for stroke in day.table.strokes if day.table.lanes[stroke.lane].here
        for gap in _gaps(stroke.start, stroke.end, known)
    ]
    # Of several, nobody knows which was erased and which cannot be read.
    note = NOTHING_KEPT if not unreadable else UNREADABLE if len(gaps) == 1 else ONE_OF_BOTH
    return [
        _Part(start, "nothing", Chapter((Stay(*clock.span(start, end)),), note=note))
        for start, end in gaps
    ]


def _gaps(start: int, end: int, known: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    """What is left of a stay without the times that are known, the earliest of which comes first."""

    gaps, at = [], start
    for begin, until in (*known, (end, end)):
        gaps.append((at, min(begin, end)))
        at = max(at, until)
    return [gap for gap in gaps if gap == (start, end) or gap[1] - gap[0] >= _NO_GAP_MS]


# -- times ------------------------------------------------------------------


class _Clock:
    """Times in the story of one day. One that lies on another day says so."""

    def __init__(self, day: str, calendar: Calendar) -> None:
        self._day = day
        self._calendar = calendar

    def __call__(self, at: int) -> str:
        day, clock = day_of(at, self._calendar), self._calendar.clock(at)
        return clock if day.isoformat() == self._day else f"{self._calendar.weekday(day)[:3]} {clock}"

    def span(self, start: int, end: int) -> tuple[str, str]:
        """"8:32" and "10:15 am": the half of the day is said once, if it is the same."""

        begin, until = self(start), self(end)
        for half in (" am", " pm"):
            if begin.endswith(half) and until.endswith(half):
                begin = begin.removesuffix(half)
        return begin, until


def _unix_ms(moment: datetime) -> int:
    """Old files have times without a zone. They were written in UTC."""

    return round((moment if moment.tzinfo else moment.replace(tzinfo=UTC)).timestamp() * 1000)


__all__ = [
    "NOTHING_KEPT", "NO_GOAL", "ONE_OF_BOTH", "UNREADABLE", "Chapter", "Moment", "Stay",
    "only_counted", "tell",
]
