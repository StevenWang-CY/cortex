"""Whether somebody may be spoken to now.

Whoever has something to say asks here, and asks again right before it is shown. The
answer is a reason why not, or nothing. Nothing is lost by waiting: what is still true
later is noticed again later.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from math import inf
from typing import Protocol

from cortex.application.clock import Clock
from cortex.libs.ports.mac import Mac
from cortex.libs.ports.spending import Spending
from cortex.services.context_engine.known import what_is

AT_WORK = 3.0
"""Seconds since the last key, click or turn of the wheel. For less than that somebody is in
the middle of something. The pointer says nothing about it."""
APART = 10 * 60.0
"""Seconds between two cards at least, from when the first has gone."""


class Surroundings(Protocol):
    """What can be told of the moment from outside."""

    def on_a_call(self) -> bool:
        """The microphone is in use."""

    def presenting(self) -> bool:
        """Slides, a film or a call cover the display, or others see it too."""

    def hands(self) -> float:
        """Seconds since they did something last. Very many if nobody can tell."""


class Quiet(Protocol):
    @property
    def on(self) -> bool:
        """Nobody is to be spoken to."""


class MacSurroundings:
    """As the Mac tells them. ``since_hands`` says how long ago somebody used the keys, the
    buttons or the wheel, or ``None`` if nobody can tell.

    Many people work with their editor or their browser in full screen, so only another
    program that covers the display is one that must not be disturbed.
    """

    def __init__(self, mac: Mac, since_hands: Callable[[], float | None]) -> None:
        self._mac = mac
        self._since_hands = since_hands

    def on_a_call(self) -> bool:
        return self._mac.microphone_in_use()

    def presenting(self) -> bool:
        return self._mac.others_see_it() or (
            what_is(self._mac.in_front()) == "other" and self._mac.is_covered()
        )

    def hands(self) -> float:
        since = self._since_hands()
        return inf if since is None else since

    def watched(self) -> bool:
        """Others may see this screen. A call can share a window without macOS telling
        anybody, but then a microphone is in use."""

        return self._mac.others_see_it() or self.on_a_call()


@dataclass(frozen=True, slots=True)
class Closed:
    """Why nothing may be said now."""

    why: str
    soon: float | None = None
    """In so many seconds that may be over. ``None``: not before anybody looks again."""
    held: bool = False
    """Cortex is to be silent then, whatever they do. So this is no wait for a good moment."""


class Gate:
    """Asks everybody who could have something against it.

    ``spoke`` says how many seconds ago Cortex has said something last, on any of the person's
    Macs, or ``None`` if nobody knows of anything.

    ``asked_for`` is a break after so many minutes, which somebody has chosen to be told of. It
    keeps no distance to anything, and takes nothing from the limit of the hour. Whatever Cortex
    says of itself does both, a break that it offers now and then like everything else.
    """

    def __init__(
        self,
        clock: Clock,
        *,
        quiet: Quiet,
        spending: Spending,
        spoke: Callable[[], float | None],
        surroundings: Surroundings,
    ) -> None:
        self._clock = clock
        self._quiet = quiet
        self._spending = spending
        self._spoke = spoke
        self._surroundings = surroundings
        self._counted = -inf
        """When something counted as said last, or was still on the card. A study can draw that nobody
        hears of it."""

    def is_shown(self) -> None:
        """There is a card now, and the next one is not to come as soon as that goes."""

        self._counted = self._now()

    def closed(self, *, asked_for: bool = False) -> Closed | None:
        """Why not now, or ``None``. Asking takes nothing from any limit. Of several Macs only the one
        that somebody is at says anything, whoever has asked for it."""

        # What holds for long comes first. Whoever waits for the hands alone asks again soon.
        if self._quiet.on:
            return Closed("it is to be quiet", held=True)
        if not asked_for and self._since_spoke() < APART:
            return Closed("something was said a moment ago", held=True)
        verdict = self._spending.may_speak()
        if not verdict.may and not (asked_for and verdict.why == "enough"):
            return Closed(_WHY.get(verdict.why, verdict.why), held=True)
        hands = self._surroundings.hands()
        if hands < AT_WORK:
            return Closed("their hands are at work", soon=AT_WORK - hands)
        if self._surroundings.on_a_call():
            return Closed("they are on a call", held=True)
        if self._surroundings.presenting():
            return Closed("others see the display, or another program covers it", held=True)
        return None

    async def speak(self, kind: str, *, asked_for: bool = False) -> str | None:
        """The last question, directly before something is shown. After ``None`` it counts
        as said."""

        closed = self.closed(asked_for=asked_for)
        why = closed.why if closed is not None else None
        if why is None and not asked_for:
            if not (verdict := await self._spending.speak(kind)).may:
                why = _WHY.get(verdict.why, verdict.why)
        # It took a moment to write that down. A pause that was pressed meanwhile holds.
        if why is None and self._quiet.on:
            why = "it is to be quiet"
        if why is None:
            self._counted = self._now()
        return why

    def _since_spoke(self) -> float:
        known, counted = self._spoke(), self._now() - self._counted
        return counted if known is None else min(known, counted)

    def _now(self) -> float:
        """Seconds on a clock that is never set and goes on while the Mac sleeps."""

        return self._clock.continuous_ns() / 1_000_000_000


_WHY = {
    "enough": "enough was said in the last hour",
    "not kept": "nobody could write down that it was said",
    "silent": "suggestions are switched off here",
    "paused": "it is to be quiet",
    "elsewhere": "they are at another of their Macs",
    "not here": "nobody is at this Mac",
    "out of touch": "their other Macs cannot be reached",
}
"""In words, what whoever keeps the limits has against it."""


__all__ = ["APART", "Closed", "Gate", "MacSurroundings", "Quiet", "Surroundings"]
