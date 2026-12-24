"""Everything ends once, in order and in time, and whatever fails keeps nothing else from it."""

from __future__ import annotations

import asyncio
import os
import signal
import socket
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import NoReturn

import pytest

from cortex.libs.utils.daemon_process import DaemonProcess
from cortex.services.runtime_daemon import ENDS_WITHIN, CortexDaemon
from cortex.services.suggesting.suggestions import REST
from cortex.tests.support.daemon import Wire, played, running
from cortex.tests.support.eyes import PlayedEyes
from cortex.tests.support.played_time import PlayedTime, in_played_time
from cortex.tests.support.programs import Window, until

Step = Callable[..., Awaitable[object]]


def _steps(daemon: CortexDaemon) -> tuple[tuple[object, str], ...]:
    """Everything that has to end, except the database."""

    parts = daemon.parts
    return (
        (parts.looking, "close"), (parts, "undo_what_is_open"), (parts, "write_down"),
        (daemon.http, "enough"), (daemon.server, "stop"),
    )  # fmt: skip


async def test_whoever_asks_for_the_end_while_it_comes_waits_for_the_same_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with running(tmp_path) as daemon:
        entered, release, calls = asyncio.Event(), asyncio.Event(), []
        write_down = daemon.parts.write_down

        async def once() -> None:
            calls.append(1)
            entered.set()
            await release.wait()
            await write_down()

        monkeypatch.setattr(daemon.parts, "write_down", once)
        first = asyncio.create_task(daemon.stop())
        await entered.wait()
        second = asyncio.create_task(daemon.stop())
        await asyncio.sleep(0.02)
        assert not first.done() and not second.done()
        release.set()
        await asyncio.gather(first, second)
        await daemon.stop()
        assert calls == [1]


@pytest.mark.parametrize("trouble", [RuntimeError, asyncio.CancelledError])
async def test_the_database_is_closed_also_if_nothing_else_can_be_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
    trouble: type[BaseException],
) -> None:  # fmt: skip
    """Whoever waits for something that was broken off is broken off as well."""

    called: list[str] = []

    def stuck(name: str) -> Step:
        def fail(*_: object) -> NoReturn:
            called.append(name)
            raise trouble(f"{name} is stuck")

        return fail

    async with running(tmp_path) as daemon:
        for owner, name in _steps(daemon):
            monkeypatch.setattr(owner, name, stuck(name))
        await daemon.stop()
    assert called == [name for _, name in _steps(daemon)]
    assert daemon.home.database.closed
    assert caplog.text.count("Could not end") == len(called)
    if trouble is RuntimeError:
        for name in called:
            assert f"{name} is stuck" in caplog.text


def test_whatever_hangs_the_whole_end_stays_within_its_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The app waits for so long, and then ends the process without asking."""

    async def story(time: PlayedTime) -> None:
        daemon = played(tmp_path, clock=time.clock)
        life = asyncio.create_task(daemon.run())
        await until(lambda: daemon.is_ready)
        begun: list[str] = []

        def hangs(name: str) -> Step:
            def wait(*_: object) -> Awaitable[object]:
                begun.append(name)
                return asyncio.get_running_loop().create_future()

            return wait

        for owner, name in _steps(daemon):
            monkeypatch.setattr(owner, name, hangs(name))
        before = time()
        await daemon.stop()
        assert time() - before <= ENDS_WITHIN
        assert begun == [name for _, name in _steps(daemon)], "each had its chance"
        assert daemon.home.database.closed
        for port in (daemon.config.api.port, daemon.config.api.ws_port):
            socket.create_server(("127.0.0.1", port)).close()
        await life

    in_played_time(story)


async def test_what_does_not_listen_to_reason_holds_up_nobody(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It says that it cannot be ended now. The end goes on without it."""

    release = asyncio.Event()

    async def stubborn(*_: object) -> None:
        while not release.is_set():
            try:
                await release.wait()
            except asyncio.CancelledError:
                continue

    monkeypatch.setattr("cortex.services.runtime_daemon.ENDS_WITHIN", 3.2)
    async with running(tmp_path) as daemon:
        monkeypatch.setattr(daemon.parts, "write_down", stubborn)
        async with asyncio.timeout(3):
            await daemon.stop()
        assert daemon.home.database.closed
        release.set()


