"""The camera while somebody works, for whoever has switched that on: when it opens, and when not.

It opens within a few seconds of a touch, and closes once the chair has been empty for a while, or
once they have been with something else for some minutes: with a phone, a book, or another of their
Macs. On the battery it looks for one minute in five. In a pause, on a call, with the lid closed or
the screen locked, and when the battery is low it stays closed: that is asked wherever a camera is
opened (:mod:`cortex.services.camera.allowed`). Nobody wants its light beside a film. And whatever
somebody asks for themselves goes first, a look or the breathing screen.

What it has seen is told at once to whoever says how long somebody has been there, and to
``hears``. A face is as good as a touch, but only if it is turned to a screen of this Mac. If somebody
works and the camera sees nobody for minutes, it stands in the wrong place, and it is closed as well.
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
WITH_ELSE = 5 * 60.0
"""Seconds in which they are to be seen, but neither touch this Mac nor look at it. Nobody counts them
as being there any more, and the light goes out."""
UNSEEN = 5 * 60.0
"""Seconds with the light on in which it sees nobody although somebody works, or is in the dark."""
ON_BATTERY, RESTS = 63.0, 237.0
"""Seconds with the camera open and closed. The first two or three are for the light."""
THE_PLUG = 60.0
"""Seconds until it asks again whether this Mac lives on its battery. A plug is pulled at any time."""
AFTER_A_FILM = 30.0
"""Seconds. Whoever stops one for a moment wants no light either."""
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
    something, ``elsewhere`` whether they are at another of their Macs, and ``idle`` how many seconds
    ago somebody touched this one, or ``None`` if nobody can be there. ``saw`` and ``left`` hear that
    somebody is there, or not any more. ``hears`` gets all of it, and says whether they look at no
    screen, as far as anybody can tell. ``closed`` is called when nothing more comes. ``note`` takes
    what Diagnostics is to know."""

    def __init__(
        self,
        clock: Clock,
        looking: Looking,
        *,
        wanted: Callable[[], bool],
        plays: Callable[[], bool],
        elsewhere: Callable[[], bool],
        idle: Callable[[], float | None],
        saw: Callable[[], None],
        left: Callable[[], None],
        hears: Callable[[Seen], bool],
        closed: Callable[[], None],
        note: Callable[[str], None],
        spawn: Callable[[Coroutine[Any, Any, object], str], object],
    ) -> None:
        self._clock = clock
        self._looking = looking
        self._wanted = wanted
        self._plays = plays
        self._elsewhere = elsewhere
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
        """When somebody was at this Mac last, by a touch or by a face that was turned to it."""
        self._face_at = -inf
        """When it has seen a face, wherever that was turned, or when it was opened."""
        self._unseen = self._dark = 0.0
        """Seconds with the light on in which it has seen nobody although somebody worked, and in which
        it has seen nothing at all. On the battery they come together a minute at a time."""
        self._opened_at = -inf
        self._until = inf
        """On the battery: when it is to close."""
        self._ask_at = inf
        """When it asks the next time whether it is on the battery."""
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
            self._not_before = max(self._not_before, now + AFTER_A_FILM)
            self._end("film")
        elif not self._goes_on:
            if self._there:
                is_there = min(inf if idle is None else idle, now - self._seen_at) <= STILL_THERE
            else:
                is_there = idle is not None and idle <= TOUCHED
            if now < self._not_before:
                if is_there and self._closed == "away":
                    self._closed = "rests"  # On the battery nobody has the light for coming back.
            elif is_there:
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
        self._closed, self._why = "", ""
        now, idle = self._now(), self._idle()
        self._opened_at = self._face_at = now
        if idle is not None:
            self._seen_at = max(self._seen_at, now - idle)
        self._spawn(self._watch(), "cortex-camera-at-work")

    async def _watch(self) -> None:
        why: str | None = None
        try:
            await self._ask_for_the_plug()
            if self._is_enough:
                return  # Somebody has switched it off before it was open.
            why = await self._looking.watch(
                self, self._hear, self._draw, self._is_shown, self._open_eye
            )
        finally:
            self._goes_on = False
            self._has_closed()
        if why:
            self._closed, self._why, self._not_before = "refused", why, self._now() + AGAIN
            self._say_how_long()

    async def _ask_for_the_plug(self) -> None:
        """Before it opens, and once a minute while it is open. On the battery the next time is five
        minutes after this one, whatever has closed it: also for somebody who comes and goes."""

        self._ask_at, self._until = self._now() + THE_PLUG, inf
        if await self._looking.eyes.on_battery():
            self._until = self._opened_at + ON_BATTERY
            self._not_before = max(self._not_before, self._until + RESTS)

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

    def _give_up(self, why: Closed) -> None:
        """For a while. Then all of it begins anew."""

        self._unseen = self._dark = 0.0
        self._rest(LATER, why)

    # -- what it sees ------------------------------------------------------

    def _hear(self, seen: Seen) -> None:
        if self._is_enough:
            return
        now, idle = self._now(), self._idle()
        self._open_eye = seen.open_eye or self._open_eye
        touched = idle is not None and idle < seen.seconds
        looks_elsewhere = self._hears(seen)
        self._dark = self._dark + seen.seconds if seen.there is None else 0.0
        if touched:
            self._seen_at = now
        if (seen.there or 0.0) >= SOMEBODY:
            self._face_at, self._unseen = now, 0.0
            if touched or not (looks_elsewhere or self._elsewhere()):
                self._seen_at, self._there = now, True
                self._saw()
        elif seen.there is not None and now - self._seen_at < EMPTY:
            self._unseen += seen.seconds
        if now >= self._ask_at:
            self._ask_at = inf
            self._spawn(self._ask_for_the_plug(), "cortex-plug")
        if self._dark >= UNSEEN:
            self._give_up("dark")
        elif self._unseen >= UNSEEN:
            self._give_up("unseen")
        elif seen.there is not None and (since := self._gone_for(now)) >= HAS_LEFT:
            if self._there:
                self._there = False
                self._left()
            if since >= EMPTY or now >= self._until:
                self._end("away")
        elif now >= self._until:
            self._rest(RESTS, "rests")

    def _gone_for(self, now: float) -> float:
        """Seconds for which the chair is empty. Whoever sits there and has been with something else for
        minutes is gone for as long, but nobody is judged by that who has hardly been looked at."""

        since, open_for = now - self._seen_at, now - self._opened_at
        if since >= WITH_ELSE and open_for >= HAS_LEFT:
            return since
        return min(since, now - self._face_at)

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
