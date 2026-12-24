"""The daemon in the thread beside the windows: its beginning, its end, and every letter."""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest

from cortex.apps.desktop_shell.app import engine as module
from cortex.apps.desktop_shell.app.engine import Daemon, Ended, Engine, Slow, Standing
from cortex.apps.desktop_shell.views.now import Trouble
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.libs.utils.daemon_process import PortTaken
from cortex.services.api_gateway.websocket_server import Hear
from cortex.services.runtime_daemon import CortexDaemon
from cortex.tests.support.daemon import played
from cortex.tests.support.desktop import application, passes, until

PRESS, OTHER = MessageType.PAUSE_ACT, MessageType.GOAL_SET


class Played:
    """A daemon that does nothing but what a test wants. Everything in here is its thread's."""

    def __init__(self, stage: Stage) -> None:
        self.stage = stage
        self.begun = asyncio.Event()
        self.over = asyncio.Event()
        self.loop = asyncio.get_running_loop()
        self.hear: Hear | None = None
        self.answered = asyncio.Event()
        stage.made.append(self)

    async def run(self) -> None:
        self.stage.said.append("begins")
        await asyncio.sleep(self.stage.takes)
        if self.stage.fails is not None:
            raise self.stage.fails
        if self.stage.hangs == "beginning":
            await self.over.wait()
            self.stage.said.append("never began")
            return
        self.begun.set()
        await self.over.wait()
        if self.stage.breaks is not None:
            raise self.stage.breaks
        self.stage.said.append("ended")

    async def stop(self) -> None:
        self.stage.said.append("stops")
        await asyncio.sleep(self.stage.takes)
        self.over.set()

    async def join(self, name: str, hear: Hear) -> Any:
        self.stage.names.append(name)
        if self.stage.hangs == "greeting":
            await asyncio.Event().wait()
        self.hear = hear
        for number in range(self.stage.greets):
            hear("GREETING", {"number": number}, None)
        await asyncio.sleep(0)
        return self

    async def say(
        self, about: str, payload: Mapping[str, Any], *, answers: str | None = None
    ) -> None:
        if payload.get("breaks"):
            raise ValueError("nobody can take this")
        if payload.get("waits for the answer"):
            await self.answered.wait()
        if answers is not None:
            self.answered.set()
        await asyncio.sleep(payload.get("takes", 0))
        self.stage.said.append((about, dict(payload), answers))

    def leave(self) -> None: ...

    def tells(self, about: str, payload: dict[str, Any], question: str | None = None) -> None:
        """From the test's thread."""

        assert self.hear is not None
        self.loop.call_soon_threadsafe(self.hear, about, payload, question)


class Stage:
    """An engine with played daemons, and everything that is heard and said."""

    def __init__(self) -> None:
        application()
        self.made: list[Played] = []
        self.names: list[str] = []
        self.said: list[Any] = []
        self.heard: list[tuple[str, Any, str | None]] = []
        self.stood: list[Standing] = []
        self.threads: set[str] = set()
        self.errors: list[tuple[BaseException, bool]] = []
        """Each failure, and whether it had begun by then."""
        self.takes = 0.0
        self.greets = 0
        self.hangs = ""
        self.fails: BaseException | None = None
        self.breaks: BaseException | None = None
        self.engine = self.with_(lambda: Played(self))

    def with_(self, make: Callable[[], Daemon]) -> Engine:
        engine = Engine(make, self._which)
        engine.stands.connect(self._stands)
        engine.heard.connect(self._hears)
        return engine

    def _which(self, error: BaseException, had_begun: bool) -> Trouble:
        self.errors.append((error, had_begun))
        return Trouble("slow" if isinstance(error, Slow) else "stopped" if had_begun else "unknown", "11:31")

    def _stands(self, now: Standing) -> None:
        self.threads.add(threading.current_thread().name)
        self.stood.append(now)

    def _hears(self, *what: Any) -> None:
        self.threads.add(threading.current_thread().name)
        self.heard.append(what)

    def is_(self, running: str) -> None:
        until(lambda: self.engine.standing.running == running)

    @property
    def course(self) -> list[str]:
        return [standing.running for standing in self.stood]


@pytest.fixture
def stage() -> Iterator[Stage]:
    it = Stage()
    yield it
    it.takes = 0
    it.engine.stop()
    assert it.engine.is_gone(10)


# -- beginning and end ------------------------------------------------------


