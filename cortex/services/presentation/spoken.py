"""What became of what Cortex said, and what it has stopped speaking about."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from cortex.libs.schemas.views import Silence, SpokenView
from cortex.services.presentation.words import Calendar, count


@dataclass(frozen=True, slots=True)
class Silent:
    """Nobody took it up several times in a row, so nothing is said about it for a while."""

    reason: str
    until: int


@dataclass(frozen=True, slots=True)
class Spoken:
    """The last four weeks: whatever Cortex has said of itself, breaks included."""

    times: int = 0
    taken: int = 0
    silent: Sequence[Silent] = ()


def tell_spoken(spoken: Spoken, now: int, calendar: Calendar, *, rev: int) -> SpokenView:
    return SpokenView(
        rev=rev, text=_sum(spoken),
        silent=tuple(
            Silence(
                reason=one.reason, line=f"Silent until {calendar.until_day(one.until, now)}.",
                label="Speak again",
            )
            for one in spoken.silent
        ),
    )  # fmt: skip


def _sum(spoken: Spoken) -> str:
    """A fact. Neither many nor few of them are good, and nobody is told what they let pass."""

    if not spoken.times:
        return ""
    said = f"In the last four weeks Cortex spoke {_often(spoken.times)}"
    if not spoken.taken:
        return f"{said}."
    often = "" if spoken.times == 1 else _often(spoken.taken)
    if spoken.taken == spoken.times > 1:
        often = "each time"
    return f"{said}, and you took it up {often}".rstrip() + "."


def _often(times: int) -> str:
    return {1: "once", 2: "twice"}.get(times) or count(times, "time")


__all__ = ["Silent", "Spoken", "tell_spoken"]
