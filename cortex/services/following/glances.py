"""When a glance of the camera is worth it, for whoever has switched that on, and when it takes none.

Hands that are still tell nothing: somebody reads or waits for an agent, or the chair is empty. The
camera could say which of the two it is. But its light comes on, so it is only asked when the answer
changes something. That is shortly before the five minutes are over after which nobody counts as
being there, if they were in the middle of a piece. And not more than twice an hour.

Whoever watches something is there, and that takes no light: a program that plays keeps the display
awake. For half an hour without a touch that is believed. A film that nobody has switched off goes
on for longer.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Coroutine
from math import inf
from typing import Any

from cortex.application.clock import Clock
from cortex.services.camera.allowed import Permission
from cortex.services.camera.cameras import Found
from cortex.services.estimate.fronts import ABSENCE
from cortex.services.keeping.presence import THE_SAME
from cortex.services.looking import Looking
from cortex.services.presentation.camera import Look

logger = logging.getLogger(__name__)

STILL = 280.0
"""Seconds without a touch, or since the last glance. Until then nothing depends on the answer."""
WATCHES = 240.0
"""The same for whoever watches something. It costs nothing to ask, and it has to be known before the
five minutes are over, also to somebody who looks only every half minute."""
A_FILM = 30 * 60.0
"""Seconds without a touch, and nobody takes them any more for somebody who watches it."""
A_FACE = 30.0
"""Seconds. To the other Macs a face is worth as much as a touch so long ago. Whoever types at the
Mac beside this one is before this camera as well, and they are where their hands are."""
AN_HOUR, TWICE = 60 * 60.0, 2


class Glances:
    """``began`` says when the day began that they are at. ``wanted`` is the switch, and ``chosen``
    names the camera. ``worth_it`` says whether the answer would change anything. It would not while
    they are at another of their Macs, for there they may be before this camera as well. ``plays``
    says whether something keeps the display awake: nobody wants a light beside a film. ``watches``
    says whether they have in front of them what does that. ``is_there`` and ``has_left`` hear the
    answer of the camera."""

    def __init__(
        self,
        clock: Clock,
        looking: Looking,
        *,
        began: Callable[[], int],
        wanted: Callable[[], bool],
        chosen: Callable[[], str],
        worth_it: Callable[[], bool],
        plays: Callable[[], bool],
        watches: Callable[[], bool],
        is_there: Callable[[], None],
        has_left: Callable[[], None],
        spawn: Callable[[Coroutine[Any, Any, object], str], object],
    ) -> None:
        self._clock = clock
        self._looking = looking
        self._began = began
        self._wanted = wanted
        self._chosen = chosen
        self._worth_it = worth_it
        self._plays = plays
        self._watches = watches
        self._is_there = is_there
        self._has_left = has_left
        self._spawn = spawn
        self._goes_on = False
        self._times: list[float] = []
        """When it has looked within the last hour, on the clock that nobody sets."""
        self._today: list[int] = []
        """The same today, in Unix milliseconds."""
        self._seen_at = -inf
        """When it has seen somebody last."""
        self._watched_at = -inf
        """When they were found to watch something."""
        self._not_before = 0.0
        self._empty: float | None = None
        """The last touch, if nobody was there any more after it."""
        self._permission: Permission = "granted"
        self._cameras: tuple[Found, ...] | None = None
        """Those that macOS has named. ``None`` until somebody has asked it."""

    # -- questions ---------------------------------------------------------

    def for_the_others(self, since_a_touch: float | None) -> float | None:
        """Seconds since somebody was at this Mac, for those of the same person that ask who of them
        may speak. What only plays here says nothing about that."""

        return self._seen(since_a_touch, worth=A_FACE)

    def idle(self, since_a_touch: float | None) -> float | None:
        """Seconds since somebody was known to be there. That is whoever was seen, and whoever watches
        something."""

        seen = self._seen(since_a_touch)
        return None if seen is None else min(seen, self._now() - self._watched_at)

    def only_watches(self, since_a_touch: float) -> bool:
        """For as long as a break takes they have done nothing but watch something."""

        since = self._now() - self._watched_at
        return since_a_touch >= ABSENCE and since < min(since_a_touch, ABSENCE)

    def told(self) -> Look:
        """What the page says about it."""

        today = [at for at in self._today if at >= self._began()]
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

    def saw(self) -> None:
        """The camera is open while they work, and sees them look at this Mac."""

        self._seen_at, self._empty = self._now(), None
        self._is_there()

    def saw_nobody(self, since_a_touch: float | None) -> None:
        """And now it sees an empty chair. The last touch was so many seconds ago."""

        self._empty = self._now() - (since_a_touch or 0.0)
        self._has_left()

    def forget(self) -> None:
        """Nobody reads any more how often it has looked. What it may do within an hour stays."""

        self._today.clear()

    # -- looking -----------------------------------------------------------

    def watch(self, since_a_touch: float | None) -> None:
        """Find out whether they watch something, before anybody asks for ``idle``."""

        idle = self.idle(since_a_touch)
        if since_a_touch is None or idle is None or idle < WATCHES or since_a_touch >= A_FILM:
            return
        if self._watches():
            self._watched_at = self._now()

    def look(self, idle: float) -> None:
        """Nobody has touched this Mac for so many seconds. Comes with every look."""

        now = self._now()
        if idle < STILL:
            self._not_before, self._empty = 0.0, None
            return
        self._times = [at for at in self._times if now - at < AN_HOUR]
        if (
            not self._wanted() or self._goes_on or self._is_gone(idle)
            or now < max(self._not_before, self._watched_at + STILL) or len(self._times) >= TWICE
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
            seen = await self._looking.is_somebody_there()
        finally:
            self._goes_on = False
        now = self._now()
        self._not_before = now + STILL
        if seen is not None:
            # The light was on, whatever has come of it.
            self._times.append(now)
            self._today = [*self._today[-50:], self._clock.unix_ms()]
        if seen == "there":
            self._seen_at = now
            self._is_there()
        elif seen == "away":
            self._empty = touched
            self._has_left()

    def _seen(self, since_a_touch: float | None, worth: float = 0.0) -> float | None:
        """Seconds since they have touched this Mac or the camera has seen them. ``None`` if nobody can
        be there, or if it has seen nobody since."""

        if since_a_touch is None or self._is_gone(since_a_touch):
            return None
        return min(since_a_touch, self._now() - self._seen_at + worth)

    def _is_gone(self, idle: float) -> bool:
        """The last glance has seen nobody, and nobody has touched this Mac since."""

        return self._empty is not None and self._now() - idle <= self._empty + THE_SAME

    def _now(self) -> float:
        """Seconds on a clock that is never set and goes on while the Mac sleeps."""

        return self._clock.continuous_ns() / 1_000_000_000


__all__ = ["Glances"]
