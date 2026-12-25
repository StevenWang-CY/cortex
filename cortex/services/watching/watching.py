"""The camera while somebody works, for whoever has switched that on: when it opens, and when not.

It opens within a few seconds of a touch, and closes once the chair has been empty for a while. On
the battery it looks for one minute in five. In a pause, on a call, with the lid closed or the screen
locked, and when the battery is low it stays closed: that is asked wherever a camera is opened
(:mod:`cortex.services.camera.allowed`). Nobody wants its light beside a film. And whatever somebody
asks for themselves goes first, a look or the breathing screen.

What it has seen is told at once to whoever says how long somebody has been there, and to
``hears``. A touch is as good as a face. If somebody works and the camera sees nobody for minutes, it
stands in the wrong place, and it is closed as well.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from math import inf
from typing import Any

from cortex.application.clock import Clock
from cortex.services.camera import Outline, Seen
from cortex.services.looking import Looking
from cortex.services.presentation.camera import Closed
from cortex.services.presentation.words import duration

logger = logging.getLogger(__name__)

TOUCHED = 15.0
"""Seconds since a touch. Whoever comes back is there within so many."""
STILL_THERE = 10 * 60.0
"""The same for somebody who was still there when it was closed last. They may be reading."""
SOMEBODY = 0.2
"""If there was a face for so much of the time, there was somebody."""
HAS_LEFT = 45.0
"""Seconds without a face and without a touch. Whoever bends down is back before that."""
EMPTY = 90.0
"""The same until the light goes out."""
UNSEEN = 5 * 60.0
"""Seconds for which it sees nobody although somebody works, or for which it is too dark."""
ON_BATTERY, RESTS = 63.0, 237.0
"""Seconds with the camera open and closed. The first two or three are for the light."""
AGAIN = 60.0
"""Seconds until it tries again after it was refused,"""
LATER = 20 * 60.0
"""and if it could not see them."""


@dataclass(frozen=True, slots=True)
class Standing:
    """How it stands, for a page that says so."""

    on: bool
    closed: Closed
    why: str = ""
    """What stands against it, as a sentence, if it was ``refused``."""
    since: int | None = None
    """Since when it has been open without a pause, in Unix milliseconds."""


class Watching:
    """``wanted`` is the switch, and it is off in a pause. ``plays`` says whether they watch
    something, and ``idle`` how many seconds ago somebody touched this Mac, or ``None`` if nobody can
    be there. ``saw`` and ``left`` hear that somebody is there, or not any more, ``hears`` gets all of
    it, and ``closed`` is called when nothing more comes. ``note`` takes what Diagnostics is to
    know."""

    def __init__(
        self,
        clock: Clock,
        looking: Looking,
        *,
        wanted: Callable[[], bool],
        plays: Callable[[], bool],
        idle: Callable[[], float | None],
        saw: Callable[[], None],
        left: Callable[[], None],
        hears: Callable[[Seen], None],
        closed: Callable[[], None],
        note: Callable[[str], None],
        spawn: Callable[[Coroutine[Any, Any, object], str], object],
    ) -> None:
        self._clock = clock
        self._looking = looking
        self._wanted = wanted
        self._plays = plays
        self._idle = idle
        self._saw = saw
        self._left = left
        self._hears = hears
        self._has_closed = closed
        self._note = note
        self._spawn = spawn
        self.show: Callable[[Outline], None] | None = None
        """Gets the points of their face, for as long as somebody looks at them."""
        self._goes_on = False
        """It is open, or on its way."""
        self._is_enough = False
        """And somebody has said that it is to close."""
        self._lit_at: int | None = None
        self._lit = 0.0
        """Seconds for which it was open since somebody came."""
        self._there = False
        """They were there when it was closed last."""
        self._seen_at = -inf
        """When it has seen somebody last, or a touch while it was open."""
        self._face_at = -inf
        self._light_at = -inf
        """When it has seen a face, and anything at all."""
        self._until = inf
        """On the battery: when it is to close."""
        self._not_before = -inf
        self._closed: Closed = "away"
        self._why = ""
        self._open_eye: float | None = None
        """What this person's open eye is like before this camera. It is learned within a quarter of a
        minute, and on the battery it would be so each time anew."""

    # -- questions ---------------------------------------------------------

    @property
    def is_open(self) -> bool:
        return self._lit_at is not None

    def stands(self) -> Standing:
        if not self._wanted():
            return Standing(on=False, closed="off")
        if self._goes_on:
            return Standing(on=True, closed="", since=self._lit_at)
        return Standing(on=True, closed=self._closed, why=self._why)

    # -- when it opens, and when not ---------------------------------------

    def look(self) -> None:
        """Comes with every look at somebody who is there, and when something was switched."""

        now, idle = self._now(), self._idle()
        if not self._wanted():
            self._end("off")
            self._there = False
        elif self._plays():
            self._end("film")
        elif not self._goes_on and now >= self._not_before:
            if self._there:
                is_there = min(inf if idle is None else idle, now - self._seen_at) <= STILL_THERE
            else:
                is_there = idle is not None and idle <= TOUCHED
            if is_there:
                self._open()
            elif self._closed != "away":
                self._there = False
                self._end("away")

    def changed(self) -> None:
        """Another camera was chosen, or somebody has switched it on. It tries again at once."""

        self._not_before, self._open_eye = -inf, None
        if self._goes_on:
            self._end("")
        self.look()

    def _open(self) -> None:
        self._goes_on, self._is_enough = True, False
        self._until, self._closed, self._why = inf, "", ""
        self._face_at = self._light_at = self._seen_at = self._now()
        self._spawn(self._watch(), "cortex-camera-at-work")

    async def _watch(self) -> None:
        why: str | None = None
        try:
            on_battery = await self._looking.eyes.on_battery()
            if self._is_enough:
                return  # Somebody has switched it off before it was open.
            if on_battery:
                self._until = self._now() + ON_BATTERY
            why = await self._looking.watch(
                self, self._hear, self._draw, self._is_shown, self._open_eye
            )
        finally:
            self._goes_on = False
            self._has_closed()
        if why:
            self._closed, self._why, self._not_before = "refused", why, self._now() + AGAIN
            self._say_how_long()

    def _end(self, why: Closed) -> None:
        """Close it for this reason, if it is open."""

        self._closed, self._why = why, ""
        if self._goes_on and not self._is_enough:
            self._is_enough = True
            self._spawn(self._looking.enough(), "cortex-camera-ends")
        self._say_how_long()

    def _rest(self, seconds: float, why: Closed) -> None:
        self._not_before = self._now() + seconds
        self._end(why)

    # -- what it sees ------------------------------------------------------

    def _hear(self, seen: Seen) -> None:
        if self._is_enough:
            return
        now, idle = self._now(), self._idle()
        self._open_eye = seen.open_eye or self._open_eye
        works = idle is not None and idle < seen.seconds
        if seen.there is not None:
            self._light_at = now
        if (seen.there or 0.0) >= SOMEBODY:
            self._face_at = self._seen_at = now
            self._there = True
            self._saw()
        elif works:
            self._seen_at = now
        self._hears(seen)
        if now - self._light_at >= UNSEEN:
            self._rest(LATER, "dark")
        elif now - self._face_at >= UNSEEN and now - self._seen_at < EMPTY:
            self._rest(LATER, "unseen")
        elif now - self._seen_at >= HAS_LEFT and seen.there is not None:
            if self._there:
                self._there = False
                self._left()
            if now - self._seen_at >= EMPTY:
                self._end("away")
        elif now >= self._until:
            self._rest(RESTS, "rests")

    def _draw(self, points: Outline) -> None:
        if self.show is not None:
            self.show(points)

    def _is_shown(self) -> bool:
        return self.show is not None

    # -- the light -----------------------------------------------------------

    def on(self) -> None:
        self._lit_at = self._clock.unix_ms()
        if not self._lit:
            self._note("The camera is open while you work.")

    def off(self, seconds: float) -> None:
        self._lit_at = None
        self._lit += seconds
        self._say_how_long()

    def _say_how_long(self) -> None:
        """Once for all the time since it was opened, also if somebody has asked for the camera
        meanwhile, or if it rests every few minutes."""

        if self._lit and self._lit_at is None and self._closed not in ("", "rests"):
            long, self._lit = duration(round(1000 * max(60.0, self._lit))), 0.0
            self._note(f"The camera was open for {long} while you worked.")

    def _now(self) -> float:
        """Seconds on a clock that is never set and goes on while the Mac sleeps."""

        return self._clock.continuous_ns() / 1_000_000_000


__all__ = ["Closed", "Standing", "Watching"]