def test_one_life(stage: Stage) -> None:
    assert stage.engine.standing == Standing("starting"), "also before anybody has asked for it"
    stage.engine.start()
    stage.is_("running")
    stage.engine.stop()
    stage.is_("stopped")
    assert stage.course == ["running", "stopping", "stopped"]
    assert stage.engine.standing.trouble is None, "it is what somebody wanted"
    assert stage.said == ["begins", "stops", "ended"]
    assert stage.threads == {"MainThread"}, "no window hears anything from another thread"
    assert stage.engine.is_gone(5)


def test_it_can_begin_again_and_is_the_same_client(stage: Stage) -> None:
    """What was under way for this window waits for just this one."""

    for _ in range(3):
        stage.engine.start()
        stage.is_("running")
        stage.engine.stop()
        stage.is_("stopped")
    assert len(stage.made) == 3
    assert len(set(stage.names)) == 1


def test_who_presses_twice_gets_one(stage: Stage) -> None:
    stage.engine.start()
    stage.engine.start()
    stage.is_("running")
    stage.engine.start()
    stage.engine.stop()
    stage.engine.stop()
    stage.is_("stopped")
    stage.engine.stop()
    passes(0.05)
    assert stage.said == ["begins", "stops", "ended"]


def test_an_end_before_the_beginning(stage: Stage) -> None:
    """It is still loading. Then nothing is begun at all."""

    stage.engine.start()
    stage.engine.stop()
    stage.is_("stopped")
    assert stage.engine.standing.trouble is None
    assert stage.course == ["stopping", "stopped"]
    assert stage.said in ([], ["begins", "stops", "ended"])


@pytest.mark.parametrize("after", [0, 0.02, 0.05, 0.1, 0.15])
def test_an_end_in_the_middle_of_the_beginning(stage: Stage, after: float) -> None:
    """Whatever it is at by then, it is the daemon itself that ends it."""

    stage.takes = 0.1
    stage.engine.start()
    passes(after)
    stage.engine.stop()
    stage.is_("stopped")
    assert stage.said in ([], ["begins", "stops", "ended"])
    assert "running" not in stage.course[-2:]


@pytest.mark.parametrize("where", ["beginning", "greeting"])
def test_who_wants_the_end_does_not_wait_for_what_hangs(stage: Stage, where: str) -> None:
    """A disk that does not answer, or a database that somebody else holds."""

    stage.hangs = where
    stage.engine.start()
    until(lambda: bool(stage.made) and (where == "beginning" or stage.engine.standing.running == "running"))
    passes(0.05)
    before = time.monotonic()
    stage.engine.stop()
    stage.is_("stopped")
    assert time.monotonic() - before < 1
    assert stage.engine.standing.trouble is None
    assert stage.said == ["begins", "stops", "never began" if where == "beginning" else "ended"]


def test_a_beginning_that_takes_long_says_so(stage: Stage, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "SLOW", 0.05)
    stage.hangs = "beginning"
    engine = stage.with_(lambda: Played(stage))
    engine.start()
    until(lambda: engine.standing == Standing("starting", Trouble("slow", "11:31")))
    engine.stop()
    until(lambda: engine.standing == Standing("stopped"))
    stage.hangs = ""
    engine.start()
    until(lambda: engine.standing.running == "running")
    passes(0.1)
    assert engine.standing == Standing("running"), "it is only said about a beginning"
    engine.stop()
    until(lambda: engine.standing.running == "stopped")


def test_begin_again_while_it_ends(stage: Stage) -> None:
    stage.engine.start()
    stage.is_("running")
    stage.takes = 0.1
    stage.engine.stop()
    stage.engine.start()
    assert stage.engine.standing.running == "stopping"
    stage.is_("running")
    assert stage.course == ["running", "stopping", "stopped", "starting", "running"]
    assert stage.said == ["begins", "stops", "ended", "begins"]


def test_somebody_thinks_better_of_it_twice(stage: Stage) -> None:
    stage.engine.start()
    stage.is_("running")
    stage.takes = 0.1
    stage.engine.stop()
    stage.engine.start()
    stage.engine.stop()
    stage.is_("stopped")
    passes(0.1)
    assert len(stage.made) == 1


# -- when something goes wrong ----------------------------------------------


def test_it_does_not_start(stage: Stage) -> None:
    stage.fails = OSError("disk I/O error")
    stage.engine.start()
    stage.is_("stopped")
    assert stage.errors == [(stage.fails, False)]
    assert stage.engine.standing == Standing("stopped", Trouble("unknown", "11:31"))
    stage.fails = None
    stage.engine.start()
    stage.is_("running")


