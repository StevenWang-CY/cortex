"""The one who has the camera. Whoever wants something from it asks here.

There are four things to ask for, one at a time. Each opens the camera, has a time limit of
its own, and has released it when the answer is there, whatever has happened.

* :meth:`Camera.there`: is somebody in front of the Mac? The light is on for a second or two,
  and the answer comes within three seconds, whatever happens.
* :meth:`Camera.look`: the pulse and the breathing of a minute, each with its doubt.
* :meth:`Camera.follow`: somebody's own breath as it happens, for the breathing screen.
* :meth:`Camera.watch`: somebody at work, for as long as they want that. It gives way to the
  others.

Importing this loads neither numpy nor anything of macOS. Both come when the camera is
opened for the first time.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable, Iterable
from concurrent.futures import Future, InvalidStateError
from functools import partial
from typing import TYPE_CHECKING, Any, Literal, Protocol, TypeVar

from cortex.services.camera.allowed import Facts
from cortex.services.camera.answers import (
    Followed,
    Moment,
    Outline,
    Reading,
    Refused,
    Seen,
    There,
)
from cortex.services.camera.urgency import awake

if TYPE_CHECKING:
    from cortex.application.clock import Clock
    from cortex.services.camera.boxes import FindsFaces
    from cortex.services.camera.session import Device, Patience, Session
    from cortex.services.camera.use import Use

logger = logging.getLogger(__name__)

S = TypeVar("S")
T = TypeVar("T")
Verb = Literal["there", "look", "follow", "watch"]

PEEK, LOOK, FOLLOW, WATCH = 2.9, 60.0, 6 * 60.0, 4 * 60 * 60.0
"""Seconds after which it is said whether somebody is there, that somebody is looked at, that
they breathe along and that they are watched at most."""
MORE = 8.0
"""Seconds that a look may take longer: until the first picture, until the light is right,
and for a moment in which the face was not to be seen."""
ANYTHING = 100.0
"""Seconds more, after which a look or a breath has an answer also if the work hangs. macOS
may first have to ask the person whether Cortex may use the camera."""
STOPPED = 0.45
"""Seconds after which :meth:`Camera.stop` comes back, at the latest."""
RELEASED = 1.0
"""Seconds that an answer waits for the light to go out."""
HANDED_OVER = 2.0
"""Seconds that a use waits until the one before it has released the camera."""

_TOO_BUSY = "This Mac is too busy."
_BUSY: dict[Verb, str] = {
    "there": "Cortex is just looking whether you are there.",
    "look": "Cortex is already looking for a minute.",
    "follow": "The breathing screen is using the camera.",
    "watch": "Cortex is watching while you work.",
}
_GIVES_WAY: dict[Verb, tuple[Verb, ...]] = {
    "there": ("follow",), "look": (), "follow": (), "watch": ("look", "follow"),
}
"""What nobody has just asked for ends when somebody wants the camera."""


def _nobody_looks(_: Outline) -> None:
    pass


class Hardware(Protocol):
    """What this Mac has for it."""

    def device(self, chosen: str | None, now: Callable[[], float]) -> Device:
        """The camera with this identifier, or the built-in one. Its frames bear the time of
        this clock."""

    def faces(self) -> FindsFaces:
        """Something that finds faces, and is ready to."""


class OfThisMac:
    """AVFoundation and Vision."""

    def device(self, chosen: str | None, now: Callable[[], float]) -> Device:
        from cortex.services.camera.capture import Capture

        return Capture(chosen, now)

    def faces(self) -> FindsFaces:
        from cortex.services.camera.faces import Faces

        faces = Faces()
        faces.warm()
        return faces


class Turn:
    """One thing that was asked for, until it has its answer. It is made in the event loop of
    whoever asks."""

    def __init__(self, verb: Verb) -> None:
        self.verb = verb
        self.answer: Future[Any] = Future()
        self.ended: str | None = None
        """Why, if it was ended early."""
        self.so_far: Callable[[str], Any] | None = None
        """What the answer is then, if it is worth something. It is given the reason that the
        person is to hear, or nothing if it is their own."""
        self._loop = asyncio.get_running_loop()
        self._close: Callable[[float], object] | None = None
        self._lock = threading.Lock()

    def is_waited_for(self) -> bool:
        """Not if their loop has stopped or was closed, for then nobody can say any more that
        they have had enough."""

        return self._loop.is_running()

    def end(self, why: str, *, told: bool = False) -> None:
        """Whoever waits gets an answer at once, and the camera closes. For any thread.

        ``told``: nobody has wanted this, so what there is so far comes with the reason.
        """

        with self._lock:
            if self.ended is None:
                self.ended = why
        if self.so_far is not None:
            self.done(self.so_far(why if told else ""))
        self.failed(why)
        self.close(0.0)

    def closes(self, close: Callable[[float], object]) -> None:
        """How the camera is closed that is opened for this turn."""

        with self._lock:
            self._close = close
        if self.ended is not None:
            close(0.0)

    def close(self, within: float) -> None:
        """Close it, and wait at most for so many seconds until it is released."""

        with self._lock:
            close = self._close
        if close is not None:
            close(within)

    def done(self, answer: Any) -> None:
        try:
            self.answer.set_result(answer)
        except InvalidStateError:
            pass  # It has one already.

    def failed(self, why: str) -> None:
        try:
            self.answer.set_exception(Refused(why))
        except InvalidStateError:
            pass

    def tell(self, sink: Callable[[S], None], news: S) -> None:
        if self.answer.done():
            return
        try:
            sink(news)
        except Exception as error:
            logger.info("Nobody listens to the camera any more: %s", type(error).__name__)
            self.end("Nobody listens any more.")


class Camera:
    """The owner of the camera. There is one of it in a program.

    Every time that it tells is one of ``clock``. ``chosen`` gives the identifier of the
    camera that the person has chosen, if they have. The verbs are for the event loop.
    :meth:`end` can be called from any thread.
    """

    def __init__(
        self,
        facts: Facts,
        clock: Clock,
        *,
        chosen: Callable[[], str | None] = lambda: None,
        hardware: Hardware | None = None,
        patience: Patience | None = None,
    ) -> None:
        self.facts = facts
        self.clock = clock
        self.chosen = chosen
        self.hardware = hardware or OfThisMac()
        self.patience = patience
        self._lock = threading.Lock()
        self._turn: Turn | None = None
        self._session: Session | None = None
        """The last one that was opened. Until it is released there is no other."""

    async def there(self) -> There:
        """Whether somebody is in front of the camera. The answer comes within three seconds.

        It is :class:`Refused` if the camera may not be opened. Whatever happens after that,
        nobody can tell: the Mac is too busy, the lid is closed, the breathing screen needs
        the camera.
        """

        known: list[There] = ["cannot tell"]

        def work(turn: Turn) -> There:
            from cortex.services.camera import verbs

            known[0] = verbs.there(self._opened(turn, PEEK))
            return known[0]

        turn = Turn("there")
        turn.so_far = lambda _: known[0]
        return await self._run(turn, work, PEEK)

    async def look(self, seconds: float = LOOK, earlier: Iterable[float] = ()) -> Reading:
        """The pulse and the breathing of the next minute.

        ``earlier`` are the rates of the last looks that were sure, ten of them at most.
        Whoever asks keeps them, and nobody writes them down. If one of them is about the
        same, the answer is ``witnessed``.
        """

        before = tuple(earlier)

        def work(turn: Turn) -> Reading:
            from cortex.services.camera import verbs

            return verbs.look(self._opened(turn, seconds + MORE), seconds, before)

        return await self._run(Turn("look"), work, seconds + MORE + ANYTHING)

    async def follow(self, sink: Callable[[Moment], None], seconds: float = FOLLOW) -> Followed:
        """Tell ``sink`` five times a second how far somebody has breathed in.

        It is called in the event loop. If it raises, there is nobody to tell any more. If it
        is stopped, by whomever, the answer is what has been found until then.
        """

        loop = asyncio.get_running_loop()

        def work(turn: Turn) -> Followed:
            from cortex.services.camera import verbs

            def tell(moment: Moment) -> None:
                loop.call_soon_threadsafe(turn.tell, sink, moment)

            return verbs.follow(self._opened(turn, seconds), tell)

        return await self._run(Turn("follow"), work, seconds + ANYTHING)

    async def watch(
        self,
        sink: Callable[[Seen], None],
        seconds: float = WATCH,
        *,
        show: Callable[[Outline], None] = _nobody_looks,
        shown: Callable[[], bool] = bool,
        open_eye: float | None = None,
    ) -> str:
        """Tell ``sink`` every few seconds what is to be seen of somebody who works, and ``show`` the
        points of their face a few times a second, for as long as ``shown`` says that they look at
        them. That is asked from another thread. ``open_eye`` was in the last ``Seen`` before.

        Both are called in the event loop. The answer is a sentence about why it is over, or
        nothing if its time was, or if whoever has asked for it had enough.
        """

        loop = asyncio.get_running_loop()

        def work(turn: Turn) -> str:
            from cortex.services.camera import verbs

            def tell(seen: Seen) -> None:
                loop.call_soon_threadsafe(turn.tell, sink, seen)

            def tell_points(points: Outline) -> None:
                loop.call_soon_threadsafe(turn.tell, show, points)

            return verbs.watch(self._opened(turn, seconds), tell, tell_points, shown, open_eye)

        turn = Turn("watch")
        turn.so_far = str
        return await self._run(turn, work, seconds + ANYTHING)

    async def stop(self) -> bool:
        """End whatever runs. This comes back within half a second.

        It says whether the camera is released by then. If macOS takes longer, the release
        goes on, and nothing opens the camera again before it is through.
        """

        released = self.end()
        if released is None:
            return True
        done, _ = await asyncio.wait({asyncio.wrap_future(released)}, timeout=STOPPED)
        return bool(done)

    def end(self) -> Future[None] | None:
        """The same without waiting. The future is done when the camera is released."""

        with self._lock:
            turn = self._turn
        if turn is not None:
            turn.end("It was stopped.")
        with self._lock:
            return None if self._session is None else self._session.released

    def now(self) -> float:
        """Seconds on the clock that goes on while the Mac sleeps."""

        return self.clock.continuous_ns() / 1_000_000_000

    # -- one turn ------------------------------------------------------------

    async def _run(self, turn: Turn, work: Callable[[Turn], T], longest: float) -> T:
        """The answer of the work, after ``longest`` seconds at the latest."""

        with self._lock:
            now = self._turn
            if now is not None and not now.answer.done():
                if turn.verb not in _GIVES_WAY[now.verb]:
                    raise Refused(_BUSY[now.verb])
                now.end("Somebody else needs the camera.")
            self._turn = turn
        too_long = partial(turn.end, _TOO_BUSY, told=True)
        late = asyncio.get_running_loop().call_later(longest, too_long)
        try:
            threading.Thread(
                target=self._work, args=(turn, work), name=turn.verb, daemon=True
            ).start()
        except RuntimeError:  # There is no thread to be had.
            turn.failed(_TOO_BUSY)
        try:
            answer: T = await asyncio.wrap_future(turn.answer)
            return answer
        finally:
            late.cancel()
            # Also if whoever has asked is gone.
            turn.end("Nobody waits for it any more.")
            with self._lock:
                if self._turn is turn:
                    self._turn = None

    def _work(self, turn: Turn, work: Callable[[Turn], object]) -> None:
        """The thread of a turn. Everything that takes time is done in it.

        Of an error only the sentence or the kind goes on. The error itself holds on to the
        pictures that were being worked on.
        """

        try:
            with awake():
                answer = work(turn)
        except Refused as refused:
            turn.close(RELEASED)
            turn.failed(refused.why)
        except Exception as error:
            logger.warning("The work on the pictures failed: %s", type(error).__name__)
            turn.close(RELEASED)
            turn.end("The camera could not be used.", told=True)
        else:
            turn.close(RELEASED)
            turn.done(answer)

    def _opened(self, turn: Turn, longest: float) -> Use:
        from cortex.services.camera.use import Use

        return Use(turn, self, longest)

    def had_it_just_now(self, seconds: float) -> bool:
        """Whether the camera was still Cortex's own in the last seconds."""

        with self._lock:
            session = self._session
        return session is not None and session.had_it(seconds)

    def open(self, turn: Turn, session: Session) -> None:
        """Open this one for this turn, when the last one is released.

        A turn that somebody has ended meanwhile does not begin. It must not touch the last
        session either: that may be the one of the turn after it.
        """

        def go_on() -> None:
            if turn.ended is not None:
                raise Refused(turn.ended)

        with self._lock:
            go_on()
            before = self._session
        if before is not None and not before.close(HANDED_OVER):
            raise Refused("macOS has not released it yet.")
        with self._lock:
            go_on()
            self._session = session
            turn.closes(session.close)
            session.open()
