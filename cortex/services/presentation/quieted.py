"""That Cortex is paused, or keeps its suggestions to itself, in words."""

from __future__ import annotations

from cortex.libs.schemas.views import Quieted
from cortex.link.shared import Pause
from cortex.services.presentation.words import HOUR_MS, Calendar

_NOTHING = "Nothing is measured or suggested."


def tell_quiet(pause: Pause, now: int, calendar: Calendar) -> Quieted:
    """``pause.by`` is what the person calls the Mac it was made on, if it is another."""

    ends = "" if pause.until is None else f" until {_end(pause.until, now, calendar)}"
    where = f"From {pause.by}, {calendar.when(pause.since, now)}." if pause.by else ""
    if pause.kind == "day":
        return Quieted(kind="day", until=pause.until, title="Done for today", detail=where)
    if pause.kind == "quiet":
        return Quieted(kind="quiet", until=pause.until, title=f"No suggestions{ends}", detail=where)
    return Quieted(
        kind="pause", until=pause.until, title=f"Paused{ends}",
        detail=f"{where} {_NOTHING}".strip(),
    )  # fmt: skip


def _end(until: int, now: int, calendar: Calendar) -> str:
    """The time alone, if it is still today by the calendar, or soon."""

    clock = calendar.clock(until)
    today = calendar.moment(until).date() == calendar.moment(now).date()
    return clock if today or until - now < 12 * HOUR_MS else f"tomorrow at {clock}"


__all__ = ["tell_quiet"]
