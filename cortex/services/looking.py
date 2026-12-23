"""The camera, for somebody who has asked for it.

Two things open it: "Look for a minute" in Diagnostics, and the breathing screen. Each is
asked for by one window and told to that window alone. The camera closes when the answer is
there, when somebody has had enough, when the window is gone, with a word or without one,
and when Cortex is paused.

What is in a picture is the business of :mod:`cortex.services.camera`. Here it is only said
who may have it, for how long, and what they are told.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from cortex.application.clock import Clock
from cortex.libs.ports.clients import Client
from cortex.libs.schemas.realtime import Breath, BreathPoint, CameraAct, LookView, Measured
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.services.camera import Followed, Moment, Nothing, Reading, Refused, Value
from cortex.services.presentation.words import count

logger = logging.getLogger(__name__)

LOOK_MS = 60_000
"""How long the camera is open for a look, so that a window can say what is left of it."""
REMEMBERED = 10
"""Looks. Of somebody who can hardly be read, a sure pulse is wrong now and then. The camera
is told what the last ones have found, and says whether one of them bears this one out."""
_PAUSED = "Cortex is paused"
_STOPPED = "Cortex has stopped"
_BUSY = {"look": "Cortex is just looking", "breath": "the breathing screen has the camera"}
_WHY = {"look": "somebody asked for a look", "breath": "somebody wanted to see their breath"}
_NAMES = ("Cortex", "macOS")


class Eyes(Protocol):
    """The camera of this Mac. It does one thing at a time, and closes by itself after it.

    What it cannot do, or not any more, it says with ``Refused`` and a sentence.
    """

    async def look(self, opened: Callable[[], None], earlier: Sequence[float]) -> Reading:
        """The pulse and the breathing of a minute. ``opened`` is called as soon as the camera
        is open: macOS may have to ask the person first. ``earlier`` are the pulses of earlier
        looks that were sure."""

    async def follow(self, tell: Callable[[Moment], None]) -> Followed:
        """Somebody's breath, five times a second, for some minutes at most."""

    async def stop(self) -> bool:
        """It is enough. This comes back within half a second, and says whether the camera is
        free again by then."""

    async def is_by_macos(self, why: str) -> bool:
        """Whether it said this because the person has not allowed it in System Settings."""


MakeEyes = Callable[[Clock, Callable[[], bool], Callable[[], bool]], Eyes]
"""Makes it. It has to be told the time, whether Cortex is paused, and whether somebody is on
a call."""


@dataclass(eq=False)
class _Turn:
    """What one window has asked for."""

    window: Client
    what: Literal["look", "breath"]
    opened: float | None = None
    """Seconds, on the clock of the event loop."""
    ended: str | None = None
    """Why it has to end, if somebody has said so. Empty: the person has had enough."""
    over: asyncio.Event = field(default_factory=asyncio.Event)

    def belongs_to(self, window: Client, act: CameraAct) -> bool:
        return self.window is window and self.what == act.what

    def say(self, about: MessageType, document: BaseModel) -> None:
        self.window.say(about.value, document.model_dump(mode="json"))


