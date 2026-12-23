"""What stands where days are missing, or what one of them was made of. No Qt."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from cortex.apps.desktop_shell.views.now import Running, while_away
from cortex.services.presentation.words import LOOKED_ON

_START: Final = "Start Cortex"
_AGAIN: Final = "Try again"
_NO_ANSWER: Final = "Cortex didn’t answer."
_LINE_ONLY: Final = "The line above is right. What you were on is missing here."


@dataclass(frozen=True, slots=True)
class Why:
    """Why something is not here, and what to press about it. Empty if there is nothing to say."""

    title: str = ""
    detail: str = ""
    act: str = ""
    waits: bool = False
    """Somebody was asked. What was pressed for that stays where it is, and keeps still."""


NOTHING: Final = Why()
_MOMENT: Final = Why("One moment.", waits=True)


@dataclass(frozen=True, slots=True)
class Away:
    """Cortex is not there, and this is said about it."""

    title: str
    text: str
    can_start: bool

    @property
    def act(self) -> str:
        return _START if self.can_start else ""


def away_while(running: Running, title: str = "", text: str = "") -> Away | None:
    """``None`` if it is there. ``title`` and ``text`` say why it could not be started or
    stopped, if so."""

    said = while_away(running, title, text)
    return None if said is None else Away(*said, can_start=running == "stopped")


def about_days(
    away: Away | None, *, any_days: bool, more: bool, missing: bool, long: bool, in_vain: bool
) -> Why:
    """Below the last day, or in place of them all.

    ``more``: there are earlier ones. ``missing``: some were asked for and are not there yet,
    already for a ``long`` time. ``in_vain``: nobody has answered.
    """

    if away is not None:
        if not any_days:
            return Why(away.title, away.text, away.act)
        return Why("There are earlier days.", "They come as soon as Cortex runs.", away.act) if more else NOTHING
    if missing and long:
        return _MOMENT
    if in_vain:
        return Why(_NO_ANSWER, "Ask again in a moment.", _AGAIN)
    if not any_days and not missing:
        return Why("Nothing yet.", "Your days will be listed here.")
    return NOTHING


def about_a_day(
    away: Away | None, *, watched: bool, told: bool, failed: bool, long: bool, in_vain: bool
) -> Why:
    """In place of what an opened day was made of.

    ``told``: it is known, if only from a minute ago, which is better than nothing.
    ``failed``: Cortex has said that it cannot read it. What the error is called is for
    Diagnostics.
    """

    if watched:
        return Why(*LOOKED_ON)
    if told:
        return NOTHING
    if away is not None:
        return Why(away.title, _LINE_ONLY, away.act)
    if long:
        return _MOMENT
    if in_vain:
        return Why(_NO_ANSWER, _LINE_ONLY, _AGAIN)
    if failed:
        return Why("Cortex couldn’t read this day.", _LINE_ONLY, _AGAIN)
    return NOTHING


__all__ = ["NOTHING", "Away", "Why", "about_a_day", "about_days", "away_while"]
