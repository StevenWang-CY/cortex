"""What every view knows better than the latest document: whether Cortex is there at all, and
what time it is by now. No Qt."""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Final, Literal

from cortex.libs.schemas.views import DayView, Timetable
from cortex.services.presentation.words import MINUTE_MS

Running = Literal["starting", "running", "stopping", "stopped"]


Kind = Literal[
    "stopped", "slow", "newer", "unreadable", "full", "rights", "taken",
    "already", "no window", "other account", "no answer", "unknown",
]
"""Why it is not there. The four about another Cortex on this Mac follow one another: "already" at
once, and one of the others when that one has answered, or has not."""
Remedy = Literal["start", "again", "newest", "show", "anew", "log", "quit"]
"""What somebody can press then. To start it "again" is to try once more what has failed."""


@dataclass(frozen=True, slots=True)
class Trouble:
    """Nobody here wanted that it is not there."""

    kind: Kind
    what: str = ""
    """The time on the clock at which it has "stopped", what of its own is "taken" ("port 9472", or
    nothing if it is its database), or the folder without "rights"."""
    log: bool = True
    """There is one, and it can be shown."""


@dataclass(frozen=True, slots=True)
class Away:
    """What is said while Cortex is not there, and what helps, the best first. Every page says the
    same, and offers the same."""

    title: str
    text: str
    remedies: tuple[Remedy, ...] = ()


STARTING: Final = Away("Starting Cortex.", "This takes a few seconds.")
STOPPING: Final = Away("Stopping Cortex.", "It puts things away first.")
_TROUBLES: Final[Mapping[Kind, Away]] = MappingProxyType({
    "stopped": Away(
        "Cortex has stopped.", "Your day is kept up to {}. Start it to go on.", ("start", "log")
    ),
    "slow": Away("Cortex is still starting.", "This usually takes a few seconds.", ("log", "quit")),
    "newer": Away(
        "Your days are from a newer Cortex.", "Nothing was changed. The newest one can read them.",
        ("newest",),
    ),
    "unreadable": Away(
        "Cortex can’t read what it has kept.", "The file is damaged. Nothing in it was changed.",
        ("show", "anew"),
    ),
    "full": Away("The disk is full.", "Make some room, then try again.", ("again",)),
    "rights": Away(
        "Cortex can’t write to its folder.", "It is {}, and this account may not write there.",
        ("again", "show"),
    ),
    "taken": Away("Cortex didn’t start.", "Another program uses {}, which it needs.", ("again",)),
    "already": Away("Cortex is already running.", ""),
    "no window": Away(
        "Cortex is already running.", "It has no window. Quit it first, then start this one.", ("again",)
    ),
    "other account": Away("Cortex is already running.", "Another account of this Mac has it open.", ("again",)),
    "no answer": Away("Cortex is already running.", "It does not answer.", ("again",)),
    "unknown": Away("Cortex didn’t start.", "Its log says what happened.", ("again", "log")),
})


def away(running: Running, trouble: Trouble | None = None) -> Away | None:
    """``None`` while it is there."""

    if running == "running":
        return None
    if trouble is None:
        return STARTING if running == "starting" else STOPPING
    said = _TROUBLES[trouble.kind]
    text = said.text.format(trouble.what or "its database")
    if trouble.log:
        return replace(said, text=text)
    return Away(
        said.title, "" if trouble.kind == "unknown" else text,
        tuple(remedy for remedy in said.remedies if remedy != "log"),
    )


def this_moment() -> int:
    """In Unix milliseconds, as in every document."""

    return time.time_ns() // 1_000_000


def is_over(day: DayView, now: int) -> bool:
    """Cortex says until when the day is the one that somebody is at. If it has said nothing since,
    another one has begun."""

    return now >= (day.until or 0)


def is_held(day: DayView) -> bool:
    """Nothing is measured: somebody has paused Cortex, or ended the day."""

    return day.quieted is not None and day.quieted.kind != "quiet"


def marked(table: Timetable, now: int | None, *, held: bool = False) -> Timetable:
    """The line of a day with the marker at the present minute, however old the document is.

    ``now`` is ``None`` while Cortex isn't running: nobody can say then how the day stands. A
    day that is over has no marker, and in one that is ``held`` time stands still.
    """

    if table.now is None or held:
        return table
    there = now is not None and table.start <= now <= table.end
    minute = now - now % MINUTE_MS if now is not None and there else None
    return table.model_copy(update={"now": minute})


def unheard(table: Timetable) -> Timetable:
    """The line of a day while Cortex isn't there: nobody can say how the day stands, and nobody
    would hear what somebody says about it."""

    return marked(table, None).model_copy(update={"parts": ()})


__all__ = [
    "STARTING", "STOPPING", "Away", "Kind", "Remedy", "Running", "Trouble", "away", "is_held", "is_over",
    "marked", "this_moment", "unheard",
]
