"""What can be told of the moment from outside: a call, others who see the screen, hands and voice.

macOS says which programs listen to a microphone. If it is one for calls, or a browser, that is a
call at once. If it is one for dictation it is none, however long: whoever talks to it is alone with
their Mac. Of any other nobody can tell. Somebody may speak to an assistant for half a minute, again
and again. So nothing is said while it listens, and it is a call only once it has listened for a
minute.
"""

from __future__ import annotations

from collections.abc import Callable
from math import inf

from cortex.application.clock import Clock
from cortex.libs.ports.mac import Mac
from cortex.services.context_engine.known import KnownPrograms
from cortex.services.following.in_front import passes_by

A_CALL = 60.0
"""Seconds. Whatever has listened for so long counts as a call, whichever program it is."""
LONG = 5 * 60.0
"""Seconds. Whoever comes from a call of that length has finished with something. After a shorter
one they may just go on."""
FORGOTTEN = 2 * 60 * 60.0
"""Seconds without a touch, and nobody takes it for a call any more that somebody is on."""


class Surroundings:
    """Asks the Mac, and remembers since when something listens. ``known`` says what a program is, and
    ``since_hands`` how long ago somebody used the keys, the buttons or the wheel, or ``None`` if
    nobody can tell.

    Many people work with their editor or their browser in full screen, so another program that
    covers the display is one that must not be disturbed, and those two only while they play
    something.
    """

    def __init__(
        self, mac: Mac, clock: Clock, known: KnownPrograms, since_hands: Callable[[], float | None]
    ) -> None:
        self._mac = mac
        self._clock = clock
        self._known = known
        self._since_hands = since_hands
        self._since: float | None = None
        """Since when something listens."""
        self._spoke = -inf
        """When they have said something last that was no long call."""

    def listens(self) -> bool:
        """Something listens to a microphone, and it is not for dictation. That may be asked from any
        thread."""

        who = self._mac.listeners()
        return who is None or bool(who)

    def on_a_call(self) -> bool:
        who, now = self._mac.listeners(), self._now()
        if who is not None and not who:
            if self._since is not None and now - self._since < LONG:
                self._spoke = now
            self._since = None
            return False
        if self._since is None:
            self._since = now
        return any(map(self._known.is_for_calls, who or ())) or now - self._since >= A_CALL

    def presenting(self) -> bool:
        """Slides, a film or a call cover the display, or others see it too."""

        if self._mac.others_see_it():
            return True
        may_be = self._known.what_is(self._mac.in_front()) == "other" or self._mac.front_plays()
        return may_be and self._mac.is_covered()

    def hands(self) -> float:
        """Seconds since they did something last, or said something. Very many if nobody can tell."""

        self.on_a_call()
        since = self._since_hands()
        return min(inf if since is None else since, self._now() - self._spoke)

    def watched(self) -> bool:
        """Others may see this screen. A call can share a window without macOS telling
        anybody."""

        return self._mac.others_see_it() or self.on_a_call()

    def plays_for_them(self) -> bool:
        """They have a film or a lecture in front of them. A call has a rule of its own, and nobody
        watches a screen saver."""

        if passes_by(self._mac.in_front()) or self.on_a_call():
            return False
        return self._mac.front_plays()

    def is_there(self, idle: float | None) -> float | None:
        """Seconds since somebody was known to be here, for the line of the day. Whoever only listens
        on a call touches nothing, and is there."""

        listens = idle is not None and idle < FORGOTTEN and self.on_a_call()
        return 0.0 if listens else idle

    def _now(self) -> float:
        """Seconds on a clock that is never set and goes on while the Mac sleeps."""

        return self._clock.continuous_ns() / 1_000_000_000


__all__ = ["A_CALL", "FORGOTTEN", "LONG", "Surroundings"]
