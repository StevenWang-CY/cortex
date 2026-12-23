"""What became of what Cortex said, and what it has stopped speaking about."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from cortex.libs.schemas.views import Silence, SpokenView
from cortex.services.presentation.words import Calendar, count


@dataclass(frozen=True, slots=True)
class Silent:
    """Nobody took it up so often in a row, so nothing is said about it for a while."""

    reason: str
    until: int
    passed: int


@dataclass(frozen=True, slots=True)
class Spoken:
    """The last four weeks. A break that was offered is not among them."""

    times: int = 0
    taken: int = 0
    silent: Sequence[Silent] = ()


def tell_spoken(spoken: Spoken, now: int, calendar: Calendar, *, rev: int) -> SpokenView:
    return SpokenView(
        rev=rev, text=_sum(spoken),
        silent=tuple(
            Silence(reason=one.reason, line=_silence(one, now, calendar), label="Speak again")
            for one in spoken.silent
        ),
    )


def _sum(spoken: Spoken) -> str:
    """A fact, and no praise: neither many nor few of them are good."""

    if not spoken.times:
        return ""
    said = f"In the last four weeks Cortex spoke {_often(spoken.times)}"
    if spoken.times == 1:
        return f"{said}, and you {'took it up' if spoken.taken else 'let it pass'}."
    if not spoken.taken:
        return f"{said}. You took none of it up."
    often = "each time" if spoken.taken == spoken.times else _often(spoken.taken)
    return f"{said}, and you took it up {often}."


def _silence(one: Silent, now: int, calendar: Calendar) -> str:
    return f"Silent until {calendar.until_day(one.until, now)}. You let it pass {_often(one.passed)} in a row."


def _often(times: int) -> str:
    return {1: "once", 2: "twice"}.get(times) or count(times, "time")


__all__ = ["Silent", "Spoken", "tell_spoken"]
