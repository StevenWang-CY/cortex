"""The camera, for somebody who has asked for it.

Two things open it for as long as they last: "Look for a minute" on the page Camera, and the
breathing screen. Each is asked for by one window and told to that window alone. The camera closes
when the answer is there, when somebody has had enough, when the window is gone, with a word or
without one, and when Cortex is paused.

And there are two that somebody has switched on, and that give way to these. A glance whether
somebody is there lasts a second, and :mod:`cortex.services.following.glances` says when. While
somebody works it can stay open, and :mod:`cortex.services.watching` says for how long.

What is in a picture is the business of :mod:`cortex.services.camera`. Here it is only said
who may have it, for how long, and what they are told.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Awaitable, Callable, Coroutine, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, TypeVar

from pydantic import BaseModel

from cortex.application.clock import Clock
from cortex.libs.ports.clients import Client
from cortex.libs.schemas.realtime import Breath, BreathPoint, CameraAct, LookView, Measured
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.services.camera import (
    Followed,
    Moment,
    Nothing,
    Outline,
    Reading,
    Refused,
    Seen,
    There,
    Value,
)
from cortex.services.camera.allowed import Permission
from cortex.services.camera.cameras import Found
from cortex.services.presentation.words import count

logger = logging.getLogger(__name__)

T = TypeVar("T")

LOOK_MS = 60_000
"""How long somebody has to sit still for a look, so that a window can count down. The camera is
open for a few seconds more: it waits for the light at first, and works out at the end."""
REMEMBERED = 10
"""Looks. Of somebody who can hardly be read, a sure pulse is wrong now and then. The camera
is told what the last ones have found, and says whether one of them bears this one out."""
_PAUSED = "Cortex is paused"
_STOPPED = "Cortex has stopped"
_BUSY = {"look": "Cortex is just looking", "breath": "the breathing screen has the camera"}
_WHY = {
    "look": "because you asked for a look",
    "breath": "to show you your breath",
    "glance": "to see whether you were there",
    "asked": "while macOS asked whether Cortex may use it",
}
_NAMES = ("Cortex", "macOS")


class Light(Protocol):
    """The one beside the camera, during one use of it. The camera itself says how it is, whoever
    has ended the use, and also if that was before anything could be seen."""

    def on(self) -> None:
        """It has come on. macOS may have asked the person first."""

    def off(self, seconds: float) -> None:
        """It was on for so long. This comes once for each use in which it was, perhaps after its
        end: macOS takes its time."""


class Eyes(Protocol):
    """The camera of this Mac. It does one thing at a time, and closes by itself after it.

    What it cannot do, or not any more, it says with ``Refused`` and a sentence.
    """

    async def look(self, light: Light, earlier: Sequence[float]) -> Reading:
        """The pulse and the breathing of a minute. ``earlier`` are the pulses of earlier looks
        that were sure."""

    async def follow(self, light: Light, tell: Callable[[Moment], None]) -> Followed:
        """Somebody's breath, five times a second, for some minutes at most."""

    async def there(self, light: Light) -> There:
        """Whether somebody is in front of it, within three seconds."""

    async def watch(
        self, light: Light, tell: Callable[[Seen], None], show: Callable[[Outline], None],
        shown: Callable[[], bool], open_eye: float | None,
    ) -> str:
        """Somebody at work, for hours. ``tell`` hears of them every few seconds, and ``show`` gets
        the points of their face while ``shown`` says that they look at them. ``open_eye`` was in the
        last ``Seen``. In the end it says why it is over, or nothing if somebody has wanted that."""

    async def on_battery(self) -> bool:
        """This Mac has nothing else to live on just now."""

    async def permission(self) -> Permission:
        """What the person has told macOS about Cortex and the camera."""

    async def cameras(self) -> Sequence[Found]:
        """Those that can be chosen, the one of this Mac first."""

    async def stop(self) -> bool:
        """It is enough. This comes back within half a second, and says whether the camera is
        free again by then."""

    async def is_by_macos(self, why: str) -> bool:
        """Whether it said this because the person has not allowed it in System Settings."""


MakeEyes = Callable[[Clock, Callable[[], bool], Callable[[], bool], Callable[[], str]], Eyes]
"""Makes it. It has to be told the time, whether Cortex is paused, whether somebody is on a call,
and which camera they have chosen, if any."""