class Looking:
    """``note`` takes what Diagnostics is to know: that the camera was open, and why."""

    def __init__(
        self,
        eyes: Eyes,
        clock: Clock,
        *,
        paused: Callable[[], bool],
        note: Callable[[str], None],
        spawn: Callable[[Coroutine[Any, Any, object], str], object],
    ) -> None:
        self._eyes = eyes
        self._clock = clock
        self._paused = paused
        self._note = note
        self._spawn = spawn
        self._turn: _Turn | None = None
        self._closed = False
        self._one_begins = asyncio.Lock()
        self._pulses: deque[float] = deque(maxlen=REMEMBERED)

    # -- who wants it, and who does not any more ----------------------------

    async def press(self, window: Client, act: CameraAct) -> None:
        if not act.on:
            if (turn := self._turn) is not None and turn.belongs_to(window, act):
                await self._end(turn, "")
            return
        async with self._one_begins:
            turn = self._turn
            if turn is not None and turn.belongs_to(window, act):
                return  # It is under way. Somebody has pressed twice.
            if turn is not None and (turn.what, act.what) == ("look", "breath"):
                # Whoever begins to breathe is not looking at Diagnostics any more.
                await self._end(turn, "")
            # Nothing comes between this and the beginning.
            if not window.open:
                return
            if self._closed:
                self._refuse(window, act, _STOPPED)
            elif self._paused():
                self._refuse(window, act, _PAUSED)
            elif self._turn is not None:
                self._refuse(window, act, _BUSY[self._turn.what])
            else:
                self._turn = _Turn(window, act.what)
                self._spawn(self._carry_out(self._turn), "cortex-camera")

    def gone(self, window: Client) -> None:
        """This window is not there any more. Nobody waits for what it has asked for."""

        if self._turn is not None and self._turn.window is window:
            self._spawn(self._end(self._turn, ""), "cortex-camera-ends")

    def pause(self) -> None:
        """Cortex is paused from now on, and nothing may be measured."""

        if self._turn is not None:
            self._spawn(self._end(self._turn, _PAUSED), "cortex-camera-ends")

    async def close(self) -> None:
        """Cortex ends, and nobody opens the camera any more."""

        self._closed = True
        if self._turn is not None:
            await self._end(self._turn, _STOPPED)

    def forget(self) -> None:
        """What earlier looks have found is nobody's business any more."""

        self._pulses.clear()

    async def _end(self, turn: _Turn, why: str) -> None:
        if turn.ended is None:
            turn.ended = why
        if not await self._eyes.stop():
            logger.warning("macOS takes its time to close the camera")
        await turn.over.wait()

    # -- one turn ----------------------------------------------------------

    async def _carry_out(self, turn: _Turn) -> None:
        try:
            if turn.ended is None:
                await (self._look(turn) if turn.what == "look" else self._follow(turn))
        finally:
            self._turn = None
            turn.over.set()
            if turn.opened is not None:
                seconds = max(1, round(asyncio.get_running_loop().time() - turn.opened))
                self._note(f"The camera was open for {count(seconds, 'second')}: {_WHY[turn.what]}.")

    async def _look(self, turn: _Turn) -> None:
        def opened() -> None:
            turn.opened = asyncio.get_running_loop().time()
            turn.say(MessageType.LOOK_VIEW, LookView(until=self._clock.unix_ms() + LOOK_MS))

        try:
            found = await self._eyes.look(opened, tuple(self._pulses))
        except Refused as refused:
            why, by_macos = await self._why(turn, refused.why)
            view = LookView(refused=why, by_macos=by_macos)
        else:
            if isinstance(found.rate, Value):
                self._pulses.append(found.rate.value)
            view = LookView(
                at=self._clock.unix_ms(),
                pulse=_measured(found.rate, witnessed=found.witnessed),
                breathing=_measured(found.breathing),
            )
        turn.say(MessageType.LOOK_VIEW, view)

    async def _follow(self, turn: _Turn) -> None:
        def tell(moment: Moment) -> None:
            if turn.opened is None:
                turn.opened = asyncio.get_running_loop().time()
            points = [BreathPoint(at=point.at, height=point.height) for point in moment.points]
            turn.say(MessageType.BREATH, Breath(points=points, pulse=_so_many(moment.pulse)))

        try:
            found = await self._eyes.follow(tell)
        except Refused as refused:
            why, by_macos = await self._why(turn, refused.why)
            last = Breath(over=True, refused=why, by_macos=by_macos)
        else:
            why, by_macos = await self._why(turn, found.ended)
            last = Breath(
                over=True, pulse_before=_so_many(found.before), pulse_after=_so_many(found.after),
                refused=why, by_macos=by_macos,
            )  # fmt: skip
        turn.say(MessageType.BREATH, last)

    # -- words and numbers --------------------------------------------------

    async def _why(self, turn: _Turn, said: str) -> tuple[str, bool]:
        """Why it is over, and whether that can be changed in System Settings."""

        if turn.ended is not None:
            return turn.ended, False
        return _clause(said), bool(said) and await self._eyes.is_by_macos(said)

    def _refuse(self, window: Client, act: CameraAct, why: str) -> None:
        if act.what == "look":
            window.say(MessageType.LOOK_VIEW.value, LookView(refused=why).model_dump(mode="json"))
        else:
            last = Breath(over=True, refused=why)
            window.say(MessageType.BREATH.value, last.model_dump(mode="json"))


def _measured(found: Value | Nothing, *, witnessed: bool = False) -> Measured:
    if isinstance(found, Nothing):
        return Measured(why=found.why)
    return Measured(value=found.value, sure=found.sure, witnessed=witnessed)


def _so_many(found: Value | Nothing | None) -> float | None:
    return found.value if isinstance(found, Value) else None


def _clause(sentence: str) -> str:
    """``You are on a call.`` as a part of another sentence: ``you are on a call``."""

    said = sentence.rstrip(".")
    return said if said.startswith(_NAMES) else said[:1].lower() + said[1:]


__all__ = ["LOOK_MS", "REMEMBERED", "Eyes", "Looking", "MakeEyes"]
