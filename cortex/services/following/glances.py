"""When a glance of the camera is worth it, for whoever has switched that on.

Hands that are still tell nothing: somebody reads, or the chair is empty. The camera could say which
of the two it is. But its light comes on, so it is only asked when the answer changes something:
somebody was with one thing and has something to read in front of them, or there is something to say
to them. And not more than twice an hour.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Coroutine
from math import inf
from typing import Any

from cortex.application.clock import Clock
from cortex.services.camera.allowed import Permission
from cortex.services.camera.cameras import Found
from cortex.services.looking import Looking
from cortex.services.presentation.focus import Look
from cortex.services.presentation.hours import day_of
from cortex.services.presentation.words import Calendar

logger = logging.getLogger(__name__)

STILL = 60.0
"""Seconds without a touch."""
AN_HOUR, TWICE = 60 * 60.0, 2
SOON, LATER = 280.0, 15 * 60.0
"""Seconds until it is asked again after it has seen somebody, the first time and from then on. The
first is a little less than the five minutes after which a piece of time would be over."""
_THE_SAME = 0.5


class Glances:
    """``wanted`` is the switch, and ``chosen`` names the camera. ``worth_it`` says whether the
    answer would change anything, and ``plays`` whether something keeps the display awake: whoever
    watches a film is there, and wants no light beside it. ``is_there`` and ``has_left`` hear the
    answer."""

    def __init__(
        self,
        clock: Clock,
        calendar: Callable[[], Calendar],
        looking: Looking,
        *,
        wanted: Callable[[], bool],
        chosen: Callable[[], str],
        worth_it: Callable[[], bool],
        plays: Callable[[], bool],
        is_there: Callable[[], None],
        has_left: Callable[[], None],
        spawn: Callable[[Coroutine[Any, Any, object], str], object],
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._looking = looking
        self._wanted = wanted
        self._chosen = chosen
        self._worth_it = worth_it
        self._plays = plays
        self._is_there = is_there
        self._has_left = has_left
        self._spawn = spawn
        self._goes_on = False
        self._times: list[float] = []
        """When it has looked within the last hour, on the clock that nobody sets."""
        self._today: list[int] = []
        """The same today, in Unix milliseconds."""
        self._seen = 0
        """How often it has seen somebody since they touched this Mac last."""
        self._seen_at = -inf
        self._not_before = 0.0
        self._empty: float | None = None
        """The last touch, if nobody was there any more after it."""
        self._permission: Permission = "granted"
        self._cameras: tuple[Found, ...] | None = None
        """Those that macOS has named. ``None`` until somebody has asked it."""

    # -- questions ---------------------------------------------------------

    def idle(self, since_a_touch: float | None) -> float | None:
        """Seconds since somebody was known to be there: they have touched this Mac, or a glance
        has seen them. ``None`` if nobody can be there, or if it has seen nobody since."""

        if since_a_touch is None or self._is_gone(since_a_touch):
            return None
        return min(since_a_touch, self._now() - self._seen_at)

    def told(self) -> Look:
        """What the page says about it."""

        calendar, now = self._calendar(), self._clock.unix_ms()
        today = [at for at in self._today if day_of(at, calendar) == day_of(now, calendar)]
        known, chosen = self._cameras or (), self._chosen()
        # As the camera itself does it: one that somebody has left at the desk is not there, and the
        # one of this Mac is in front of them.
        used = next((camera.id for camera in known if camera.id == chosen), "") or next(
            (camera.id for camera in known if camera.built_in), ""
        )
        return Look(
            on=self._wanted(),
            asked=self._permission != "not asked", allowed=self._permission != "refused",
            times=len(today), last=max(today, default=None),
            cameras=None if self._cameras is None else [(camera.id, camera.name) for camera in known],
            used=used,
        )  # fmt: skip

    async def look_up(self) -> None:
        """What macOS says of the camera now, for a page that somebody has in front of them."""

        eyes = self._looking.eyes
        try:
            self._permission = await eyes.permission()
            self._cameras = tuple(await eyes.cameras())
        except Exception as error:
            logger.warning("macOS says nothing about the camera: %s", type(error).__name__)

    # -- looking -----------------------------------------------------------

    def look(self, idle: float) -> None:
        """Nobody has touched this Mac for so many seconds. Comes with every look."""

        now = self._now()
        if idle < STILL:
            self._seen, self._not_before, self._empty = 0, 0.0, None
            return
        self._times = [at for at in self._times if now - at < AN_HOUR]
        if (
            not self._wanted() or self._goes_on or self._is_gone(idle)
            or now < self._not_before or len(self._times) >= TWICE
            or not self._worth_it() or self._plays()
        ):  # fmt: skip
            return
        self._goes_on = True
        self._spawn(self._glance(now - idle), "cortex-glance")

    async def switched_on(self) -> None:
        """Somebody wants it. macOS asks them now, if it has never done so."""

        await self.look_up()
        if self._permission == "not asked":
            await self._looking.have_it_allowed()
        await self.look_up()

    async def _glance(self, touched: float) -> None:
        """What it sees is about somebody whose last touch was then. Whoever has touched the Mac
        meanwhile is there, whatever it says."""

        try:
            said = await self._looking.is_somebody_there()
        finally:
            self._goes_on = False
        now = self._now()
        if said is not None:
            # The light was on, whatever has come of it.
            self._times.append(now)
            self._today = [*self._today[-50:], self._clock.unix_ms()]
        if said is None or said == "cannot tell":
            # Nothing is won by asking again in ten seconds.
            self._not_before = now + SOON
        elif said == "there":
            self._seen, self._seen_at = self._seen + 1, now
            self._not_before = now + (SOON if self._seen == 1 else LATER)
            self._is_there()
        else:
            self._empty = touched
            self._has_left()

    def _is_gone(self, idle: float) -> bool:
        """The last glance has seen nobody, and nobody has touched this Mac since."""

        return self._empty is not None and self._now() - idle <= self._empty + _THE_SAME

    def _now(self) -> float:
        """Seconds on a clock that is never set and goes on while the Mac sleeps."""

        return self._clock.continuous_ns() / 1_000_000_000


__all__ = ["Glances"]