async def test_from_the_first_moment_of_the_end_nothing_new_begins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The end takes a while, and the windows are still heard meanwhile."""

    eyes, seen = PlayedEyes(), []
    async with running(tmp_path, eyes=eyes) as daemon:
        window = await Window().comes(Wire(daemon))
        write_down = daemon.parts.write_down

        async def late() -> None:
            window.say("CAMERA_ACT", what="look", on=True)
            seen.append((await window.hears("LOOK_VIEW"))["refused"])
            seen.append(await daemon.parts.suggestions.look())
            await write_down()

        monkeypatch.setattr(daemon.parts, "write_down", late)
        await daemon.stop()
    assert seen == ["Cortex has stopped", REST]
    assert eyes.uses == []


async def test_an_open_camera_is_closed_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eyes, open_later = PlayedEyes(), []
    async with running(tmp_path, eyes=eyes) as daemon:
        window = await Window().comes(Wire(daemon))
        window.say("CAMERA_ACT", what="breath", on=True)
        await until(lambda: eyes.is_open)
        undo = daemon.parts.undo_what_is_open

        async def after_that(within: float) -> None:
            open_later.append(eyes.is_open)
            await undo(within)

        monkeypatch.setattr(daemon.parts, "undo_what_is_open", after_that)
    assert open_later == [False]


async def test_without_its_http_server_the_daemon_ends_by_itself(tmp_path: Path) -> None:
    """Nobody could ask it to end any more."""

    daemon = played(tmp_path)
    life = asyncio.create_task(daemon.run())
    await until(lambda: daemon.is_ready)
    assert daemon.http is not None
    daemon.http.enough()
    async with asyncio.timeout(10):
        await life
    assert daemon.home.database.closed


# -- the ports, and the number of the process --------------------------------


async def test_whoever_finds_another_cortex_leaves_everything_as_it_is(tmp_path: Path) -> None:
    """Both would write into the same database, and the second would take back what is open."""

    async with running(tmp_path / "one") as first:
        second = played(tmp_path / "two")
        second.config.api.ws_port = first.config.api.ws_port
        with pytest.raises(RuntimeError, match="another program has it"):
            await second.run()
        assert not (tmp_path / "two").exists(), "nothing was opened, and nothing written"
        assert DaemonProcess.written() == os.getpid(), "that is the first one's"
        assert first.is_ready
        socket.create_server(("127.0.0.1", second.config.api.port)).close()
    assert DaemonProcess.written() is None


async def test_nobody_else_gets_a_port_while_a_program_is_still_connected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """HTTP ends first. A browser that has just asked Cortex to quit over its line does so there as
    well, and shows the key."""

    taken: list[bool] = []
    async with running(tmp_path) as daemon:
        ports, stop = (daemon.config.api.port, daemon.config.api.ws_port), daemon.server.stop

        async def last() -> None:
            for port in ports:
                with pytest.raises(OSError):
                    socket.create_server(("127.0.0.1", port))
                taken.append(True)
            await stop()

        monkeypatch.setattr(daemon.server, "stop", last)
        await daemon.stop()
    assert taken == [True, True]
    for port in ports:
        socket.create_server(("127.0.0.1", port)).close()


async def test_a_database_that_cannot_be_read_ends_the_start(tmp_path: Path) -> None:
    """Nobody could say whether something still has to be taken back."""

    (tmp_path / "cortex.sqlite3").write_bytes(b"this is no database" * 500)
    daemon = played(tmp_path)
    with pytest.raises(Exception, match="(?i)database|corrupt|integrity"):
        await daemon.run()
    assert not daemon.is_ready
    assert DaemonProcess.written() is None
    for port in (daemon.config.api.port, daemon.config.api.ws_port):
        socket.create_server(("127.0.0.1", port)).close()


async def test_the_system_can_ask_for_the_end(tmp_path: Path) -> None:
    missed: list[int] = []
    before = signal.signal(signal.SIGTERM, lambda number, _: missed.append(number))
    try:
        async with running(tmp_path) as daemon:
            os.kill(os.getpid(), signal.SIGTERM)
            await until(lambda: daemon.home.database.closed)
    finally:
        signal.signal(signal.SIGTERM, before)
    assert missed == []
