"""Everything a day is made of, before it has words and a drawing."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from cortex.libs.schemas.views import PickUp, Quieted


@dataclass(frozen=True, slots=True)
class Stay:
    """The person was at a Mac, by its id."""

    mac: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class Reading:
    """How undivided the five minutes up to ``at`` were at this Mac.

    1 is one thing, and 0.5 is in the middle of real work. ``at`` is a whole multiple of
    five minutes. Where Cortex cannot tell there is no reading.
    """

    at: int
    undivided: float


@dataclass(frozen=True, slots=True)
class Stretch:
    """A part of the day at this Mac that something can be said about."""

    start: int
    end: int
    what: str = ""
    """If it was hard going, what says so: 'the same error'. How long that was, the stretch says."""


@dataclass(frozen=True, slots=True)
class Begin:
    """Where tomorrow could begin."""

    id: str
    place: str
    """'parser.py, line 88'."""
    chosen: bool = False


@dataclass(frozen=True, slots=True)
class MacLane:
    id: str
    label: str
    here: bool = False
    gone: bool = False
    """It is linked no longer, and drawn only on the days on which it was used."""


@dataclass(frozen=True, slots=True)
class Facts:
    """Everything the day is made of."""

    now: int
    macs: Sequence[MacLane]
    stays: Sequence[Stay]
    marks: Sequence[tuple[str, int]] = ()
    goal: str = ""
    goal_since: int = 0
    goal_before: Stretch | None = None
    """When they were last on the same goal, earlier today or on an earlier day. It is as long as
    that was all in all, and ends when that did."""
    goal_written: bool = True
    """Otherwise it holds only as long as Cortex runs."""
    quieted: Quieted | None = None
    stopped: int | None = None
    """When they paused Cortex or ended the day, as long as that holds."""
    pick_up: Sequence[PickUp] = ()
    continue_from: str | None = None
    begin: Begin | None = None
    hide_words: bool = False
    recent_goals: Sequence[str] = ()
    readings: Sequence[Reading] = ()
    """Like the two below they belong to this Mac and are never told to another."""
    pieces: Sequence[Stretch] = ()
    """Time with one thing, from a quarter of an hour on. The last may still go on."""
    hard: Sequence[Stretch] = ()
    asides: Sequence[Stretch] = ()
    """Films, chat, mail and news. They were at the Mac, and not on their goal."""
    estimated: bool = True
    """Otherwise nobody can say that a stretch was different."""

    @property
    def is_over(self) -> bool:
        """They have ended the day."""

        return self.quieted is not None and self.quieted.kind == "day"