def test_it_cannot_even_be_made(stage: Stage) -> None:
    def broken() -> Daemon:
        raise ImportError("no module named so")

    engine = stage.with_(broken)
    engine.start()
    until(lambda: engine.standing.running == "stopped")
    [(error, had_begun)] = stage.errors
    assert isinstance(error, ImportError) and not had_begun
    assert engine.is_gone(5)


def test_it_ends_by_itself(stage: Stage) -> None:
    """Somebody has pressed Quit in the browser, or stopped it in the terminal."""

    stage.engine.start()
    stage.is_("running")
    daemon = stage.made[0]
    daemon.loop.call_soon_threadsafe(daemon.over.set)
    stage.is_("stopped")
    [(error, had_begun)] = stage.errors
    assert isinstance(error, Ended) and had_begun
    assert stage.engine.standing == Standing("stopped", Trouble("stopped", "11:31"))


def test_it_breaks_in_the_middle(stage: Stage) -> None:
    stage.engine.start()
    stage.is_("running")
    stage.breaks = RuntimeError("a part has failed")
    daemon = stage.made[0]
    daemon.loop.call_soon_threadsafe(daemon.over.set)
    stage.is_("stopped")
    assert stage.errors == [(stage.breaks, True)]


@pytest.mark.parametrize("breaks", [SystemExit(3), KeyboardInterrupt(), MemoryError()])
def test_whatever_ends_its_thread_is_told(stage: Stage, breaks: BaseException) -> None:
    """If nobody were told, the windows would show a Cortex that is not there any more."""

    stage.engine.start()
    stage.is_("running")
    stage.breaks = breaks
    daemon = stage.made[0]
    daemon.loop.call_soon_threadsafe(daemon.over.set)
    stage.is_("stopped")
    assert [had_begun for _, had_begun in stage.errors] == [True]


def test_somebody_finds_out_more_about_it(stage: Stage) -> None:
    stage.fails = PortTaken(9472, 4711)
    stage.engine.start()
    stage.is_("stopped")
    stage.engine.explain(Trouble("no window"))
    assert stage.engine.standing == Standing("stopped", Trouble("no window"))
    stage.fails = None
    stage.engine.start()
    stage.engine.explain(Trouble("no answer"))
    assert stage.engine.standing == Standing("starting"), "by now that is an old story"
    stage.is_("running")


def test_an_end_that_fails_is_an_end_all_the_same(stage: Stage) -> None:
    stage.engine.start()
    stage.is_("running")
    stage.breaks = RuntimeError("something could not be closed")
    stage.engine.stop()
    stage.is_("stopped")
    stage.engine.start()
    stage.breaks = None
    stage.is_("running")


def test_nobody_waits_longer_than_they_said(stage: Stage) -> None:
    stage.engine.start()
    stage.is_("running")
    stage.takes = 0.5
    stage.engine.stop()
    before = time.monotonic()
    assert not stage.engine.is_gone(0.05)
    assert time.monotonic() - before < 0.3
    assert stage.engine.is_gone(10)


# -- the letters ------------------------------------------------------------


def test_letters_come_in_order(stage: Stage) -> None:
    stage.greets = 50
    stage.engine.start()
    stage.is_("running")
    for number in range(500):
        stage.made[0].tells("DAY_VIEW", {"number": number})
    until(lambda: len(stage.heard) == 550)
    assert [said["number"] for about, said, _ in stage.heard if about == "GREETING"] == list(range(50))
    assert [said["number"] for about, said, _ in stage.heard if about == "DAY_VIEW"] == list(range(500))


def test_nothing_is_heard_before_it_runs(stage: Stage) -> None:
    """A window that hears a document knows already that Cortex is there."""

    stage.greets = 3
    order: list[str] = []
    stage.engine.stands.connect(lambda now: order.append(now.running))
    stage.engine.heard.connect(lambda about, *_: order.append(about))
    stage.engine.start()
    until(lambda: len(order) == 4)
    assert order == ["running", "GREETING", "GREETING", "GREETING"]


def test_what_is_said_is_taken_in_order(stage: Stage) -> None:
    stage.engine.start()
    stage.is_("running")
    assert stage.engine.say(PRESS, {"number": 0, "takes": 0.05})
    for number in range(1, 200):
        assert stage.engine.say(OTHER, {"number": number})
    until(lambda: len(stage.said) == 201)
    assert [said[1]["number"] for said in stage.said[1:]] == list(range(200))


