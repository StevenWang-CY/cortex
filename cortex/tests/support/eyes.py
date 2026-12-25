"""A camera that a test opens and closes by hand. No test uses the one of this Mac."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from typing import cast

from cortex.services.camera import (
    Followed,
    Moment,
    Nothing,
    Outline,
    Point,
    Reading,
    Refused,
    Seen,
    There,
    Value,
)
from cortex.services.camera.allowed import Permission
from cortex.services.camera.cameras import Found
from cortex.services.looking import Light

FOUND = Reading(Value(71.6, 0.97), Value(14.2, 0.8))
NOT_ALLOWED = "macOS doesn’t let Cortex use the camera."


class PlayedEyes:
    """What it is asked for goes on until the test says what came of it."""

    def __init__(self) -> None:
        self.is_open = False
        self.uses: list[str] = []
        """What it was asked for, one after the other."""
        self.opens_by_itself = True
        """Otherwise macOS asks the person first, and :meth:`opens` is their answer."""
        self.releases_after = 0.0
        self.earlier: tuple[float, ...] = ()
        """What it was told that earlier looks have found."""
        self.somebody: There | None = "there"
        """What a glance finds, at once. With ``None`` it goes on until it is stopped."""
        self.allowed: Permission = "granted"
        self.known = [Found("built-in", "MacBook Pro Camera", True)]
        self.battery = False
        self.breath = Followed(Nothing("too short"), Nothing("too short"))
        """What is known of the pulse when somebody has stopped breathing along."""
        self._answer: asyncio.Future[Reading | Followed | str] | None = None
        self.light: Light | None = None
        """That of the present use, or of the last one."""
        self._since = 0.0
        self.now: Callable[[], float] = lambda: asyncio.get_running_loop().time()
        """The clock by which the light is on for so long."""
        self._tell: Callable[[Moment], None] | None = None
        self._hears: Callable[[Seen], None] | None = None
        self._show: Callable[[Outline], None] | None = None
        self.is_shown: Callable[[], bool] = bool
        """Whether somebody looks at the points of their face."""
        self.open_eye: float | None = None
        """What it was told that their open eye is like."""

    # -- what the test does -------------------------------------------------

    @property
    def is_at_work(self) -> bool:
        return self._answer is not None and not self._answer.done()

    def opens(self) -> None:
        assert self.light is not None, "nobody has asked for anything"
        self.is_open, self._since = True, self.now()
        self.light.on()

    def _closes(self) -> None:
        if self.is_open and self.light is not None:
            self.is_open = False
            self.light.off(self.now() - self._since)

    def finds(self, reading: Reading = FOUND) -> None:
        self._is_over(reading)

    def breathes(self, *points: tuple[float, float | None], pulse: float | None = None) -> None:
        assert self._tell is not None, "nobody watches their breath"
        moment = Moment(
            tuple(Point(at, height) for at, height in points), None if pulse is None else Value(pulse, 0.95)
        )
        self._tell(moment)

    def sees(self, seen: Seen) -> None:
        """This was to be seen of somebody at work."""

        assert self._hears is not None, "nobody watches"
        self._hears(seen)

    def draws(self, points: Outline) -> None:
        assert self._show is not None, "nobody watches"
        if self.is_shown():
            self._show(points)

    def ends(self, ended: str = "") -> None:
        """The six minutes of somebody who breathes are over, or something has come in between."""

        self._is_over(Followed(self.breath.before, self.breath.after, ended))

    def is_over(self, why: str = "") -> None:
        """Nobody is watched any more, for this reason or because somebody has wanted it."""

        self._is_over(why)

    def refuses(self, why: str) -> None:
        """Before it has opened, or while it is open."""

        assert self._answer is not None, "nobody has asked for anything"
        self._closes()
        self._answer.set_exception(Refused(why))

    # -- the port -----------------------------------------------------------

    async def look(self, light: Light, earlier: Sequence[float]) -> Reading:
        self.light, self.earlier = light, tuple(earlier)
        answer = await self._use("look")
        assert isinstance(answer, Reading)
        return answer

    async def follow(self, light: Light, tell: Callable[[Moment], None]) -> Followed:
        self.light, self._tell = light, tell
        answer = await self._use("breath")
        assert isinstance(answer, Followed)
        return answer

    async def there(self, light: Light) -> There:
        if self.allowed != "granted":
            raise Refused(NOT_ALLOWED)
        self.light = light
        if self.somebody is not None:
            self.uses.append("glance")
            self.opens()
            self._closes()
            return self.somebody
        answer = await self._use("glance")
        assert answer in ("there", "away", "cannot tell")
        return cast(There, answer)

    async def watch(
        self, light: Light, tell: Callable[[Seen], None], show: Callable[[Outline], None],
        shown: Callable[[], bool], open_eye: float | None,
    ) -> str:
        self.open_eye = open_eye
        if self.allowed != "granted":
            raise Refused(NOT_ALLOWED)
        self.light, self._hears, self._show, self.is_shown = light, tell, show, shown
        try:
            answer = await self._use("work")
        finally:
            self._hears = self._show = None
        assert isinstance(answer, str)
        return answer

    async def on_battery(self) -> bool:
        return self.battery

    async def permission(self) -> Permission:
        return self.allowed

    async def cameras(self) -> Sequence[Found]:
        return self.known

    async def stop(self) -> bool:
        await asyncio.sleep(self.releases_after)
        if self.is_at_work:
            if self.uses[-1] == "breath" and self.is_open:
                self.ends()
            elif self.uses[-1] == "glance":
                self._is_over("cannot tell")
            elif self.uses[-1] == "work":
                self.is_over()
            else:
                self.refuses("It was stopped.")
        return True

    async def is_by_macos(self, why: str) -> bool:
        return why == NOT_ALLOWED

    async def _use(self, what: str) -> Reading | Followed | str:
        assert self._answer is None and not self.is_open, "it can do one thing at a time"
        self.uses.append(what)
        self._answer = asyncio.get_running_loop().create_future()
        if self.opens_by_itself:
            self.opens()
        try:
            return await self._answer
        finally:
            self._answer = self._tell = None
            self._closes()

    def _is_over(self, answer: Reading | Followed | str) -> None:
        assert self._answer is not None, "nobody has asked for anything"
        self._closes()
        self._answer.set_result(answer)


__all__ = ["FOUND", "NOT_ALLOWED", "PlayedEyes"]
