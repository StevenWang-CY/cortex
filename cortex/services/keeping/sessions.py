"""What each stay at this Mac was about, and what came of it.

A session is one stay with one goal. Whoever comes back after a break begins another, and
so does whoever takes on something else. It is written down while it goes on, and once more
when something in it is only decided later.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import NoReturn, Protocol
from uuid import uuid4

from cortex.application.clock import Clock
from cortex.libs.schemas.session_report import BreakRecord, SessionReport, SuggestionRecord
from cortex.link.shared import DAY_MS, goal_key
from cortex.services.eval.helpfulness import Outcome
from cortex.services.keeping.day import KEEP_EVERY_MS
from cortex.services.keeping.session_files import Found
from cortex.services.presentation.hours import NIGHT_ENDS, day_of
from cortex.services.presentation.words import MINUTE_MS, Calendar

logger = logging.getLogger(__name__)

SHORTEST_MS = MINUTE_MS
"""Somebody who only passes by has no session."""
JUST_BEGUN_MS = 10 * MINUTE_MS
"""Whoever says what they want to do so soon after they came has come for that."""
_WAIT = 20
"""So many sessions that are over wait for a disk that is full."""
_LONGEST_WORDS = 400
_AGREED_TO = ("kept", "undone", "failed")


class Archive(Protocol):
    """Where sessions are written down."""

    async def keep(self, report: SessionReport) -> None:
        """Write it down, instead of an earlier version of the same."""

    async def between(self, start: int, end: int) -> Found:
        """The sessions that began in this time."""

    async def erase_between(self, first: int, until: int) -> None:
        """Those that began between these two moments and were over by the second."""

    def again(self, write: Callable[[], Awaitable[object]], why: Exception) -> None:
        """This could not be written. Have it tried once more when there may be room."""


@dataclass(frozen=True, slots=True)
class DayOfSessions:
    """What was kept of one day, the first session first."""

    reports: tuple[SessionReport, ...]
    unreadable: int
    """So many more there were, and nobody can read them."""


@dataclass(frozen=True, slots=True)
class Ending:
    """What became of a suggestion."""

    outcome: Outcome | None
    """``None`` if nobody has decided anything."""
    said: str = ""
    """The last words of its card, if it was agreed to."""
    since: int = 0
    """When it was suggested, in Unix milliseconds."""
    over: bool = True
    """Nothing more is to come. A change can still have to be taken back when nobody shows it
    any more, and its last words come with that."""


@dataclass(slots=True)
class _Session:
    stay: int
    """The beginning of the stay it belongs to."""
    start: int
    end: int
    goal: str
    id: str = field(default_factory=lambda: uuid4().hex[:16])
    suggestions: list[SuggestionRecord] = field(default_factory=list)
    breaks: list[BreakRecord] = field(default_factory=list)
    breaks_offered: int = 0
    written: SessionReport | None = None

    def report(self) -> SessionReport:
        return SessionReport(
            schema_version=2,
            session_id=self.id,
            stay_since=_moment(self.stay),
            start_time=_moment(self.start),
            end_time=_moment(self.end),
            duration_seconds=(self.end - self.start) / 1000,
            goal_title=self.goal or None,
            suggestions=list(self.suggestions),
            interventions_triggered=len(self.suggestions),
            interventions_accepted=_agreed_to(self.suggestions),
            breaks_taken=len(self.breaks),
            breaks_recommended=self.breaks_offered,
            break_records=list(self.breaks),
        )

    def is_left_without(self, first: int, until: int) -> bool:
        """Take out of it what happened between these two moments. Says whether anything is left."""

        def stays(at: datetime) -> bool:
            return not first <= _unix_ms(at) < until

        self.suggestions = [one for one in self.suggestions if stays(one.at)]
        self.breaks = [one for one in self.breaks if stays(one.started_at)]
        if not first <= self.start < until:
            return True
        self.start = until
        if first <= self.stay < until:
            self.stay = until
        return self.end > until

    @classmethod
    def of(cls, report: SessionReport, stay: int) -> _Session:
        return cls(
            stay, _unix_ms(report.start_time), _unix_ms(report.end_time), report.goal_title or "",
            id=report.session_id, suggestions=list(report.suggestions),
            breaks=list(report.break_records), breaks_offered=report.breaks_recommended,
            written=report,
        )  # fmt: skip


class Sessions:
    """Follows the stay and the goal, and notes what happens meanwhile.

    ``stay`` says since when somebody is here and until when so far. ``over`` hears of a
    session when it has ended.
    """

    def __init__(
        self,
        archive: Archive,
        clock: Clock,
        calendar: Callable[[], Calendar],
        *,
        stay: Callable[[], tuple[int, int] | None],
        goal: Callable[[], str],
        over: Callable[[SessionReport], None] = lambda report: None,
    ) -> None:
        self._archive = archive
        self._clock = clock
        self._calendar = calendar
        self._stay = stay
        self._goal = goal
        self._is_over = over
        self._now: _Session | None = None
        self._over: deque[_Session] = deque(maxlen=_WAIT)
        """Those that are not on the disk as they are now."""
        self._late: dict[str, Ending] = {}
        """What became of something that was suggested in a session which is only on the disk."""
        self._not_before = 0
        """What happened earlier was erased."""
        self._kept_at = 0
        self._turn = asyncio.Lock()
        self._news = asyncio.Event()

    @property
    def name(self) -> str:
        """What the session is called that goes on now, or nothing."""

        return self._now.id if self._now is not None else ""

    # -- what happens ------------------------------------------------------

    def look(self) -> None:
        """The stay or the goal may be another one now."""

        stay, goal, session = self._stay(), self._goal(), self._now
        came = None if stay is None else max(stay[0], self._not_before)
        if session is not None and came != session.stay:
            self._end()
            session = None
        if stay is None or came is None:
            return
        end = max(stay[1], self._not_before)
        if session is None:
            self._now = _Session(came, came, end, goal)
            return
        session.end = max(session.end, end)
        if goal_key(goal) == goal_key(session.goal):
            session.goal = goal
        elif not session.goal and session.end - session.start < JUST_BEGUN_MS:
            session.goal = goal
        else:
            self._end()
            self._now = _Session(came, session.end, session.end, goal)

    def suggested(self, suggestion: str, title: str) -> None:
        self._with_now().suggestions.append(
            SuggestionRecord(id=suggestion, at=_moment(self._clock.unix_ms()), title=title[:240])
        )
        self.changed()

    def became(self, suggestion: str, ending: Ending) -> None:
        """What became of it. It may be said again when more is known, days after its session
        and in another process."""

        known = [
            record
            for session in (self._now, *self._over)
            for record in (session.suggestions if session else ())
            if record.id == suggestion
        ]
        for record in known:
            _end(record, ending)
        if not known and ending.outcome is not None:
            self._late[suggestion] = ending
        self._kept_at = 0
        self.changed()

    def break_offered(self) -> None:
        self._with_now().breaks_offered += 1

    def break_taken(self, record: BreakRecord) -> None:
        self._with_now().breaks.append(record)
        self.changed()

    # -- reading -----------------------------------------------------------

    async def of(self, day: date) -> DayOfSessions:
        """The sessions of one day, the one that goes on included. It is the day on which the
        stay began, as for the line: whoever works past four in the morning is still at it."""

        await self.keep()
        calendar = self._calendar()
        start, end = _morning(day, calendar), _morning(day + timedelta(days=1), calendar)
        found = await self._archive.between(start, end + DAY_MS)
        here = (report for report in self._as_they_are(found) if _day(report, calendar) == day)
        return DayOfSessions(
            tuple(here), unreadable=sum(start <= began < end for began in found.damaged)
        )

    async def between(self, start: int, end: int) -> list[SessionReport]:
        """All that began in this time, the one that goes on included."""

        found = self._as_they_are(await self._archive.between(start, end))
        return [report for report in found if start <= _unix_ms(report.start_time) < end]

    def _as_they_are(self, found: Found) -> list[SessionReport]:
        """With what is not on the disk yet, in the order of time."""

        known = {report.session_id: report for report in found.reports}
        for session in (*self._over, self._now):
            if session and self._counts(session) and (now := session.report()) != session.written:
                known[session.id] = now
        return sorted(known.values(), key=lambda report: report.start_time)

    async def goals(self) -> list[tuple[str, int]]:
        """What all of them that are kept were for, and when they were at it last."""

        found = self._as_they_are(await self._archive.between(0, self._clock.unix_ms() + 1))
        return [(report.goal_title, _unix_ms(report.end_time)) for report in found if report.goal_title]

    async def ended_since(self, moment: int) -> list[SessionReport]:
        """All that began since then and are over."""

        await self.keep()
        found = await self._archive.between(moment, self._clock.unix_ms() + 1)
        return [report for report in found.reports if report.session_id != self.name]

    # -- on the disk -------------------------------------------------------

    async def load(self) -> None:
        """Go on with the last session of the stay that goes on. Whether it does is not decided
        here, however long ago this session was written down."""

        stay = self._stay()
        if stay is None:
            return
        found = await self._archive.between(stay[0], self._clock.unix_ms() + 1)
        of_this = [r for r in found.reports if r.stay_since and _unix_ms(r.stay_since) == stay[0]]
        if of_this:
            self._now = _Session.of(of_this[-1], stay[0])

    def changed(self) -> None:
        """Look, and write down what is new, as soon as there is time."""

        self._news.set()

    async def run(self) -> NoReturn:
        while True:
            await self._news.wait()
            self._news.clear()
            self.look()
            if not 0 <= self._clock.unix_ms() - self._kept_at < KEEP_EVERY_MS:
                await self.keep()

    async def keep(self) -> None:
        async with self._turn:
            self._kept_at = self._clock.unix_ms()
            for session in (*self._over, self._now):
                if session is None or not self._counts(session):
                    continue
                report = session.report()
                if report == session.written:
                    continue
                try:
                    await self._archive.keep(report)
                    session.written = report
                except Exception as error:
                    self._archive.again(self.keep, error)
            # From here on the files count. Somebody may delete one of them.
            left = [one for one in self._over if self._counts(one) and one.report() != one.written]
            self._over = deque(left, maxlen=_WAIT)
            for suggestion, ending in [*self._late.items()]:
                try:
                    await self._end_late(suggestion, ending)
                    if self._late.get(suggestion) is ending:
                        del self._late[suggestion]
                except Exception as error:
                    self._archive.again(self.keep, error)

    async def _end_late(self, suggestion: str, ending: Ending) -> None:
        """Find the session in which it was suggested, and write it down once more."""

        found = await self._archive.between(ending.since - DAY_MS, ending.since + 1)
        for report in found.reports:
            for record in report.suggestions:
                if record.id == suggestion:
                    _end(record, ending)
                    report.interventions_accepted = _agreed_to(report.suggestions)
                    await self._archive.keep(report)
                    return

    async def close(self) -> None:
        self.look()
        self._end()
        await self.keep()

    @asynccontextmanager
    async def forget(self) -> AsyncIterator[None]:
        """Write nothing while the sessions are erased, and then know nothing of them."""

        async with self._turn:
            yield
            self._now = None
            self._over.clear()
            self._late.clear()
            self._not_before = self._clock.unix_ms()
        self.changed()

    async def forget_between(self, first: int, until: int) -> None:
        """Erase what happened between these two moments, on the disk too. A session that went on
        after that begins with the second one, also if it goes on now."""

        async with self._turn:
            await self._archive.erase_between(first, until)
            here = {session.id for session in (*self._over, self._now) if session is not None}
            for report in (await self._archive.between(first - DAY_MS, until)).reports:
                if report.session_id not in here:
                    kept = _Session.of(report, _unix_ms(report.stay_since or report.start_time))
                    before = kept.report()
                    if kept.is_left_without(first, until) and (left := kept.report()) != before:
                        await self._archive.keep(left)
            over = [session for session in self._over if session.is_left_without(first, until)]
            self._over = deque(over, maxlen=_WAIT)
            if self._now is not None and not self._now.is_left_without(first, until):
                self._now = None
            self._late = {
                name: ending for name, ending in self._late.items() if not first <= ending.since < until
            }
            if first <= self._clock.unix_ms() < until or not first:
                self._not_before = max(self._not_before, until)
        self.changed()

    # -- inside ------------------------------------------------------------

    def _end(self) -> None:
        if self._now is not None and self._counts(self._now):
            self._over.append(self._now)
            self._is_over(self._now.report())
        self._now = None
        self._kept_at = 0

    def _with_now(self) -> _Session:
        """The session this belongs to. Something can happen before anybody was seen."""

        self.look()
        if self._now is None:
            now = self._clock.unix_ms()
            self._now = _Session(now, now, now, self._goal())
        return self._now

    @staticmethod
    def _counts(session: _Session) -> bool:
        return bool(
            session.end - session.start >= SHORTEST_MS or session.suggestions or session.breaks
        )


def _end(record: SuggestionRecord, ending: Ending) -> None:
    record.became, said = ending.outcome, ending.said
    record.said = said if len(said) <= _LONGEST_WORDS else f"{said[: _LONGEST_WORDS - 1]}…"


def _agreed_to(suggestions: Sequence[SuggestionRecord]) -> int:
    return sum(record.became in _AGREED_TO for record in suggestions)


def _day(report: SessionReport, calendar: Calendar) -> date:
    return day_of(_unix_ms(report.stay_since or report.start_time), calendar)


def _morning(day: date, calendar: Calendar) -> int:
    return _unix_ms(datetime.combine(day, time(NIGHT_ENDS), calendar.zone))


def _moment(unix_ms: int) -> datetime:
    return datetime.fromtimestamp(unix_ms / 1000, UTC)


def _unix_ms(moment: datetime) -> int:
    return round(moment.timestamp() * 1000)


__all__ = ["Archive", "DayOfSessions", "Ending", "Sessions"]
