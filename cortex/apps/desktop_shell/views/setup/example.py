"""A day to look at, for whoever has none yet."""

from __future__ import annotations

from typing import Final

from cortex.libs.schemas.views import Lane, Mark, Stroke, Tick, Timetable, Underline

_HOUR: Final = 3_600_000
_IN_ONE_PIECE: Final = (0, 0, 0, 8, 28, 55, 80, 95, 100, 100, 100, 95, 82, 60, 34, 12, 0, 0, 0)
"""How heavy the line is where somebody stayed with one thing: it comes slowly and goes slowly."""


def _at(hour: float) -> int:
    return round(hour * _HOUR)


def example_day() -> Timetable:
    """On two Macs, from half past eight to twenty to six. It is over, so there is no marker."""

    return Timetable(
        start=_at(8), end=_at(18),
        ticks=tuple(Tick(at=_at(hour), label=str(hour)) for hour in range(8, 19, 2)),
        lanes=(Lane(label="One Mac", here=True), Lane(label="Another")),
        strokes=(
            Stroke(lane=0, start=_at(8.53), end=_at(10.25)),
            Stroke(lane=0, start=_at(10.48), end=_at(10.9)),
            Stroke(lane=1, start=_at(11.35), end=_at(12.7)),
            Stroke(lane=1, start=_at(13.0), end=_at(13.6)),
            Stroke(lane=0, start=_at(14.0), end=_at(17.67), weight=_IN_ONE_PIECE),
        ),
        underlined=(
            Underline(lane=1, start=_at(11.7), end=_at(12.2), text="the same error"),
        ),
        marks=(Mark(lane=1, at=_at(12.0)), Mark(lane=0, at=_at(15.0))),
        spoken=(
            "An example: a day on two Macs, from half past eight to twenty to six. It goes over to"
            " the other Mac at eleven and comes back at two. Cortex spoke at twelve and at three."
        ),
    )


__all__ = ["example_day"]
