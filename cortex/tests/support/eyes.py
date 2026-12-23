"""A camera that a test opens and closes by hand. No test uses the one of this Mac."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence

from cortex.services.camera import Followed, Moment, Nothing, Point, Reading, Refused, Value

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
        self.breath = Followed(Nothing("too short"), Nothing("too short"))
        """What is known of the pulse when somebody has stopped breathing along."""
        self._answer: asyncio.Future[Reading | Followed] | None = None
        self._opened: Callable[[], None] | None = None
        self._tell: Callable[[Moment], None] | None = None

    # -- what the test does -------------------------------------------------

    @property
    def is_at_work(self) -> bool:
        return self._answer is not None and not self._answer.done()

    def opens(self) -> None:
        self.is_open = True
        if self._opened is not None:
            self._opened()

    def finds(self, reading: Reading = FOUND) -> None:
        self._is_over(reading)

    def breathes(self, *points: tuple[float, float | None], pulse: float | None = None) -> None:
        assert self._tell is not None, "nobody watches their breath"
        moment = Moment(
            tuple(Point(at, height) for at, height in points), None if pulse is None else Value(pulse, 0.95)
        )
        self._tell(moment)

    def ends(self, ended: str = "") -> None:
        """The six minutes of somebody who breathes are over, or something has come in between."""

        self._is_over(Followed(self.breath.before, self.breath.after, ended))

    def refuses(self, why: str) -> None:
        """Before it has opened, or while it is open."""

        assert self._answer is not None, "nobody has asked for anything"
        self.is_open = False
        self._answer.set_exception(Refused(why))

    # -- the port -----------------------------------------------------------

    async def look(self, opened: Callable[[], None], earlier: Sequence[float]) -> Reading:
        self._opened, self.earlier = opened, tuple(earlier)
        answer = await self._use("look")
        assert isinstance(answer, Reading)
        return answer

    async def follow(self, tell: Callable[[Moment], None]) -> Followed:
        self._tell = tell
        answer = await self._use("breath")
        assert isinstance(answer, Followed)
        return answer

    async def stop(self) -> bool:
        await asyncio.sleep(self.releases_after)
        if self.is_at_work:
            if self.uses[-1] == "breath" and self.is_open:
                self.ends()
            else:
                self.refuses("It was stopped.")
        return True

    async def is_by_macos(self, why: str) -> bool:
        return why == NOT_ALLOWED

    async def _use(self, what: str) -> Reading | Followed:
        assert self._answer is None and not self.is_open, "it can do one thing at a time"
        self.uses.append(what)
        self._answer = asyncio.get_running_loop().create_future()
        if self.opens_by_itself:
            self.opens()
        try:
            return await self._answer
        finally:
            self._answer = self._opened = self._tell = None
            self.is_open = False

    def _is_over(self, answer: Reading | Followed) -> None:
        assert self._answer is not None, "nobody has asked for anything"
        self.is_open = False
        self._answer.set_result(answer)


__all__ = ["FOUND", "NOT_ALLOWED", "PlayedEyes"]
