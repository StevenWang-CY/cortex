"""What every view knows better than the latest document: whether Cortex is there at all, and
what time it is by now. No Qt."""

from __future__ import annotations

import time
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final, Literal

from cortex.libs.schemas.views import Timetable
from cortex.services.presentation.words import MINUTE_MS

Running = Literal["starting", "running", "stopping", "stopped"]

_AWAY: Final[Mapping[Running, tuple[str, str]]] = MappingProxyType({
    "starting": ("Starting Cortex.", "This takes a few seconds."),
    "stopping": ("Stopping Cortex.", "It puts things away first."),
    "stopped": ("Cortex isn’t running on this Mac.", "What it has kept is safe. Start it to carry on."),
})


def this_moment() -> int:
    """In Unix milliseconds, as in every document."""

    return time.time_ns() // 1_000_000


def while_away(running: Running, title: str = "", text: str = "") -> tuple[str, str] | None:
    """What is said while Cortex cannot say anything itself, or ``None`` if it is there.

    ``title`` and ``text`` come from whoever starts and stops it, if that has failed.
    """

    if running == "running":
        return None
    return (title, text) if title else _AWAY[running]


def marked(table: Timetable, now: int | None) -> Timetable:
    """The line of a day with the marker at the present minute, however old the document is.

    ``now`` is ``None`` while Cortex isn't running: nobody can say then how the day stands. A
    day that is over has no marker.
    """

    if table.now is None:
        return table
    there = now is not None and table.start <= now <= table.end
    minute = now - now % MINUTE_MS if now is not None and there else None
    return table.model_copy(update={"now": minute})


__all__ = ["Running", "marked", "this_moment", "while_away"]
