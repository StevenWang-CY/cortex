"""Whether somebody may be spoken to now.

Whoever has something to say asks here, and asks again right before it is shown. The
answer is a reason why not, or nothing. Nothing is lost by waiting: what is still true
later is noticed again later.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from cortex.application.clock import Clock
from cortex.libs.config.settings import InterventionConfig
from cortex.libs.ports.estimate import Estimate, Reading
from cortex.libs.ports.mac import Mac
from cortex.libs.ports.spending import Spending
from cortex.services.context_engine.known import what_is

AT_WORK = 3.0
"""Seconds since the last key, click or turn of the wheel. For less than that somebody is in
the middle of something. The pointer says nothing about it."""


class Surroundings(Protocol):
    """What can be told of the moment from outside."""

    def on_a_call(self) -> bool:
        """The microphone is in use."""

    def presenting(self) -> bool:
        """Slides, a film or a call cover the display, or others see it too."""

    def at_work(self) -> bool:
        """Their hands are, at this very moment."""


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

    def at_work(self) -> bool:
        since = self._since_hands()
        return since is not None and since < AT_WORK

    def watched(self) -> bool:
        """Others may see this screen. A call can share a window without macOS telling
        anybody, but then a microphone is in use."""

        return self._mac.others_see_it() or self.on_a_call()


class Gate:
    """Asks everybody who could have something against it."""

    def __init__(
        self,
        clock: Clock,
        settings: InterventionConfig,
        *,
        quiet: Quiet,
        spending: Spending,
        estimate: Estimate,
        surroundings: Surroundings,
    ) -> None:
        self._clock = clock
        self._settings = settings
        self._quiet = quiet
        self._spending = spending
        self._estimate = estimate
        self._surroundings = surroundings
        self._spoke_at: float | None = None

    @property
    def is_for_long(self) -> bool:
        """Closed, and not only for this moment: a quiet hour, or a whole day of them."""

        return self._quiet.on

    def closed(self, *, asked_for: bool = False) -> str | None:
        """Why not now, or ``None``. Asking takes nothing from any limit.

        ``asked_for`` is what the person has chosen to be told, a break. It is due when
        somebody has worked for long, so deep work is no reason against it. The limits are
        for what nobody has asked for.
        """

        if self._quiet.on:
            return "it is to be quiet"
        if not asked_for and _deep(self._estimate.now()):
            return "they are deep in their work"
        if self._surroundings.at_work():
            return "their hands are at work"
        if not asked_for and self._said_just_now():
            return "something was said a moment ago"
        if not asked_for and not (verdict := self._spending.may_speak()).may:
            return _WHY.get(verdict.why, verdict.why)
        if self._surroundings.on_a_call():
            return "they are on a call"
        if self._surroundings.presenting():
            return "others see the display, or another program covers it"
        return None

    async def speak(self, kind: str, *, asked_for: bool = False) -> str | None:
        """The last question, directly before something is shown. After ``None`` it counts
        as said, and a suggestion keeps its distance to it."""

        why = self.closed(asked_for=asked_for)
        if why is None and not asked_for:
            if not (verdict := await self._spending.speak(kind)).may:
                why = _WHY.get(verdict.why, verdict.why)
        # It took a moment to write that down. A pause that was pressed meanwhile holds.
        if why is None and self._quiet.on:
            why = "it is to be quiet"
        if why is None:
            self._spoke_at = self._now()
        return why

    def _said_just_now(self) -> bool:
        since = None if self._spoke_at is None else self._now() - self._spoke_at
        return since is not None and since < self._settings.cooldown_seconds

    def _now(self) -> float:
        return self._clock.continuous_ns() / 1_000_000_000


_WHY = {
    "enough": "enough was said in the last hour",
    "not kept": "nobody could write down that it was said",
}


def _deep(reading: Reading | None) -> bool:
    """While it is hard going help is welcome, however deep they are. A guess holds nobody
    back, so not knowing is no reason either."""

    return reading is not None and reading.deep and not reading.hard


__all__ = ["Gate", "MacSurroundings", "Quiet", "Surroundings"]
