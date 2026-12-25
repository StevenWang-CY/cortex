"""What stands where days are missing, or what one of them was made of. No Qt."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from cortex.apps.desktop_shell.views.now import Away, Remedy
from cortex.services.presentation.words import LOOKED_ON

_AGAIN: Final = "Try again"
_NO_ANSWER: Final = "Cortex didn’t answer."
_LINE_ONLY: Final = "What you were on can’t be shown."


@dataclass(frozen=True, slots=True)
class Why:
    """Why something is not here, and what to press about it. Empty if there is nothing to say."""

    title: str = ""
    detail: str = ""
    act: str = ""
    remedies: tuple[Remedy, ...] = ()
    """What helps, if it is because Cortex is not there."""
    waits: bool = False
    """Somebody was asked. What was pressed for that stays where it is, and keeps still."""


NOTHING: Final = Why()
_MOMENT: Final = Why("One moment.", waits=True)


def about_days(
    away: Away | None, *, any_days: bool, more: bool, missing: bool, long: bool, in_vain: bool
) -> Why:
    """Below the last day, or in place of them all.

    ``more``: there are earlier ones. ``missing``: some were asked for and are not there yet,
    already for a ``long`` time. ``in_vain``: nobody has answered.
    """

    if away is not None:
        if not any_days:
            return Why(away.title, away.text, remedies=away.remedies)
        if not more:
            return NOTHING
        return Why("There are earlier days.", "They come as soon as Cortex runs.", remedies=away.remedies)
    if missing and long:
        return _MOMENT
    if in_vain:
        return Why(_NO_ANSWER, act=_AGAIN)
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
        return Why(away.title, _LINE_ONLY, remedies=away.remedies)
    if long:
        return _MOMENT
    if in_vain:
        return Why(_NO_ANSWER, _LINE_ONLY, _AGAIN)
    if failed:
        return Why("Cortex couldn’t read this day.", _LINE_ONLY, _AGAIN)
    return NOTHING


__all__ = ["NOTHING", "Why", "about_a_day", "about_days"]
