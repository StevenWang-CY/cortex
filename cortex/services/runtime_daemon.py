"""The daemon: builds everything, begins it in order and ends it in order.

What it remembers, offers and answers has owners of its own, joined together in
:mod:`cortex.services.parts`. Here they get what they stand on, the disk, the network and this
Mac, and here are the two ways through all of it: the beginning and the end.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import socket
import threading
from collections.abc import Awaitable, Callable, Coroutine, Iterator
from pathlib import Path
from typing import Any

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.application.task_supervisor import TaskGroupName, TaskSupervisor
from cortex.application.threads import OwnThreads
from cortex.application.urgency import unhurried
from cortex.libs.auth import load_or_create_token
from cortex.libs.config.ports import HERE
from cortex.libs.config.settings import CortexConfig, get_config
from cortex.libs.logging import configure_logging
from cortex.libs.ports.mac import Mac
from cortex.libs.utils.daemon_process import DaemonProcess, PortTaken
from cortex.libs.utils.platform import get_config_dir
from cortex.libs.utils.this_mac import ThisMac
from cortex.link.vault import Secrets
from cortex.services.api_gateway.app import create_app
from cortex.services.api_gateway.http_server import HttpServer
from cortex.services.api_gateway.reach import Reach
from cortex.services.api_gateway.websocket_server import Hear, Joined, WebSocketServer
from cortex.services.claude import Planner
from cortex.services.consent.ladder import ConsentLadder
from cortex.services.consent.policy import ConsentPolicy
from cortex.services.eval.helpfulness import Helpfulness
from cortex.services.eval.policy_repository import PolicyRepository
from cortex.services.eval.study import build_study
from cortex.services.following import Names
from cortex.services.intervention_engine.transaction import InterventionTransactionCoordinator
from cortex.services.intervention_engine.transaction_store import (
    SQLiteInterventionTransactionStore,
)
from cortex.services.janitor import Janitor
from cortex.services.keeping.local_time import this_mac
from cortex.services.keeping.right_time import RightTime
from cortex.services.llm_engine.anthropic_planner import AnthropicPlanner
from cortex.services.looking import MakeEyes
from cortex.services.parts import Agreements, Home, Parts, Senses
from cortex.services.presentation.words import Calendar
from cortex.services.this_camera import ThisCamera
from cortex.storage import SQLiteDatabase
from cortex.storage.key_value_store import LASTING, Firmly, SQLiteKeyValueStore
from cortex.storage.legacy_migrator import LegacyDataMigrator
from cortex.storage.maintenance import StorageMaintenance
from cortex.storage.whole_copy import WholeCopy

logger = logging.getLogger(__name__)

ENDS_WITHIN = 15.0
"""Seconds for the whole end, whatever happens in it. Whoever has asked for it, a browser or
the app, waits for twenty before it does anything else."""
FOR_THE_DATABASE = 3.0
"""Seconds of these that nobody else can use up."""
_UNDONE_WITHIN = 3.0
"""Seconds that the programs have to take back what nobody would see through any more."""

Step = tuple[str, Callable[[], Awaitable[object]], float]
"""What ends, how, and in how many seconds at most."""


class CortexDaemon:
    """Everything that runs, as one thing that can be started and stopped.

    ``mac`` is asked for what macOS knows of the moment, ``calendar`` how it writes hours and
    where it is, ``camera`` makes the camera, once, ``planner`` whoever asks Claude, and in
    ``secrets`` are the keys of a linked Mac, which is the Keychain. A test brings its own of
    each, and of the clock. A desktop app that runs in this process needs :meth:`run`,
    :meth:`stop`, :attr:`begun` and :meth:`join`, and nothing else.
    """

    def __init__(
        self,
        config: CortexConfig | None = None,
        *,
        clock: Clock = SYSTEM_CLOCK,
        mac: Mac | None = None,
        camera: MakeEyes = ThisCamera,
        planner: Callable[..., Planner] = AnthropicPlanner,
        secrets: Secrets | None = None,
        calendar: Callable[[], Calendar] = this_mac,
    ) -> None:
        self.config = config = config or get_config()
        self._clock = clock
        self._tasks = TaskSupervisor(self._has_failed)
        self.begun = asyncio.Event()
        """Set once clients can connect."""
        self._over = asyncio.Event()
        """Somebody wants the end, or there has to be one. From then on nothing begins any more."""
        self._ending: asyncio.Task[object] | None = None
        self._is_the_daemon = False
        self._doors: list[socket.socket] = []
        self.http: HttpServer | None = None

        # -- the disk
        folder, settings = Path(config.storage.path).expanduser().resolve(), get_config_dir()
        database = SQLiteDatabase(
            folder / config.storage.sqlite_filename,
            clock=clock,
            busy_timeout_ms=config.storage.sqlite_busy_timeout_ms,
            backup_retention_count=config.storage.backup_retention_count,
        )
        maintenance = StorageMaintenance(
            database,
            storage_root=folder,
            settings_root=settings,
            clock=clock,
            retention_days={
                "sessions": config.storage.session_retention_days,
                "policy": config.storage.error_retention_days,
                "interventions": config.storage.error_retention_days,
            },
        )
        copy = WholeCopy(database, storage_root=folder, settings_root=settings, clock=clock)
        self._older = LegacyDataMigrator(
            database, storage_root=folder, settings_root=settings, clock=clock
        )
        self.home = Home(database, maintenance, copy, folder, settings)
        right_time = RightTime(SQLiteKeyValueStore(database, key_prefix=LASTING, clock=clock), clock)
        self._janitor = Janitor(
            config.storage, folder, maintenance, copy, clock, right_time.is_believed
        )

        # -- the network, which here is this Mac alone
        self.server = WebSocketServer(clock)

        # -- who writes down what was offered and agreed to
        store = SQLiteKeyValueStore(database, clock=clock)
        policy = ConsentPolicy()
        consent = ConsentLadder(policy, Firmly(store), clock)
        coordinator = InterventionTransactionCoordinator(
            consent,
            store=SQLiteInterventionTransactionStore(database),
            clock=clock,
            execution_mode=config.intervention.execution_mode,
            undo_minutes=config.intervention.undo_minutes,
        )
        names = Names(store)
        spoken = Helpfulness(store, clock, names.digest)
        self.desk = Agreements(coordinator, consent, policy, spoken)
        self._decisions = PolicyRepository(database, clock=clock)

        self.parts = Parts(
            config, clock,
            home=self.home, names=names, desk=self.desk, server=self.server,
            senses=Senses(mac or ThisMac(), camera), planner=planner, calendar=calendar,
            quit=self._quit_soon, spawn=self._spawn, secrets=secrets,
            study=lambda context, session: build_study(
                config.eval, self._decisions, clock=clock, journal=coordinator.get_transaction,
                context=context, session=session,
            ),
        )  # fmt: skip

    # -- what can be asked from outside --------------------------------------

    @property
    def is_ready(self) -> bool:
        """Clients can connect, and nobody has asked for the end."""

        return self.begun.is_set() and not self._over.is_set()

    async def join(self, name: str, hear: Hear) -> Joined:
        """For a desktop in this process. It is a client like any other, without a socket."""

        return await self.server.join(name, hear)

    # -- the beginning -------------------------------------------------------

    async def run(self) -> None:
        """From the beginning to the end, whoever wants that. Raises what has kept it from
        beginning."""

        try:
            await self._start()
            await self._over.wait()
        finally:
            await self.stop()

    async def _start(self) -> None:
        """Begin, unless somebody wants the end meanwhile.

        The ports come first. If somebody else has them, Cortex runs already, and this one must
        not touch what belongs to that one. Then comes what was written down. A database that
        cannot be read ends the start: without it nobody could say whether something still has
        to be taken back. Nothing here waits for the network, the keychain or the camera.
        """

        if self._over.is_set():
            return
        asyncio.get_running_loop().set_default_executor(OwnThreads())
        config = self.config
        configure_logging(config.logging.level, config.logging.format == "json")
        if threading.current_thread() is not threading.main_thread():
            unhurried()
        for port in (config.api.port, config.api.ws_port):
            self._doors.append(_open(port))
        since = SYSTEM_CLOCK.monotonic_ns()
        # A server closes its door when it ends. With a second hand on it the port stays taken until
        # all of Cortex has ended: whoever is still connected to the one takes whoever answers at
        # the other for Cortex too.
        self._doors += [door.dup() for door in self._doors]
        self._is_the_daemon = True
        try:
            DaemonProcess.write()
        except OSError as error:
            logger.warning("Nobody will find this process by its number: %s", error)
        try:
            load_or_create_token()
        except (OSError, RuntimeError) as error:
            logger.warning("Nobody will be able to connect, because there is no key: %s", error)
        self._hear_signals()
        # It ends together with the parts, wherever it is by then. What it writes it writes in
        # whole pieces, so the next start goes on from there as after a power cut.
        taking_up = self._begin("taking-up", self.take_up(), TaskGroupName.PARTS)
        over = asyncio.create_task(self._over.wait())
        await asyncio.wait({taking_up, over}, return_when=asyncio.FIRST_COMPLETED)
        over.cancel()
        if self._over.is_set():
            return
        taking_up.result()
        http, programs, *_ = self._doors
        await self.server.start(programs, since)
        if self._over.is_set():
            return
        self.http = HttpServer(create_app(self.reach()))
        # Without it nobody could end this process in order, so it ends if that fails.
        self._begin("http", self.http.answer(http), TaskGroupName.TRANSPORT, critical=True)
        for name, loop in {**self.parts.loops(), "janitor": self._janitor.run}.items():
            self._begin(name, loop(), TaskGroupName.PARTS)
        self._begin("link", self.parts.link.run(), TaskGroupName.LINK)
        self.begun.set()
        logger.info("Cortex daemon started")

    async def take_up(self) -> None:
        """Go on with what was written down, by this version or an earlier one."""

        await self.home.database.start()
        await self.home.maintenance.finish_erasing()
        await self._older.migrate_all()
        await self.parts.load()

    def reach(self) -> Reach:
        """Whom somebody can ask over HTTP."""

        return Reach(
            config=self.config, clock=self._clock, is_ready=lambda: self.is_ready,
            quit=self._quit_soon, server=self.server, database=self.home.database,
            maintenance=self.home.maintenance, copy=self.home.copy,
            macs=self.parts.macs, erase_everything=self.parts.erasing.everything,
            erase_a_day=self.parts.erasing.day, decisions=self._decisions,
        )  # fmt: skip

    def _begin(
        self, name: str, work: Coroutine[Any, Any, object], group: TaskGroupName,
        *, critical: bool = False,
    ) -> asyncio.Task[object]:
        return self._tasks.spawn(work, name=f"cortex-{name}", group=group, critical=critical)

    def _spawn(self, work: Coroutine[Any, Any, object], name: str) -> asyncio.Task[object]:
        """Do it beside everything else. It ends with the daemon at the latest."""

        return self._tasks.spawn(work, name=name, group=TaskGroupName.BACKGROUND)

    # -- the end -------------------------------------------------------------

    def _has_failed(self, name: str) -> None:
        """Nothing runs on without a part that everything else needs."""

        logger.error("Cortex ends, because it cannot do without %s", name)
        self._over.set()

    def _hear_signals(self) -> None:
        """End in order when the system asks for it, or somebody presses Ctrl+C.

        The loop calls the handler between two of its steps. A handler of Python's own could run
        in the middle of native code, and nobody can say what that leaves.
        """

        loop = asyncio.get_running_loop()
        for number in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(number, self._over.set)
            except (RuntimeError, ValueError):
                # Only the main thread hears signals. In the desktop app that is the app.
                return

    def _quit_soon(self) -> None:
        """Have this process end like that, a moment later: whoever has asked gets an answer.
        If it is the desktop app, the app hears it and ends too."""

        asyncio.get_running_loop().call_later(0.3, os.kill, os.getpid(), signal.SIGTERM)

    async def stop(self) -> None:
        """End everything, also a start that still goes on. Whoever calls it while it is being
        done waits for the same."""

        self._over.set()
        if self._ending is None:
            self._ending = self._begin("end", self._end(), TaskGroupName.LIFECYCLE)
        await asyncio.shield(self._ending)

    async def _end(self) -> None:
        """One step after the other, and the next one also if this one fails or takes too long.

        First nothing new can begin, and the light of the camera goes out. Then what was agreed
        to is taken back, while the programs that have to do it are still connected. The
        database is last, and is closed in any case. Whoever has never had the ports has opened
        nothing: the database, and what is open in it, belong to the Cortex that has them. The
        number of this process goes when nothing here works any more.
        """

        if not self._is_the_daemon:
            for door in self._doors:
                door.close()
            return
        self.parts.wind_down()
        clock = asyncio.get_running_loop().time
        until = clock() + ENDS_WITHIN - FOR_THE_DATABASE
        ended = [
            await _within(what, end, min(most, max(0.0, until - clock())))
            for what, end, most in self._steps()
        ]
        left = until + FOR_THE_DATABASE - clock()
        ended.append(await _within("the database", self.home.database.close, left))
        for door in self._doors:
            door.close()
        if all(ended):
            DaemonProcess.remove()
        logger.info("Cortex daemon stopped")

    def _steps(self) -> Iterator[Step]:
        """What was not taken up as a whole is neither taken back nor written down, for only a
        part of it is known here."""

        begun = self.begun.is_set()
        yield "the camera", self.parts.looking.close, 1.0
        yield "the loops", lambda: self._tasks.cancel(TaskGroupName.PARTS, timeout=2.0), 2.5
        if begun:
            yield "what was agreed to", lambda: self.parts.undo_what_is_open(_UNDONE_WITHIN), 5.0
        yield "what was begun", lambda: self._tasks.cancel(TaskGroupName.BACKGROUND, timeout=1.0), 1.5
        if begun:
            yield "what is not on the disk yet", self.parts.write_down, 3.0
            yield "what the other Macs are to know", self.parts.say_goodbye, 1.5
            yield "the link", lambda: self._tasks.cancel(TaskGroupName.LINK, timeout=2.5), 3.0
        yield "the HTTP server", self._end_http, 3.0
        yield "the connections", self.server.stop, 3.0

    async def _end_http(self) -> None:
        if self.http is None:
            return
        serving = self._tasks.let_end(TaskGroupName.TRANSPORT)
        self.http.enough()
        await asyncio.gather(*serving, return_exceptions=True)


def _open(port: int) -> socket.socket:
    """Take this port, for this Mac alone. Whoever comes before everything has begun waits in front of
    it."""

    try:
        door = socket.create_server((HERE, port), backlog=100)
    except OSError as error:
        raise PortTaken(port, DaemonProcess().at(port)) from error
    door.setblocking(False)
    return door


async def _within(what: str, end: Callable[[], Awaitable[object]], seconds: float) -> bool:
    """Wait for it, but not for longer. What does not end then is left to itself. Says whether it
    has ended."""

    async def ended() -> None:
        await end()

    ending = asyncio.create_task(ended())
    done, _ = await asyncio.wait({ending}, timeout=seconds)
    if not done:
        logger.error("Nobody waits any longer for %s to end", what)
        ending.cancel()
        ending.add_done_callback(lambda task: task.cancelled() or task.exception())
    elif ending.cancelled():
        logger.error("Could not end %s: something in it was broken off", what)
    elif (error := ending.exception()) is not None:
        logger.error("Could not end %s", what, exc_info=error)
    return bool(done)


__all__ = ["ENDS_WITHIN", "CortexDaemon"]