@dataclass(eq=False)
class _Turn:
    """What one window has asked for."""

    window: Client
    what: Literal["look", "breath"]
    ended: str | None = None
    """Why it has to end, if somebody has said so. Empty: the person has had enough."""
    over: asyncio.Event = field(default_factory=asyncio.Event)

    def belongs_to(self, window: Client, act: CameraAct) -> bool:
        return self.window is window and self.what == act.what

    def say(self, about: MessageType, document: BaseModel) -> None:
        self.window.say(about.value, document.model_dump(mode="json"))


def _nobody() -> None:
    """Nobody wants to know when it comes on."""


class _Light:
    """Diagnostics lists every time it was on, and why."""

    def __init__(self, note: Callable[[str], None], why: str, on: Callable[[], None]) -> None:
        self._note, self._why = note, why
        self.on = on

    def off(self, seconds: float) -> None:
        long = count(max(1, round(seconds)), "second")
        self._note(f"The camera was open for {long}, {_WHY[self._why]}.")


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
        self._glance: asyncio.Event | None = None
        """Is set when the glance is over that goes on now."""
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
                # Whoever begins to breathe is not looking at the page Camera any more.
                await self._end(turn, "")
            await self._end_the_glance()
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
        if self._glance is not None:
            self._spawn(self._end_the_glance(), "cortex-camera-ends")

    async def close(self) -> None:
        """Cortex ends, and nobody opens the camera any more."""

        self._closed = True
        await self._end_the_glance()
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

    # -- a glance ----------------------------------------------------------

    @property
    def eyes(self) -> Eyes:
        """For what can be known without opening it."""

        return self._eyes

    async def is_somebody_there(self) -> There | None:
        """``None`` if the camera stayed closed: it may not be opened, or whoever has asked for it
        goes first."""

        async def glance() -> There:
            return await self._eyes.there(self._light("glance"))

        return await self._glances(glance)

    async def watch(
        self, light: Light, tell: Callable[[Seen], None], show: Callable[[Outline], None],
        shown: Callable[[], bool], open_eye: float | None,
    ) -> str | None:
        """Look at somebody who works, until :meth:`enough` or until somebody asks for the camera.
        Says why it is over, if there is a reason that nobody has given here. ``None``: it stayed
        closed, because somebody has it."""

        async def work() -> str:
            try:
                return await self._eyes.watch(light, tell, show, shown, open_eye)
            except Refused as refused:
                return refused.why

        return await self._glances(work)

    async def enough(self) -> None:
        """Whoever has only glanced or watched has seen enough."""

        await self._end_the_glance()

    async def have_it_allowed(self) -> None:
        """Have macOS ask the person now whether Cortex may use the camera, and not at some moment
        when they read. The camera opens for that, and closes at once."""

        def close() -> None:
            self._spawn(self._eyes.stop(), "cortex-camera-ends")

        async def ask() -> None:
            await self._eyes.look(self._light("asked", close), ())

        await self._glances(ask)

    async def _glances(self, glance: Callable[[], Awaitable[T]]) -> T | None:
        if self._closed or self._paused() or self._turn is not None or self._glance is not None:
            return None
        over = self._glance = asyncio.Event()
        try:
            return await glance()
        except Refused as refused:
            logger.info("The camera stays closed: %s", refused.why)
            return None
        finally:
            self._glance = None
            over.set()

    async def _end_the_glance(self) -> None:
        if (over := self._glance) is not None:
            await self._eyes.stop()
            await over.wait()

    # -- one turn ----------------------------------------------------------

    async def _carry_out(self, turn: _Turn) -> None:
        try:
            if turn.ended is None:
                await (self._look(turn) if turn.what == "look" else self._follow(turn))
        finally:
            self._turn = None
            turn.over.set()

    async def _look(self, turn: _Turn) -> None:
        def opened() -> None:
            # Somebody may have had enough while it was still being opened.
            if turn.ended is None and not turn.over.is_set():
                until = self._clock.unix_ms() + LOOK_MS
                turn.say(MessageType.LOOK_VIEW, LookView(until=until))

        try:
            found = await self._eyes.look(self._light("look", opened), tuple(self._pulses))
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
            points = [BreathPoint(at=point.at, height=point.height) for point in moment.points]
            turn.say(MessageType.BREATH, Breath(points=points, pulse=_so_many(moment.pulse)))

        try:
            found = await self._eyes.follow(self._light("breath"), tell)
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

    def _light(self, why: str, on: Callable[[], None] = _nobody) -> Light:
        return _Light(self._note, why, on)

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


__all__ = ["LOOK_MS", "REMEMBERED", "Eyes", "Light", "Looking", "MakeEyes"]
