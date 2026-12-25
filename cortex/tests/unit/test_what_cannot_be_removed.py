"""Somebody has everything erased, and something of it cannot be removed.

A file is locked in Finder, or the power goes in the middle of it. What is erased stays erased all
the same: nothing of it comes back, and what is still there goes at the next opportunity.
"""

from __future__ import annotations

import json
import os
import stat
import sys
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any, NoReturn

import pytest

from cortex.libs.utils.platform import get_config_dir
from cortex.tests.support.http import asking
from cortex.tests.support.mac import Mac
from cortex.tests.support.programs import Editor

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="only macOS locks a file like this")

MINUTE = 60.0
EVERYTHING = {"scopes": ["all"], "confirmation": "DELETE CORTEX DATA"}


class Locks:
    """Locks files as Finder does, and opens them again after the test."""

    def __init__(self) -> None:
        self._locked: list[Path] = []

    def lock(self, file: Path) -> None:
        os.chflags(file, stat.UF_IMMUTABLE)
        self._locked.append(file)

    def open(self) -> None:
        for file in self._locked:
            if file.exists():
                os.chflags(file, 0)
        self._locked.clear()


@pytest.fixture
def locks() -> Iterator[Locks]:
    locks = Locks()
    yield locks
    locks.open()


async def _everything_is_erased(mac: Mac) -> list[str]:
    """Returns what the person is told may stay."""

    async with asking(mac.daemon) as http:
        answer = await http.post("/storage/delete", json=EVERYTHING)
    assert answer.status_code == 200, answer.text
    return list(answer.json()["may_stay"])


async def _whole_copy(mac: Mac) -> str:
    return (await mac.daemon.home.copy.make()).read_text(encoding="utf-8")


async def _hour_of_work(mac: Mac, goal: str) -> None:
    mac.window.say("GOAL_SET", title=goal)
    await mac.passes(60 * MINUTE)
    await _is_written_down(mac)


async def _is_written_down(mac: Mac) -> None:
    mac.parts.sessions.look()
    await mac.parts.sessions.keep()
    await mac.parts.day.keep(now=True)


async def test_one_that_cannot_forget_keeps_nobody_else_from_it(tmp_path: Path) -> None:
    @asynccontextmanager
    async def stumbles() -> AsyncIterator[None]:
        yield
        raise PermissionError("it is locked")

    mac = Mac(tmp_path)
    editor = Editor(mac.clock, "/a.py")
    await mac.begins(editor)
    for scope in ("sessions", "derived", "consent", "interventions"):
        mac.daemon.home.maintenance.when_erased(scope, stumbles)
    await _hour_of_work(mac, "finish the parser")
    await _everything_is_erased(mac)
    assert editor.told("FORGET_EVERYTHING"), "the programs are asked as well"
    assert mac.window.day.title != "finish the parser"
    await mac.passes(10 * MINUTE)
    await _is_written_down(mac)
    [page] = (await mac.parts.day.all()).values()
    assert sum(end - start for start, end in page.stays) <= 11 * MINUTE * 1000
    [day] = await mac.parts.day.all()
    [session] = (await mac.parts.sessions.of(day)).reports
    assert (session.goal_title, session.duration_seconds <= 11 * MINUTE) == (None, True)
    await mac.ends()


async def test_a_locked_file_brings_nothing_back_and_goes_once_it_can(
    tmp_path: Path, locks: Locks
) -> None:
    mac = Mac(tmp_path)
    (get_config_dir()).mkdir(parents=True, exist_ok=True)
    old = get_config_dir() / "goals.json"
    old.write_text('{"goals": [{"title": "an old goal", "last_used_at": "2026-01-01T10:00:00+00:00"}]}')
    locks.lock(old)
    await mac.begins()
    await _hour_of_work(mac, "finish the parser")
    [session] = (tmp_path / "sessions").glob("session_*.json")
    [day] = await mac.parts.day.all()
    locks.lock(session)
    assert await _everything_is_erased(mac) == [
        "Two files could not be removed.", "Cortex tries again at its next start.",
    ]  # fmt: skip
    copy = await _whole_copy(mac)
    assert "parser" not in copy and "old goal" not in copy
    await mac.ends()

    for left in (True, True, False):
        if not left:
            locks.open()
        mac = Mac(tmp_path, clock=mac.clock)
        await mac.begins()
        assert (session.exists(), old.exists()) == (left, left)
        assert not mac.window.day.recent_goals
        assert (await mac.parts.sessions.of(day)).reports == ()
        assert await mac.parts.day.all() == {}
        copy = await _whole_copy(mac)
        assert "parser" not in copy and "old goal" not in copy
        await mac.ends()


async def test_what_is_written_after_it_is_nobodys_leftover(tmp_path: Path, locks: Locks) -> None:
    mac = Mac(tmp_path)
    await mac.begins()
    await _hour_of_work(mac, "finish the parser")
    [session] = (tmp_path / "sessions").glob("session_*.json")
    locks.lock(session)
    await _everything_is_erased(mac)
    await _hour_of_work(mac, "something else")
    await mac.ends()
    locks.open()
    mac = Mac(tmp_path, clock=mac.clock)
    await mac.begins()
    [day] = await mac.parts.day.all()
    [kept] = (await mac.parts.sessions.of(day)).reports
    assert kept.goal_title == "something else"
    assert mac.window.day.title == "something else"
    await mac.ends()


async def test_the_power_goes_between_the_rows_and_the_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def the_power_goes(*_: Any, **__: Any) -> NoReturn:
        raise SystemExit("the power is gone")

    mac = Mac(tmp_path)
    await mac.begins()
    await _hour_of_work(mac, "finish the parser")
    maintenance = mac.daemon.home.maintenance
    with monkeypatch.context() as patch, pytest.raises(SystemExit):
        patch.setattr(Path, "unlink", the_power_goes)
        await maintenance.erase({"all"})
    await mac.ends()
    assert list((tmp_path / "sessions").glob("session_*.json")), "they were not reached any more"
    mac = Mac(tmp_path, clock=mac.clock)
    await mac.begins()
    assert list((tmp_path / "sessions").glob("session_*.json")) == []
    assert await mac.parts.day.all() == {}
    await mac.ends()


async def test_a_locked_file_of_an_older_version_keeps_nobody_from_starting(
    tmp_path: Path, locks: Locks
) -> None:
    """What stands in it is taken over all the same, and once."""

    settings = get_config_dir()
    settings.mkdir(parents=True, exist_ok=True)
    pause, costs = settings / "quiet_mode_history.json", settings / "cost_ledger.json"
    pause.write_text('{"quiet_mode_indefinite": true}')
    mac = Mac(tmp_path)
    today = date.fromtimestamp(mac.clock.unix_ms() / 1000).isoformat()
    costs.write_text(json.dumps({"days": {today: {"total_usd": 0.25}}}))
    for file in (pause, costs):
        locks.lock(file)
    await mac.begins()
    assert mac.window.day.quieted is not None
    assert mac.parts.spending.spent().micros == 250_000
    await mac.pauses("resume")
    await mac.ends()
    mac = Mac(tmp_path, clock=mac.clock)
    await mac.begins()
    assert mac.window.day.quieted is None
    assert mac.parts.spending.spent().micros == 250_000
    await mac.ends()
