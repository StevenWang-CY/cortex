"""Runs the node of one link: keeps what it wants kept, sends what it wants sent, wakes it now
and then.

One rule holds for everything a node answers: **keep it, then send it, then tell it.** What it
wants kept is written in one transaction, or not at all. If that fails, the node knows more than
the disk, so it is thrown away, and another one is built from there. The same goes for a node
that has read something no relay would write.

All of this happens one thing at a time. Nobody waits for the network in it, and whoever is told
hears it later, from a task of its own: they may want something of the node themselves.

A Mac sleeps in the middle of everything. So before each letter and at each look two clocks are
compared, one of which goes on during sleep. If this Mac has slept, the node looks at its floor
first, and whatever it still showed is taken away, before anything that was sent meanwhile is
read. Then it dials anew: no connection survives that, whatever it looks like from here.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, NoReturn, Protocol, TypeVar

from cortex.application.clock import Clock
from cortex.application.pace import next_look, wait_until
from cortex.link.connection import (
    CLOCK_WAS_SET,
    Line,
    Patience,
    Unreached,
    dial,
    is_here,
    way_out,
)
from cortex.link.outcome import FloorMoved, Instant, Left, News, Outcome, Trouble
from cortex.link.shared import Shared
from cortex.link.wire import Malformed
from cortex.storage.database import StorageError

if TYPE_CHECKING:
    from cortex.link.node import Node

logger = logging.getLogger(__name__)

T = TypeVar("T")

IN_USE, AWAY = 10.0, 30.0
"""Seconds between two looks at the floor, the shares and the log."""
_STILL_HERE: Final = 60.0
"""Seconds since the last touch after which nobody is taken to be at this Mac."""
_NAP_MS: Final = 1_000
"""By so much the clock that counts sleep runs ahead before this Mac is said to have slept."""
_A_GOOD_ONE: Final = 60.0
"""Seconds that a connection has to last before the next try is as soon as the first."""
_HAS_GONE_WITHIN: Final = 1.0
"""Seconds that the first letter after sleep waits for whoever is told that the floor is gone."""


class Shut(Exception):
    """There is no node now, or no link any more."""


@dataclass(frozen=True, slots=True)
class Opened:
    """This Mac takes part from here on. What the link says holds, whoever has heard of it."""


@dataclass(frozen=True, slots=True)
class PauseOver:
    """One of those that hold on all Macs is over. If time has ended it, nobody has written
    anything, and nothing else tells of it."""


Told = News | Opened | PauseOver
"""Whatever is told of a link for as long as there is one."""


class Barred(Exception):
    """This Mac cannot take part, and only a person can change that. ``over`` says whether they have,
    where that can be seen without asking them."""

    def __init__(self, why: str, over: Callable[[], bool] | None = None) -> None:
        super().__init__(why)
        self.why, self.over = why, over


@dataclass(frozen=True, slots=True)
class Surroundings:
    """What the driver asks of the Mac around it."""

    idle: Callable[[], float | None]
    """For how many seconds nobody has touched this Mac, or ``None`` if nobody can be there."""
    paused: Callable[[], bool]
    """While this is so, nobody asks whether somebody is there."""
    door: Callable[[], str | None]
    """The key to the door of the relay, if there is one."""
    build: Callable[[], Awaitable[Node]]
    """Makes the node from what is on the disk. Raises :class:`Barred` if there cannot be one."""
    speaks: Callable[[], tuple[bool, bool]]
    """Whether Cortex may suggest anything on this Mac, and whether also while the others cannot
    be reached."""


class Shelf(Protocol):
    """Where the node writes. Of a link that is only being founded that is no disk yet."""

    async def keep(self, records: Mapping[str, Any]) -> None: ...


class Driver:
    """``turn`` is held by whoever does something to the node, or to what it has written down.
    ``tell`` takes the news in the order in which they happen, and does not wait. ``told`` comes
    back when everything has been carried out that was told so far. ``changed`` is called when
    something that a person could see of the link is another now."""

    def __init__(
        self,
        relay: str,
        space: str,
        store: Shelf,
        clock: Clock,
        around: Surroundings,
        *,
        state: Shared,
        turn: asyncio.Lock,
        tell: Callable[[Told], None],
        told: Callable[[], Awaitable[None]],
        changed: Callable[[], None],
        patience: Callable[[], Patience] = Patience,
    ) -> None:
        self._relay, self._space = relay, space
        self._store = store
        self._clock = clock
        self._around = around
        self._turn = turn
        self._tell, self._told, self._changed = tell, told, changed
        self._patience = patience

        self.node: Node | None = None
        self.state = state
        """What the Macs agree on, as it stands on the disk."""
        self._line: Line | None = None
        self._is_open = asyncio.Event()
        self._is_shut = asyncio.Event()
        self._is_shut.set()
        self._is_over = asyncio.Event()
        self._try_again = asyncio.Event()
        self._look_now = asyncio.Event()
        self._dial_now = asyncio.Event()
        self._answered = asyncio.Event()
        self.has_left = asyncio.Event()
        """The goodbye of this Mac is with the relay."""

        self.barred = ""
        """Why there is no node, if nobody but a person can change that."""
        self.unreached = ""
        """Why there is no connection, as far as somebody could do something about it."""
        self.connecting = True
        """It is tried for the first time since the start, or since the last connection."""
        self.apart_since: int | None = clock.unix_ms()
        """Since when nobody can be reached. Unix milliseconds."""
        self.troubles: dict[str, Trouble] = {}
        self._said_here: dict[str, Trouble] = {}
        """Those that have come up on this connection."""
        self.refused: dict[str, str] = {}
        """Macs that the relay has not let in, and why."""
        self.need_not_be_told: set[str] = set()
        """Macs that were shut out and have heard of it, or have never come."""

        self._pauses: set[str] = set()
        """The names of those that held at the last look."""
        self._away = self._woken = False
        self._slept = self._sleep_so_far()
        self._has_gone = asyncio.Event()
        """Nothing is on the screen any more from before this Mac has slept."""
        self._has_gone.set()
        self._net = way_out()

    # -- as long as there is this link -------------------------------------------

    async def run(self) -> None:
        """Until :meth:`stop`. It hangs up before it comes back."""

        async with asyncio.TaskGroup() as tasks:
            parts = [
                tasks.create_task(part)
                for part in (self._stay_open(), self._stay_connected(), self._look_around())
            ]
            await self._is_over.wait()
            for part in parts:
                part.cancel()

    def stop(self) -> None:
        """This Mac belongs to this link no longer."""

        self.node = None
        self._is_over.set()
        self._is_open.clear()
        self._is_shut.clear()
        self._answered.set()

    # -- one thing at a time -----------------------------------------------------

    async def act(self, work: Callable[[Node, Instant], tuple[T, Outcome]]) -> T:
        """Let the node answer something. Raises :class:`Shut` if there is none, or whatever has
        gone wrong. Then there is none for a moment."""

        async with self._turn:
            if (node := self.node) is None:
                raise Shut
            were, connected = node.macs, node.here
            try:
                result, out = work(node, self.now())
                try:
                    await self._store.keep(out.keep)
                except asyncio.CancelledError:
                    # The database ends what it has begun, so it is on the disk all the same.
                    self._carry_out(node, out)
                    raise
            except asyncio.CancelledError:
                raise
            except Exception:
                self._throw_away()
                raise
            self.need_not_be_told |= (were - node.macs) & connected
            self._carry_out(node, out)
            return result

    async def do(self, work: Callable[[Node, Instant], Outcome]) -> None:
        """The same if nobody waits for a word."""

        await self.act(lambda node, now: (None, work(node, now)))

    def _carry_out(self, node: Node, out: Outcome) -> None:
        self.state = node.state
        if self._line is not None:
            for letter in out.send:
                self._line.say(letter)
            if out.hang_up:
                self._line.say_goodbye()
        for news in out.news:
            if isinstance(news, Left):
                self.has_left.set()
            elif isinstance(news, FloorMoved):
                # The shares follow the person.
                self.look_now()
            elif isinstance(news, Trouble) and news.what == "not let in":
                self.refused[news.mac] = news.detail or news.what
            elif isinstance(news, Trouble):
                self._said_here[news.what] = self.troubles[news.what] = news
            self._tell(news)
        self._answered.set()

    def _throw_away(self) -> None:
        if self._is_over.is_set():
            return
        if self.node is not None and self.node.floor.holder == self.node.mac:
            # The next one has not been given the right to speak, and would never say that it is over.
            self._tell(FloorMoved(None))
        self.node = None
        self._is_open.clear()
        self._is_shut.set()
        self._answered.set()
        if self._line is not None:
            self._line.cut()

    async def until(self, true: Callable[[Node], bool]) -> None:
        """Wait for something that the node will hear from somebody else."""

        while self.node is None or not true(self.node):
            if self._is_over.is_set():
                raise Shut
            self._answered.clear()
            await self._answered.wait()

    def now(self) -> Instant:
        return Instant(self._clock.unix_ms(), self._clock.continuous_ns() // 1_000_000)

    @property
    def is_up(self) -> bool:
        return self.node is not None and self.node.connection == "up"

    # -- having a node -------------------------------------------------------------

    async def _stay_open(self) -> NoReturn:
        patience = self._patience()
        while True:
            await self._is_shut.wait()
            self._try_again.clear()
            wait: float | None = None
            over: Callable[[], bool] | None = None
            try:
                async with self._turn:
                    self.node = await self._around.build()
                    self.state, self.barred = self.node.state, ""
                    self._is_shut.clear()
                    self._is_open.set()
                self._answered.set()
                self._tell(Opened())
                patience.restore()
            except Barred as error:
                self.barred, over = error.why, error.over
            except Exception as error:
                logger.warning("The link cannot be taken up: %s", type(error).__name__)
                wait = patience.next()
            self._changed()
            if self._is_shut.is_set():
                await self._wait_for_a_reason(wait, over)

    async def _wait_for_a_reason(self, wait: float | None, over: Callable[[], bool] | None) -> None:
        """Until it is worth trying to have a node again."""

        clock = asyncio.get_running_loop().time
        if over is None:
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(wait):
                    await self._try_again.wait()
            return
        while not self._try_again.is_set() and not over():
            self._look_now.clear()
            await wait_until(next_look(IN_USE, clock()), self._look_now)

    def try_again(self) -> None:
        """Whatever was in the way may not be any more."""

        self._try_again.set()
        self.look_now()
        self.dial_now()

    # -- being connected -----------------------------------------------------------

    async def _stay_connected(self) -> NoReturn:
        patience, at_once = self._patience(), False
        while True:
            await self._is_open.wait()
            began, goodbye = self._clock.continuous_ns(), 0
            try:
                goodbye = await self._one_connection()
            except Exception:
                logger.exception("A connection to the relay ended as none should")
            if (self._clock.continuous_ns() - began) / 1e9 >= _A_GOOD_ONE:
                patience.restore()
            # A relay whose clock was set is back already. But not again and again.
            at_once = goodbye == CLOCK_WAS_SET and not at_once
            if at_once:
                continue
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(patience.next()):
                    await self._dial_now.wait()
                    patience.restore()

    async def _one_connection(self) -> int:
        """From the dialling to the goodbye, whose number it returns."""

        try:
            line = await self._reach()
        except Unreached as error:
            self.connecting, self.unreached = False, error.why
            self._answered.set()
            self._changed()
            return 0
        try:
            async with self._turn:
                # Whatever was meant for the last connection has gone there, or nowhere.
                self._line, self._said_here = line, {}
            await self._listen(line)
        finally:
            try:
                await self._is_apart()
            finally:
                await line.end()
        return line.goodbye

    async def _is_apart(self) -> None:
        async with self._turn:
            self._line = None
            if self.node is not None:
                self.node.disconnected()
        if self.apart_since is None:
            self.apart_since, self.connecting = self._clock.unix_ms(), True
        self._answered.set()
        self._changed()

    async def _reach(self) -> Line:
        """Dial, and begin anew whenever somebody says that now is the time. The try that goes on
        may be from before this Mac slept, or from another network. Nobody will ever answer that
        one, and it takes a quarter of a minute to be certain."""

        while True:
            self._dial_now.clear()
            if (door := self._around.door()) is None:
                raise Unreached("door key")
            dialling = asyncio.create_task(dial(self._relay, f"/v1/link/{self._space}", door=door))
            again = asyncio.create_task(self._dial_now.wait())
            line: Line | None = None
            try:
                await asyncio.wait({dialling, again}, return_when=asyncio.FIRST_COMPLETED)
                if dialling.done():
                    line = dialling.result()
                    return line
            finally:
                # Nothing is waited for here. Whoever ends this link in that moment would lose the line.
                again.cancel()
                if line is None:
                    dialling.cancel()
                    dialling.add_done_callback(_cut_what_came)

    async def _listen(self, line: Line) -> None:
        """Hand every letter to the node, until there are no more or one of them is none."""

        while (letter := await self._next(line)) is not None:
            if self._has_slept():
                with contextlib.suppress(Shut, StorageError):
                    await self._look()
            await self._has_gone.wait()
            if not await self._read(letter):
                return

    async def _next(self, line: Line) -> dict[str, Any] | None:
        try:
            return await line.hear()
        except Malformed as error:
            logger.warning("The relay writes what no relay would: %s", error)
            async with self._turn:
                self._throw_away()
            return None

    async def _read(self, letter: dict[str, Any]) -> bool:
        was_up = self.is_up
        try:
            await self.do(lambda node, now: node.receive(letter, now))
        except (Shut, StorageError, Malformed) as error:
            logger.warning("A letter could not be taken: %s", type(error).__name__)
            return False
        if self.is_up and not was_up:
            self.connecting, self.unreached, self.apart_since = False, "", None
            self.troubles = dict(self._said_here)
            self._changed()
        return True

    # -- looking around --------------------------------------------------------------

    async def _look_around(self) -> NoReturn:
        clock = asyncio.get_running_loop().time
        while True:
            await self._is_open.wait()
            self._look_now.clear()
            every = AWAY
            try:
                every = await self._look()
            except (Shut, StorageError) as error:
                logger.warning("The link could not be looked after: %s", type(error).__name__)
            except Exception:
                logger.exception("The link could not be looked after")
            at = next_look(every, clock())
            if (left := self._until_a_pause_is_over()) is not None:
                at = min(at, clock() + left)
            await wait_until(at, self._look_now)

    def _until_a_pause_is_over(self) -> float | None:
        """Seconds. That is to be noticed in that very moment, and to be told."""

        if self.node is None:
            return None
        now, before = self.now(), self._pauses
        self._pauses = set(self.node.pauses(now))
        if before - self._pauses:
            self._tell(PauseOver())
        left = self.node.next_end(now)
        return None if left is None else left / 1000 + 0.01

    async def _look(self) -> float:
        """Look after the floor, the shares and the log. Says when to look again."""

        slept, net = self._has_slept(), way_out()
        self._slept = self._sleep_so_far()
        paused = self._around.paused()
        idle = None if paused else self._around.idle()
        before = self._what_shows()
        if slept:
            self._has_gone.clear()
        try:
            await self.do(lambda node, now: self._see(node, now, idle, paused))
            if slept:
                with contextlib.suppress(TimeoutError):
                    async with asyncio.timeout(_HAS_GONE_WITHIN):
                        await self._told()
        finally:
            if slept:
                self._has_gone.set()
        if self._what_shows() != before:
            self._changed()
        moved, self._net = net != self._net, net
        if slept or (moved and not is_here(self._relay)):
            if self._line is not None:
                self._line.cut()
            self.dial_now()
        return IN_USE if idle is not None and idle < _STILL_HERE else AWAY

    def _see(self, node: Node, now: Instant, idle: float | None, paused: bool) -> Outcome:
        node.speaks, apart = self._around.speaks()
        node.alone = "share" if apart else "quiet"
        if idle is None and not paused:
            # It is locked, or the screen is off. Nobody can be here.
            if not self._away:
                self._away = True
                return node.going_to_sleep(now)
            return node.tick(now)
        if self._away or self._woken:
            self._away = self._woken = False
            node.woke()
        if idle is not None:
            node.touched(now, round(idle * 1000))
        return node.tick(now)

    def _what_shows(self) -> object:
        """What somebody could see of the link that comes without any news."""

        node = self.node
        return None if node is None else (node.floor.held(self.now().steady_ms), node.unsent)

    def look_now(self) -> None:
        self._look_now.set()

    def dial_now(self) -> None:
        self._dial_now.set()

    def _sleep_so_far(self) -> int:
        """How long this Mac has slept since it was started, in milliseconds."""

        return (self._clock.continuous_ns() - self._clock.monotonic_ns()) // 1_000_000

    def _has_slept(self) -> bool:
        return self._sleep_so_far() - self._slept > _NAP_MS

    # -- going to sleep, waking, ending ------------------------------------------------

    async def fall_asleep(self) -> None:
        """Give back the floor and the shares, and wait until that has gone out."""

        await self.do(lambda node, now: node.going_to_sleep(now))
        if self._line is not None:
            await self._line.drained()

    def wake_up(self) -> None:
        """The screen is on again. Whether somebody sits there is what the next look finds out."""

        self._woken = True
        self.look_now()
        self.dial_now()

    async def everything_is_told(self) -> None:
        """Wait until the relay has all that this Mac has written, or cannot be reached."""

        await self.until(lambda node: node.connection != "up" or not node.unsent)


def _cut_what_came(dialling: asyncio.Task[Line]) -> None:
    """Nobody waits for this one any more."""

    if not dialling.cancelled() and dialling.exception() is None:
        dialling.result().cut()


__all__ = [
    "AWAY", "IN_USE", "Barred", "Driver", "Opened", "PauseOver", "Shelf", "Shut", "Surroundings",
    "Told",
]  # fmt: skip
