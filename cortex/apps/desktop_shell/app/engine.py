"""The daemon in this program. It has a thread and a loop of its own, and no window knows that.

Windows hear one thing after the other, in their own thread, and what they say is taken in the
order in which it was said. A daemon that has ended is not begun again: the next one is another
turn, and what was still on its way from the one before reaches nobody.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, Protocol
from uuid import uuid4

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from cortex.apps.desktop_shell.views.now import Away, Running, Trouble, away
from cortex.libs.schemas.ws_message_types import MessageType

if TYPE_CHECKING:
    from cortex.services.api_gateway.websocket_server import Hear, Joined

logger = logging.getLogger(__name__)

_Letter = tuple[str, dict[str, Any], str | None]
"""What about, what, and the name of the question it asks or answers."""
_BEGUN: Final = "begun"
_SAID: Final = "said"
_OVER: Final = "over"
_LAST_WORDS: Final = 2.0
"""Seconds in which it still hears what was said before somebody ended it."""
SLOW: Final = 20.0
"""Seconds. A start takes a few, and after so many of them somebody wants to know more."""

Which = Callable[[BaseException, bool], Trouble]
"""Finds out which failure an error is. The second one says whether Cortex had begun."""


class Ended(RuntimeError):
    """It has ended in order, and nobody here asked it to."""


class Slow(TimeoutError):
    """It is still beginning."""


class Daemon(Protocol):
    """What a program needs of it."""

    begun: asyncio.Event

    async def run(self) -> None: ...
    async def stop(self) -> None: ...
    async def join(self, name: str, hear: Hear) -> Joined: ...


@dataclass(frozen=True, slots=True)
class Standing:
    """How it is with Cortex. ``trouble`` is why it is not there, if nobody here wanted that."""

    running: Running
    trouble: Trouble | None = None

    @property
    def away(self) -> Away | None:
        """What is said about it, and what helps. Nothing while it is there."""

        return away(self.running, self.trouble)


class Engine(QObject):
    """Begins it, ends it, and carries letters in both directions."""

    stands = Signal(object)
    """A ``Standing``, each time it is another one."""
    heard = Signal(str, object, object)
    """What about, what was said, and which question of the daemon it asks, or ``None``. It only
    comes while Cortex is there."""
    _came = Signal(object, str, object)

    def __init__(self, make: Callable[[], Daemon] | None, which: Which) -> None:
        """``make`` builds a daemon. It is called in its thread, because to load all of it takes
        a moment."""

        super().__init__()
        self._which = which
        self.standing = Standing("starting")
        """From the first moment: an app that shows itself is about to start it."""
        self._name = f"desktop_{uuid4().hex}"
        self._make = make or _the_daemon
        self._turn: _Turn | None = None
        self._again = False
        self._long = QTimer(self, singleShot=True, interval=round(1000 * SLOW))
        self._long.timeout.connect(self._takes_long)
        self._came.connect(self._take, Qt.ConnectionType.QueuedConnection)

    def start(self) -> None:
        """If it is just ending, it begins again as soon as it is gone."""

        if self._turn is not None:
            self._again = self.standing.running == "stopping"
            return
        self._stand(Standing("starting"))
        self._turn = _Turn(self._make, self._name, self._came.emit)
        self._long.start()
        self._turn.begin()

    def explain(self, trouble: Trouble) -> None:
        """Somebody has found out more about why it did not begin."""

        if self.standing.running == "stopped":
            self._stand(Standing("stopped", trouble))

    def stop(self) -> None:
        """Have it end in order, wherever it is by then."""

        self._again = False
        if self._turn is not None and self.standing.running != "stopping":
            self._stand(Standing("stopping"))
            self._turn.end()

    def say(
        self, about: MessageType, payload: Mapping[str, Any], *,
        name: str | None = None, answers: str | None = None,
    ) -> bool:
        """Say something to Cortex. ``False`` if it is not there to hear it.

        ``name`` is that of a question. Its answer comes with the same one. ``answers`` is the
        name of a question that Cortex has asked.
        """

        if self._turn is None or self.standing.running != "running":
            return False
        self._turn.say((about.value, dict(payload), answers or name), first=answers is not None)
        return True

    def is_gone(self, within: float) -> bool:
        """Wait for its end, but not for longer. Nothing else happens in this thread meanwhile."""

        return self._turn is None or self._turn.is_gone(within)

    # -- what comes from the other thread --------------------------------------

    def _take(self, turn: _Turn, what: str, news: Any) -> None:
        if turn is not self._turn:
            return
        if what == _SAID:
            self.heard.emit(*news)
        elif what == _BEGUN:
            if self.standing.running == "starting":
                self._stand(Standing("running"))
        else:
            self._end(news)

    def _end(self, error: BaseException | None) -> None:
        before, self._turn = self.standing.running, None
        if error is None and before != "stopping":
            error = Ended("somebody else has ended it")
        trouble = self._which(error, before != "starting") if error is not None else None
        if trouble is not None:
            # That somebody else has its place says all there is to say.
            well_known = trouble.kind in ("already", "taken")
            logger.error("Cortex is not there: %s", error, exc_info=None if well_known else error)
        self._stand(Standing("stopped", trouble))
        if self._again:
            self._again = False
            self.start()

    def _takes_long(self) -> None:
        self._stand(Standing("starting", self._which(Slow(), False)))

    def _stand(self, now: Standing) -> None:
        if now.running != "starting":
            self._long.stop()
        if now != self.standing:
            self.standing = now
            self.stands.emit(now)


class _Turn:
    """One life of the daemon, from its first moment to its last. Nothing in here touches a
    window: ``tell`` hands everything over to the thread they live in."""

    def __init__(
        self, make: Callable[[], Daemon], name: str, tell: Callable[[_Turn, str, object], object]
    ) -> None:
        self._make = make
        self._name = name
        self._tell_there = tell
        # It is there from the start, so whoever comes too early is heard as well.
        self._loop = asyncio.new_event_loop()
        self._letters: asyncio.Queue[_Letter] = asyncio.Queue()
        self._answers: asyncio.Queue[_Letter] = asyncio.Queue()
        self._wanted = asyncio.Event()
        """Somebody wants it to end."""
        self._thread = threading.Thread(target=self._live, name="cortex-daemon", daemon=True)

    # -- from the windows' thread ----------------------------------------------

    def begin(self) -> None:
        self._thread.start()

    def end(self) -> None:
        self._have(self._wanted.set)

    def say(self, letter: _Letter, *, first: bool) -> None:
        """An answer goes ``first``: what was said before it may be waiting for just this."""

        self._have((self._answers if first else self._letters).put_nowait, letter)

    def is_gone(self, within: float) -> bool:
        self._thread.join(within)
        return not self._thread.is_alive()

    def _have(self, done: Callable[..., object], *what: object) -> None:
        # It has ended by itself, and its last word is still on its way to the window.
        with suppress(RuntimeError):
            self._loop.call_soon_threadsafe(done, *what)

    # -- in its own thread -----------------------------------------------------

    def _live(self) -> None:
        trouble: BaseException | None = None
        try:
            with asyncio.Runner(loop_factory=lambda: self._loop) as runner:
                runner.run(self._life())
        except BaseException as error:
            trouble = error
        self._tell(_OVER, trouble)

    async def _life(self) -> None:
        if self._wanted.is_set():
            return
        daemon = self._make()
        living = asyncio.create_task(daemon.run(), name="cortex-daemon")
        talking = asyncio.create_task(self._talk(daemon))
        wanted = asyncio.create_task(self._wanted.wait())
        try:
            # Whoever wants the end does not wait for a beginning, which may hang. The daemon ends
            # that by itself, wherever it is by then.
            await asyncio.wait({living, talking, wanted}, return_when=asyncio.FIRST_COMPLETED)
            if talking.done():
                talking.result()
            if not living.done():
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._letters.join(), _LAST_WORDS)
        finally:
            for other in (talking, wanted):
                other.cancel()
            if not living.done():
                await daemon.stop()
        await living

    async def _talk(self, daemon: Daemon) -> None:
        """From its beginning on, in both directions. This comes back only by failing."""

        await daemon.begun.wait()
        self._tell(_BEGUN, None)
        line = await daemon.join(self._name, self._hear)
        await asyncio.gather(self._carry(line, self._letters), self._carry(line, self._answers))

    def _hear(self, about: str, payload: dict[str, Any], question: str | None) -> None:
        self._tell(_SAID, (about, payload, question))

    async def _carry(self, line: Joined, letters: asyncio.Queue[_Letter]) -> None:
        """One after the other: a press may depend on what the one before has done."""

        while True:
            about, payload, name = await letters.get()
            try:
                await line.say(about, payload, answers=name)
            except Exception:
                logger.exception("What a window said about %s was lost", about)
            finally:
                letters.task_done()

    def _tell(self, what: str, news: object) -> None:
        # There is no window any more once the program is about to end.
        with suppress(RuntimeError):
            self._tell_there(self, what, news)


def _the_daemon() -> Daemon:
    from cortex.services.runtime_daemon import CortexDaemon

    return CortexDaemon()


__all__ = ["Daemon", "Ended", "Engine", "Slow", "Standing"]
