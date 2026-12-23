"""What the last weeks have in common, in words, with the one thing to do about it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from cortex.libs.schemas.views import Finding
from cortex.services.presentation.words import Calendar, count, number, sentence


@dataclass(frozen=True, slots=True)
class DeepestHours:
    """Two hours of the day in which somebody is with one thing more than in the others."""

    first: int
    last: int
    """Hours from 0 to 24."""
    on: int
    of: int
    """On so many of so many days."""
    state: Literal["found", "kept", "no better"] = "found"
    """``kept``: Cortex says nothing then. ``no better``: it has, for weeks, and they are as
    deep as they were before."""


def tell_hours(hours: DeepestHours, calendar: Calendar) -> Finding:
    span = f"{calendar.of_day(hours.first)} to {calendar.of_day(hours.last)}"
    name = f"hours:{hours.first}-{hours.last}:{hours.state}"
    if hours.state == "no better":
        return Finding(
            id=name, title=f"{span} is as deep as before.",
            text="Cortex has said nothing then for three weeks. It made no difference.",
            act="let_go", label="Undo",
        )
    kept = hours.state == "kept"
    days = "every one" if hours.on == hours.of else number(hours.on)
    return Finding(
        id=name, title=f"{span} is your deepest time.",
        text="Cortex says nothing then." if kept
        else sentence(f"on {days} of the last {count(hours.of, 'working day')}"),
        act="let_go" if kept else "keep", label="Undo" if kept else "Keep it quiet",
    )
