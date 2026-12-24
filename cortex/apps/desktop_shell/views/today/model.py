"""What there is to say about today at one moment, worked out without Qt.

Cortex composes the day, words included. What is added here is what it cannot say itself:
that it is not there, that nobody has told anything since yesterday, and what time it is by now.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Literal

from cortex.apps.desktop_shell.views.now import (
    QUIT,
    STARTING,
    STOPPING,
    Away,
    Remedy,
    is_held,
    is_over,
    marked,
    unheard,
)
from cortex.libs.schemas.views import DayView, PauseAct, PickUp, Quieted, Timetable
from cortex.link.shared import Pause
from cortex.services.presentation.day import QUESTION, compose_day
from cortex.services.presentation.facts import Facts, MacLane, Stay
from cortex.services.presentation.quieted import tell_quiet
from cortex.services.presentation.words import LOOKED_ON, Calendar, sentence

Press = Literal["pause", "resume", "end", "speak"]
"""What changes the day, or ends the quiet. The next document answers it."""
Last = Literal["end", "quit"]
"""What stands at the end of all: to end the day, or to leave what does not go on any more."""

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

NOT_YET: Final = "No suggestions yet."
"""Beside the button that changes it."""

IN_VAIN: Final[Mapping[Press, str]] = MappingProxyType({
    "pause": "Cortex didn’t answer. It is not paused.",
    "resume": "Cortex didn’t answer. It has not resumed.",
    "end": "Cortex didn’t answer. The day goes on.",
    "speak": "Cortex didn’t answer. It is still quiet.",
})
"""What is said about a press that nobody has answered: what is still so."""


@dataclass(frozen=True, slots=True)
class Sight:
    """What there is to see at one moment."""

    title: str
    """The goal, the question what it is, or a short sentence."""
    detail: str
    goal: str | None = None
    """The goal there is, "" if there is none, and ``None`` while nobody can set one."""
    asks: bool = False
    """The title is that question."""
    quiet: str = ""
    """That Cortex says nothing by itself just now, and until when."""
    can_speak: bool = False
    """Somebody has asked for that, and can end it."""
    lacks_company: bool = False
    """It has nothing to say, because no browser and no editor was ever connected."""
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
    """The first thing to press about all this."""
    remedies: tuple[Remedy, ...] = ()
    """What helps while Cortex is not there, but for ``last``."""
    last: Last | None = None
    to_quit: str = QUIT
    """What stands on that if it is "quit", and in the menu always."""


class Heard:
    """What was told last. Documents come late, twice, and from before a break of the line."""

    def __init__(self) -> None:
        self.away: Away | None = STARTING
        self.day: DayView | None = None
        self.alone = False
        """Nobody could ever tell Cortex which page or file is in front of somebody."""
        self._rev = -1

    def hear_day(self, day: DayView) -> None:
        """An older document says nothing about now."""

        if day.rev >= self._rev:
            self.day, self._rev = day, day.rev

    def hear_away(self, away: Away | None) -> None:
        """``None``: Cortex is there. One that has been away counts its documents anew."""

        if away is not None:
            self._rev = -1
        self.away = away

    @property
    def is_leaving(self) -> bool:
        """Somebody has quit already."""

        return self.away == STOPPING

    def sight(self, now: int, calendar: Calendar) -> Sight:
        """``now`` in Unix milliseconds."""

        if self.away is None and self.day is not None:
            return _today(_as_of(self.day, now, calendar), alone=self.alone)
        # Until the first document has come, it is as good as starting.
        away = self.away or STARTING
        day = self.day if self.day is not None and not is_over(self.day, now) else None
        # Nobody is there to say where the day stands now.
        table = unheard(day.table) if day is not None else None
        return Sight(
            away.title, away.text, table=table, day=day.day if day else "",
            remedies=tuple(remedy for remedy in away.remedies if remedy != "quit"),
            last="quit" if away.remedies else None, to_quit=away.to_quit,
        )


def _today(day: DayView, *, alone: bool) -> Sight:
    quieted = day.quieted
    held = is_held(day)
    lacks_company = alone and quieted is None
    over = quieted is not None and quieted.kind == "day"
    # A title that says that Cortex is paused does not say why everything else is missing.
    why = LOOKED_ON[0] if held and day.hide_words else ""
    return Sight(
        day.title, f"{day.detail} {why}".strip(),
        goal=None if held or day.hide_words else day.title if day.title_is_goal else "",
        asks=day.asks,
        quiet=NOT_YET if lacks_company else sentence(quieted.title) if quieted is not None and not held else "",
        can_speak=quieted is not None and not held and quieted.by_hand,
        lacks_company=lacks_company,
        recent_goals=tuple(goal for goal in day.recent_goals if goal != day.title),
        hears_goals=not day.hide_words,
        table=day.table, day=day.day, still=held, told=day.told, begin=day.begin,
        rows=day.pick_up, continue_from=day.continue_from or "",
        main="resume" if held else "pause",
        # A pause keeps nobody from going home. Only a day that is over can be left.
        last="quit" if over else "end",
    )


# -- what of a document still holds -----------------------------------------


def _as_of(day: DayView, now: int, calendar: Calendar) -> DayView:
    """Cortex tells the day anew when something changes, and every minute while somebody works.
    So whoever comes back from lunch, or in the morning, sees one that is as old as the break.
    """

    if is_over(day, now):
        day = _anew(day, now, calendar)
    return day.model_copy(update={"table": marked(day.table, now, held=is_held(day))})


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
        stopped=(table.now or 0) if held is not None and held.kind != "quiet" else None,
        pick_up=day.pick_up, continue_from=day.continue_from,
        hide_words=day.hide_words, recent_goals=day.recent_goals,
    ), calendar, rev=day.rev)


def _told_now(held: Quieted, now: int, calendar: Calendar) -> Quieted:
    """Yesterday it was "until tomorrow at 9:00". Where it came from is no news any more."""

    return tell_quiet(Pause(held.kind, now, held.until), now, calendar, by_hand=held.by_hand)


__all__ = [
    "END_OF_DAY", "IN_VAIN", "NOT_YET", "PAUSES", "QUESTION", "RESUME", "UNTIL_I_SAY", "Last", "Heard", "Press",
    "Sight",
]
