"""What there is to say about today at one moment, worked out without Qt.

Cortex composes the day, words included. What is added here is what it cannot say itself:
that it is not there, that nobody has told anything since yesterday, and what time it is by now.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Literal

from cortex.apps.desktop_shell.views.now import Running, marked, while_away
from cortex.libs.schemas.views import DayView, PauseAct, PickUp, Quieted, Timetable
from cortex.link.shared import Pause
from cortex.services.presentation.day import compose_day
from cortex.services.presentation.facts import Facts, MacLane, Stay
from cortex.services.presentation.hours import day_of
from cortex.services.presentation.quieted import tell_quiet
from cortex.services.presentation.words import LOOKED_ON, Calendar, sentence

Press = Literal["pause", "resume", "end", "start", "quit"]

QUESTION: Final = "What are you working on?"

UNTIL_I_SAY: Final = PauseAct(kind="pause")
PAUSES: Final = (
    ("15 min", PauseAct(kind="pause", minutes=15)),
    ("1 hour", PauseAct(kind="pause", minutes=60)),
    ("Until I say", UNTIL_I_SAY),
)
"""The answers to "Pause for how long". The browser has "Today" as well. Here that is called
"End the day", for one act has one name."""

RESUME: Final = PauseAct(kind="resume")
END_OF_DAY: Final = PauseAct(kind="day")

IN_VAIN: Final[Mapping[Press, str]] = MappingProxyType({
    "pause": "Cortex didn’t answer. It is not paused.",
    "resume": "Cortex didn’t answer. It has not resumed.",
    "end": "Cortex didn’t answer. The day goes on.",
    "start": "Cortex didn’t answer. It has not started.",
    "quit": "Cortex didn’t answer. It is still running.",
})
"""What is said about a press that nobody has answered: what is still so."""

STOPS_WITHIN_MS: Final = 20_000
"""Putting things away takes no longer than this. After that nobody knows what became of it."""
_HANGS: Final = "Cortex may still be running.", "Nobody confirmed that it stopped. Try once more."


@dataclass(frozen=True, slots=True)
class Sight:
    """What there is to see at one moment."""

    title: str
    """The goal, or a short sentence."""
    detail: str
    goal: str | None = None
    """The goal there is, "" if there is none, and ``None`` while nobody can set one."""
    recent_goals: tuple[str, ...] = ()
    """Others somebody has had lately, the latest first."""
    hears_goals: bool = False
    """Whoever has begun to write a goal may go on: Cortex is there, also during a pause, and
    nobody looks on."""
    table: Timetable | None = None
    day: str = ""
    still: bool = True
    """Nothing is measured: Cortex is paused, the day was ended, or it is not there. The marker
    and the mark part into two bars."""
    told: tuple[str, ...] = ()
    """What the day was like, a sentence each."""
    begin: PickUp | None = None
    """Where tomorrow could begin."""
    rows: tuple[PickUp, ...] = ()
    continue_from: str = ""
    """The Mac from which all rows can be carried on with here at once."""
    main: Press | None = None
    """The one thing to press about all this."""
    last: Press | None = None
    """What stands at the end: to end the day, or to leave what does not go on any more."""


class Latest:
    """What was told last. Documents come late, twice, and from before a break of the line."""

    def __init__(self) -> None:
        self.running: Running = "starting"
        self.day: DayView | None = None
        self._since = 0
        self._why = "", ""
        self._rev = -1

    def hear_day(self, day: DayView) -> None:
        """An older document says nothing about now."""

        if day.rev >= self._rev:
            self.day, self._rev = day, day.rev

    def hear_running(self, running: Running, now: int, title: str = "", text: str = "") -> None:
        """A Cortex that has been away counts its documents anew. ``title`` and ``text`` say why
        it could not be started or stopped, if so."""

        if running in ("starting", "stopped"):
            self._rev = -1
        self.running, self._since, self._why = running, now, (title, text)

    def is_leaving(self, now: int) -> bool:
        """Cortex was asked to stop, and there is still reason to expect it."""

        failed = bool(self._why[0])
        return self.running == "stopping" and not failed and now - self._since < STOPS_WITHIN_MS

    def sight(self, now: int, calendar: Calendar) -> Sight:
        """``now`` in Unix milliseconds."""

        if self.running == "running" and self.day is not None:
            return _today(_as_of(self.day, now, calendar))
        return self._away(now, calendar)

    def _away(self, now: int, calendar: Calendar) -> Sight:
        """Until the first document has come, it is as good as starting."""

        running: Running = "starting" if self.running == "running" else self.running
        hangs = running == "stopping" and not self.is_leaving(now)
        why = _HANGS if hangs and not self._why[0] else self._why
        title, detail = while_away(running, *why) or ("", "")
        main: Press | None = "start" if running == "stopped" else None
        last: Press | None = "quit" if hangs or running == "stopped" else None
        day = self.day if self.day is not None and self.day.day == _day_at(now, calendar) else None
        # Nobody is there to say where the day stands now.
        table = marked(day.table, None) if day is not None else None
        return Sight(title, detail, table=table, day=day.day if day else "", main=main, last=last)


def _today(day: DayView) -> Sight:
    quieted = day.quieted
    held = quieted is not None and quieted.kind != "quiet"
    also = ""
    if held and day.hide_words:
        # The title says that Cortex is paused, and not why everything else is missing.
        also = " ".join(LOOKED_ON)
    elif quieted is not None and not held:
        also = sentence(quieted.title)
    return Sight(
        day.title, f"{day.detail} {also}".strip(),
        goal=None if held or day.hide_words else day.title if day.title_is_goal else "",
        recent_goals=tuple(goal for goal in day.recent_goals if goal != day.title),
        hears_goals=not day.hide_words,
        table=day.table, day=day.day, still=held, told=day.told, begin=day.begin,
        rows=day.pick_up, continue_from=day.continue_from or "",
        main="resume" if held else "pause",
        # A pause keeps nobody from going home. Only a day that is over can be left.
        last="quit" if quieted is not None and quieted.kind == "day" else "end",
    )


# -- what of a document still holds -----------------------------------------


def _day_at(now: int, calendar: Calendar) -> str:
    return day_of(now, calendar).isoformat()


def _as_of(day: DayView, now: int, calendar: Calendar) -> DayView:
    """Cortex tells the day anew when something changes, and every minute while somebody works.
    So whoever comes back from lunch, or in the morning, sees one that is as old as the break.
    """

    if day.day != _day_at(now, calendar):
        day = _anew(day, now, calendar)
    return day.model_copy(update={"table": marked(day.table, now)})


def _anew(day: DayView, now: int, calendar: Calendar) -> DayView:
    """What Cortex would tell now if it were asked: another day has begun, and there is nothing
    in it yet. A pause may go on from yesterday, and so may quiet."""

    held, table = day.quieted, day.table
    if held is not None and held.until is not None and held.until <= now:
        held = None
    return compose_day(Facts(
        now=now,
        macs=[MacLane(str(at), lane.label, here=lane.here) for at, lane in enumerate(table.lanes)],
        stays=[Stay(str(stroke.lane), stroke.start, stroke.end) for stroke in table.strokes],
        quieted=_told_now(held, now, calendar) if held is not None else None,
        pick_up=day.pick_up, continue_from=day.continue_from,
        hide_words=day.hide_words, recent_goals=day.recent_goals,
    ), calendar, rev=day.rev)


def _told_now(held: Quieted, now: int, calendar: Calendar) -> Quieted:
    """Yesterday it was "until tomorrow at 9:00". Where it came from is no news any more."""

    return tell_quiet(Pause(held.kind, now, held.until), now, calendar)


__all__ = [
    "END_OF_DAY", "IN_VAIN", "PAUSES", "QUESTION", "RESUME", "STOPS_WITHIN_MS", "UNTIL_I_SAY",
    "Latest", "Press", "Sight",
]
