"""Somebody wants the end while Cortex still begins, at whichever moment that is."""

from __future__ import annotations

import asyncio
import socket
from collections.abc import Awaitable, Callable
from itertools import count
from pathlib import Path
from typing import Any

import pytest

from cortex.libs.utils.daemon_process import DaemonProcess
from cortex.services.runtime_daemon import CortexDaemon
from cortex.tests.support.daemon import played, running
from cortex.tests.support.mac import Mac
from cortex.tests.support.played import PlayedMac
from cortex.tests.support.programs import until

MINUTE = 60.0

Act = Callable[..., Awaitable[Any]]


class Early:
    """Asks for the end of a daemon just before one of the steps of its beginning."""

    def __init__(self, daemon: CortexDaemon, step: int) -> None:
        self._daemon = daemon
        self._left = step
        self._asked: asyncio.Task[None] | None = None
        database = daemon.home.database
        for owner, name in (
            (database, "start"), (database, "read"), (database, "transaction"),
            (daemon.server, "start"),
        ):  # fmt: skip
            setattr(owner, name, self._watched(getattr(owner, name)))

    def _watched(self, act: Act) -> Act:
        async def acts(*what: Any, **how: Any) -> Any:
            self._left -= 1
            if self._left < 0 and self._asked is None:
                self._asked = asyncio.create_task(self._daemon.stop())
            return await act(*what, **how)

        return acts

    async def asked(self) -> asyncio.Task[None] | None:
        """The end that was asked for, or ``None`` if everything has begun before that step."""

        await until(lambda: self._asked is not None or self._daemon.is_ready)
        return self._asked


async def _is_over(daemon: CortexDaemon, life: asyncio.Task[None]) -> None:
    """It ends without an error, is never ready again, and leaves nothing behind."""

    async with asyncio.timeout(10):
        while not life.done():
            assert not daemon.is_ready
            await asyncio.sleep(0)
        await daemon.stop()
    await life
    assert not daemon.is_ready
    here = asyncio.current_task()
    assert [task.get_name() for task in asyncio.all_tasks() if task is not here] == []
    assert daemon.home.database.closed
    assert DaemonProcess.written() is None
    for port in (daemon.config.api.port, daemon.config.api.ws_port):
        socket.create_server(("127.0.0.1", port)).close()


@pytest.mark.to_the_moment
async def test_the_end_comes_at_whichever_step_it_is_wanted(tmp_path: Path) -> None:
    """And nothing is lost by it, or there twice."""

    before = Mac(tmp_path)
    await before.begins()
    before.window.say("GOAL_SET", title="finish the parser")
    await before.passes(15 * MINUTE)
    before.parts.sessions.look()
    await before.parts.sessions.keep()
    await before.parts.day.keep(now=True)
    await before.ends()

    before.clock.restart()
    at_it = PlayedMac(before.clock)
    for step in count():
        daemon = played(tmp_path, clock=before.clock, mac=at_it)
        early = Early(daemon, step)
        life = asyncio.create_task(daemon.run())
        if (end := await early.asked()) is None:
            break
        await end
        await _is_over(daemon, life)
    assert step > 20, "there are many"
    [page] = daemon.parts.day.pages().values()
    assert len(page.stays) == 1
    [day] = daemon.parts.day.pages()
    [session] = (await daemon.parts.sessions.of(day)).reports
    assert (session.goal_title, round(session.duration_seconds / MINUTE)) == ("finish the parser", 15)
    await daemon.stop()
    await _is_over(daemon, life)


async def test_whoever_wants_the_end_first_sees_no_beginning(tmp_path: Path) -> None:
    daemon = played(tmp_path / "never")
    await daemon.stop()
    await daemon.run()
    assert not daemon.is_ready
    assert not (tmp_path / "never").exists()


async def test_a_beginning_that_hangs_holds_up_no_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The disk does not answer."""

    monkeypatch.setattr("cortex.services.runtime_daemon.ENDS_WITHIN", 0.6)
    monkeypatch.setattr("cortex.services.runtime_daemon.FOR_THE_DATABASE", 0.2)
    daemon, answers = played(tmp_path), asyncio.Event()

    async def hangs() -> None:
        while not answers.is_set():
            try:
                await answers.wait()
            except asyncio.CancelledError:
                continue

    monkeypatch.setattr(daemon.home.database, "start", hangs)
    life = asyncio.create_task(daemon.run())
    await asyncio.sleep(0.05)
    async with asyncio.timeout(3):
        await daemon.stop()
        await life
    assert not daemon.is_ready
    answers.set()


async def test_without_a_key_nobody_connects_and_cortex_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def there_is_no_room() -> str:
        raise OSError("no space left on the disk")

    monkeypatch.setattr("cortex.services.runtime_daemon.load_or_create_token", there_is_no_room)
    async with running(tmp_path) as daemon:
        assert daemon.is_ready
    assert "no space left on the disk" in caplog.text
