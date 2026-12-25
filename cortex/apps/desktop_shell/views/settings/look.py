"""What a minute with the camera has told, in words. No Qt.

The daemon sends a ``LookView``: the numbers, how sure each is, and a few words for why there is
none. Here they become something to read. Nothing is judged, and nothing is kept.
"""

from __future__ import annotations

from typing import Final

from cortex.libs.schemas.realtime import LookView, Measured
from cortex.services.presentation.hours import day_of
from cortex.services.presentation.words import Calendar

_SURE: Final = 0.9
_WHY: Final = {
    "too dark": "it was too dark",
    "too short": "it was too short",
    "no face": "your face was not in the picture",
    "no shoulders": "your shoulders were not in the picture",
    "not sure": "it was not clear enough",
}
"""The words of the reading that make no sentence yet. "You moved" does."""


def pulse(found: Measured) -> str:
    """"72 a minute, sure", or "could not be read: you moved".

    Of somebody whose pulse can hardly be read, one that looks sure is too often wrong. So it is
    only a first reading until another look has found nearly the same.
    """

    return _said(found, _how_sure(found) if found.witnessed else "a first reading")


def breathing(found: Measured) -> str:
    return _said(found, _how_sure(found))


def _how_sure(found: Measured) -> str:
    return "sure" if found.sure >= _SURE else "fairly sure"


def _said(found: Measured, how: str) -> str:
    if found.value is None:
        why = _WHY.get(found.why, found.why)
        return f"could not be read: {why}" if why else "could not be read"
    return f"{round(found.value)} a minute, {how}"


def when(look: LookView, now: int, calendar: Calendar) -> str:
    """Of today, or nothing: what was read yesterday is not shown any more."""

    if look.at is None or day_of(look.at, calendar) != day_of(now, calendar):
        return ""
    at, nothing = calendar.clock(look.at), look.pulse.value is None and look.breathing.value is None
    return f"Tried at {at}" if nothing else f"Read at {at}. None of it is medical."


def left(milliseconds: int) -> str:
    """How long the camera stays open. A second that has begun counts."""

    seconds = -(-milliseconds // 1000)
    return f"{seconds} {'second' if seconds == 1 else 'seconds'} left"


__all__ = ["breathing", "left", "pulse", "when"]
