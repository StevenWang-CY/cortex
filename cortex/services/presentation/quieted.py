"""That Cortex is paused, or keeps its suggestions to itself, in words."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from cortex.libs.schemas.views import Quieted
from cortex.link.shared import Pause
from cortex.services.presentation.words import HOUR_MS, Calendar

NOTHING: Final = "Nothing is measured or suggested."


def tell_quiet(
    pause: Pause, now: int, calendar: Calendar,
    *, written: bool = True, by_hand: bool = True, is_a_break: bool = False,
) -> Quieted:
    """``pause.by`` is what the person calls the Mac it was made on, if it is another. One that is
    not ``written`` down ends with Cortex, and every surface shows the title. ``by_hand``: somebody
    has asked for it, and it is none of the quiet hours of their week. ``is_a_break``: they have
    taken one, and it is quiet for that reason."""

    ends = [] if pause.until is None else [f"until {_end(pause.until, now, calendar)}"]
    if not written:
        ends.append("until Cortex is started again")
    how_long = f" {', or '.join(ends)}" if ends else ""
    where = f"From {pause.by}, {calendar.when(pause.since, now)}." if pause.by else ""
    if pause.kind == "day":
        title = "Done for today" if written else "Done for today, or until Cortex is started again"
        return Quieted(kind="day", until=pause.until, title=title, detail=where)
    if pause.kind == "quiet":
        title = f"{'A break' if is_a_break else 'No suggestions'}{how_long}"
        return Quieted(
            kind="quiet", until=pause.until, title=title, detail=where, by_hand=by_hand
        )  # fmt: skip
    return Quieted(
        kind="pause", until=pause.until, title=f"Paused{how_long}",
        detail=f"{where} {NOTHING}".strip(),
    )  # fmt: skip


def tell_apart(macs: Sequence[str], since: int, now: int, calendar: Calendar) -> Quieted:
    """Nobody can tell whether another Mac speaks, so this one keeps its suggestions to itself."""

    who = macs[0] if len(macs) == 1 else "your other Macs"
    when = calendar.when(since, now).removeprefix("at ")
    return Quieted(kind="quiet", title=f"Quiet: can’t reach {who} since {when}")


def tell_locked() -> Quieted:
    """The same, because this Mac cannot get at its keys. That is something they can change."""

    return Quieted(
        kind="quiet", title="Quiet until the keychain is unlocked",
        detail="Without it Cortex can’t tell which of your Macs may speak.",
    )  # fmt: skip


def _end(until: int, now: int, calendar: Calendar) -> str:
    """The time alone, if it is still today by the calendar, or soon."""

    clock = calendar.clock(until)
    today = calendar.moment(until).date() == calendar.moment(now).date()
    return clock if today or until - now < 12 * HOUR_MS else f"tomorrow at {clock}"


__all__ = ["NOTHING", "tell_apart", "tell_locked", "tell_quiet"]
