"""The page "Camera": whether it is open and why, what it tells of this moment, and what to choose.

It says what is there to be seen, and has no word for what somebody feels.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from cortex.libs.schemas.views import CameraChoice, CameraView, LookRow, SeenRow
from cortex.services.presentation.seen_day import SeenFacts, compose_seen
from cortex.services.presentation.words import Calendar, count

Closed = Literal["", "off", "away", "rests", "refused", "unseen", "dark", "film"]
"""Why it is closed although it may look while they work. Empty: it is open, or about to be."""

_CLOSED: dict[Closed, tuple[str, str]] = {
    "": ("The camera opens.", "It takes a moment."),
    "away": ("The camera is closed.", "It opens in a moment, now that you are here."),
    "rests": ("The camera rests.", "On battery it opens for one minute in five."),
    "unseen": ("The camera doesn’t see you.", "Is it the right one? It tries again in a while."),
    "dark": ("It is too dark for the camera.", "It tries again in a while."),
    "film": ("The camera is closed.", "Nobody wants its light beside a film."),
}
_FORBIDDEN = "macOS doesn’t let Cortex use the camera."


@dataclass(frozen=True, slots=True)
class Look:
    """What there is to say about the camera, whether or not anything is switched on."""

    on: bool = False
    """It may look now and then whether they are there."""
    asked: bool = True
    """macOS has asked the person already."""
    allowed: bool = True
    times: int = 0
    last: int | None = None
    """How often it looked today, and when last."""
    cameras: Sequence[tuple[str, str]] | None = None
    """Name for macOS, name for a person. That of this Mac comes first. ``None`` until macOS has
    said which there are."""
    used: str = ""
    """The one that it looks with. None, if this Mac has none of its own and nobody has chosen."""


@dataclass(frozen=True, slots=True)
class CameraFacts:
    now: int
    paused: bool = False
    look: Look = Look()
    at_work: bool = False
    """It is to be open while they work."""
    is_open: bool = False
    closed: Closed = ""
    why: str = ""
    """What stands against it, as a sentence, if that is "refused"."""
    there: bool | None = None
    """Somebody is to be seen."""
    looks_away: bool | None = None
    """They look at no screen. ``None`` as long as nobody knows where the screens are."""
    pulse: float | None = None
    breathing: float | None = None
    today: SeenFacts | None = None


def compose_camera(facts: CameraFacts, calendar: Calendar, *, rev: int) -> CameraView:
    title, text = _now(facts, calendar)
    is_open = facts.at_work and facts.is_open and not facts.paused
    return CameraView(
        rev=rev, title=title, text=text, open=is_open,
        seen=_seen(facts) if is_open else (), look=_look(facts),
        # What a minute would tell, it tells all the while.
        minute=not facts.at_work and not facts.paused and facts.look.cameras != (),
        today=None if facts.today is None else compose_seen(facts.today, calendar),
    )


def _now(facts: CameraFacts, calendar: Calendar) -> tuple[str, str]:
    look = facts.look
    if look.cameras is not None and not look.cameras:
        return "This Mac has no camera.", ""
    if facts.paused:
        return "The camera is closed.", "Cortex is paused."
    if facts.at_work:
        if facts.is_open:
            return "The camera is open.", "It closes when you leave, on a call, and when you pause Cortex."
        if not look.allowed:
            return "The camera is closed.", ""  # Why, stands at the switch, with what helps.
        if facts.closed == "refused":
            return "The camera is closed.", facts.why
        return _CLOSED.get(facts.closed, _CLOSED["away"])
    if look.on and look.allowed:
        return "The camera looks now and then.", _looked(look, facts.now, calendar)
    return "The camera is closed.", "It opens only when you ask for it."


def _looked(look: Look, now: int, calendar: Calendar) -> str:
    if not look.times or look.last is None:
        return "It hasn’t looked today."
    times = {1: "once", 2: "twice"}.get(look.times, count(look.times, "time"))
    return f"It has looked {times} today, last {calendar.when(look.last, now)}."


def _seen(facts: CameraFacts) -> tuple[SeenRow, ...]:
    """What is not known is left out, but for whether anybody is there."""

    if not facts.there:
        said = "not to be seen" if facts.there is False else "not to be seen yet"
        return (SeenRow(name="You", said=said),)
    where = {None: "here", False: "looking at the screen", True: "looking elsewhere"}[facts.looks_away]
    rows = [SeenRow(name="You", said=where)]
    rows += (
        SeenRow(name=name, said="—" if value is None else f"{round(value)} a minute")
        for name, value in (("Pulse", facts.pulse), ("Breathing", facts.breathing))
    )
    return tuple(rows)


def _look(facts: CameraFacts) -> LookRow:
    look = facts.look
    if look.cameras is not None and not look.cameras:
        return LookRow(there=False)
    note, allow = "", ""
    if not look.asked:
        note = "macOS will ask you first."
    elif not look.allowed:
        note, allow = _FORBIDDEN, "Open System Settings"
    # One that is not this Mac's own is looked with only if somebody has chosen it.
    cameras = look.cameras or ()
    if len(cameras) == 1 and look.used:
        cameras = ()
    return LookRow(
        note=note, allow=allow,
        cameras=tuple(CameraChoice(id=id, name=name, chosen=id == look.used) for id, name in cameras),
    )


__all__ = ["CameraFacts", "Closed", "Look", "compose_camera"]