def test_what_was_said_last_is_still_heard(stage: Stage) -> None:
    """Somebody changes something and quits. It has to be so tomorrow."""

    stage.engine.start()
    stage.is_("running")
    for number in range(20):
        stage.engine.say(PRESS, {"number": number, "takes": 0.005})
    stage.engine.stop()
    stage.is_("stopped")
    assert [said[1]["number"] for said in stage.said if isinstance(said, tuple)] == list(range(20))
    assert stage.said[-2:] == ["stops", "ended"]


def test_a_letter_that_hangs_does_not_keep_it(stage: Stage, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("cortex.apps.desktop_shell.app.engine._LAST_WORDS", 0.1)
    stage.engine.start()
    stage.is_("running")
    stage.engine.say(PRESS, {"waits for the answer": True})
    stage.engine.stop()
    stage.is_("stopped")
    assert stage.said == ["begins", "stops", "ended"]


def test_an_answer_does_not_stand_behind_who_waits_for_it(stage: Stage) -> None:
    stage.engine.start()
    stage.is_("running")
    stage.engine.say(PRESS, {"waits for the answer": True})
    stage.engine.say(MessageType.BREATHING_SCREEN, {"completed": True}, answers="4711")
    until(lambda: len(stage.said) == 3)
    assert stage.said[1][2] == "4711"


def test_one_that_cannot_be_taken_costs_nobody_else(stage: Stage) -> None:
    stage.engine.start()
    stage.is_("running")
    stage.engine.say(PRESS, {"breaks": True})
    stage.engine.say(PRESS, {"number": 1})
    until(lambda: len(stage.said) == 2)
    assert stage.engine.standing.running == "running"


def test_nothing_is_said_into_the_void(stage: Stage) -> None:
    assert not stage.engine.say(PRESS, {})
    stage.takes = 0.05
    stage.engine.start()
    assert not stage.engine.say(PRESS, {})
    stage.is_("running")
    assert stage.engine.say(PRESS, {})
    until(lambda: len(stage.said) == 2)
    stage.engine.stop()
    assert not stage.engine.say(PRESS, {})
    stage.is_("stopped")
    assert not stage.engine.say(PRESS, {})
    assert len([said for said in stage.said if isinstance(said, tuple)]) == 1


def test_what_the_one_before_still_says_reaches_nobody(stage: Stage) -> None:
    stage.engine.start()
    stage.is_("running")
    first = stage.made[0]
    stage.engine.stop()
    stage.is_("stopped")
    stage.engine.start()
    stage.is_("running")
    stage.heard.clear()
    assert first.hear is not None
    first.hear("DAY_VIEW", {"from": "before"}, None)
    stage.made[1].tells("DAY_VIEW", {"from": "now"})
    until(lambda: bool(stage.heard))
    passes(0.02)
    assert [said["from"] for _, said, _ in stage.heard] == ["now"]


# -- the real one -----------------------------------------------------------


def test_the_real_daemon(stage: Stage, tmp_path: Path) -> None:
    made: list[CortexDaemon] = []

    def make() -> Daemon:
        made.append(played(tmp_path))
        return made[-1]

    engine = stage.with_(make)
    engine.start()
    until(lambda: engine.standing.running == "running", 20)
    until(lambda: any(about == "DAY_VIEW" for about, *_ in stage.heard))
    abouts = [about for about, *_ in stage.heard]
    assert abouts[:2] == ["SETTINGS_SYNC", "DAY_VIEW"], "how it is allowed comes before what is"
    stage.heard.clear()
    assert engine.say(MessageType.GOAL_SET, {"title": "Finish the chapter"})
    until(lambda: any(said.get("title") == "Finish the chapter" for _, said, _ in stage.heard))
    engine.stop()
    until(lambda: engine.standing.running == "stopped", 20)
    assert engine.standing.trouble is None
    assert engine.is_gone(5)
    assert made[0].home.database.closed


def test_the_real_daemon_finds_its_port_taken(stage: Stage, tmp_path: Path) -> None:
    daemon = played(tmp_path)
    with socket.create_server(("127.0.0.1", daemon.config.api.port)):
        engine = stage.with_(lambda: daemon)
        engine.start()
        until(lambda: engine.standing.running == "stopped", 20)
    [(error, had_begun)] = stage.errors
    assert isinstance(error, PortTaken) and not had_begun
    assert not (tmp_path / "cortex.sqlite3").exists()
