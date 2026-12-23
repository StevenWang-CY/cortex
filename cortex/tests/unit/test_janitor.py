"""What may be kept for so long is gone after that, and what belongs to the person stays."""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from pathlib import Path

import pytest

from cortex.application.urgency import aside
from cortex.libs.config.settings import StorageConfig
from cortex.services.janitor import DAY, LOOK, Janitor, how_long, sweep
from cortex.tests.support.played_time import PlayedTime, in_played_time

NOW = 1_900_000_000.0


def old(path: Path, days: float) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("something")
    os.utime(path, (NOW - days * DAY,) * 2)
    return path


def test_a_file_goes_when_its_time_is_over_and_not_before(tmp_path: Path) -> None:
    young, late = old(tmp_path / "sessions/young.json", 179), old(tmp_path / "sessions/late.json", 181)
    log, report = old(tmp_path / "logs/a.log", 91), old(tmp_path / "reports/a.md", 89)
    assert sweep(tmp_path, how_long(StorageConfig()), NOW) == 2
    assert (young.exists(), late.exists(), log.exists(), report.exists()) == (True, False, False, True)


def test_how_long_is_what_somebody_has_set(tmp_path: Path) -> None:
    path = old(tmp_path / "sessions/one.json", 10)
    assert sweep(tmp_path, how_long(StorageConfig(session_retention_days=11)), NOW) == 0
    assert sweep(tmp_path, how_long(StorageConfig(session_retention_days=9)), NOW) == 1
    assert not path.exists()


def test_the_daily_round_touches_neither_a_copy_nor_the_database(tmp_path: Path) -> None:
    copy = old(tmp_path / "exports/cortex-export-1.json", 10_000)
    other = old(tmp_path / "cortex.sqlite3", 10_000)
    sweep(tmp_path, how_long(StorageConfig()), NOW)
    assert copy.exists() and other.exists()


@pytest.mark.parametrize("folder", ["calibration/profiles", "chronotype/daily", "baselines", "cache"])
def test_what_nobody_reads_any_more_goes_with_its_folder(tmp_path: Path, folder: str) -> None:
    old(tmp_path / folder / "one.json", 8)
    sweep(tmp_path, how_long(StorageConfig()), NOW)
    assert list(tmp_path.iterdir()) == []


def test_a_file_that_somebody_has_not_finished_goes_after_a_day(tmp_path: Path) -> None:
    dead, live = old(tmp_path / "sessions/a.json.x.tmp", 1.1), old(tmp_path / "sessions/b.json.y.tmp", 0.5)
    sweep(tmp_path, how_long(StorageConfig()), NOW)
    assert (dead.exists(), live.exists()) == (False, True)


def test_a_link_goes_and_what_it_leads_to_stays(tmp_path: Path) -> None:
    kept = old(tmp_path / "elsewhere/mine.txt", 1_000)
    link = tmp_path / "root/logs/link"
    link.parent.mkdir(parents=True)
    link.symlink_to(kept.parent)
    os.utime(link, (NOW - 1_000 * DAY,) * 2, follow_symlinks=False)
    sweep(tmp_path / "root", how_long(StorageConfig()), NOW)
    assert kept.exists() and not link.is_symlink()


def test_one_file_that_cannot_go_does_not_keep_the_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    for name in "abc":
        old(tmp_path / f"logs/{name}.log", 100)
    unlink = Path.unlink

    def refuse(path: Path, missing_ok: bool = False) -> None:
        if path.name == "b.log":
            raise PermissionError(path)
        unlink(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)
    assert sweep(tmp_path, how_long(StorageConfig()), NOW) == 2
    assert "b.log" not in caplog.text, "the name of a file is nobody's business"
    assert "still there" in caplog.text


class Rows:
    def __init__(self) -> None:
        self.swept = 0

    async def enforce_retention(self) -> None:
        self.swept += 1


class Copies:
    """How long nobody has looked after them, whenever somebody does."""

    def __init__(self) -> None:
        self.asked: list[float] = []

    def tidy(self, now: float) -> None:
        self.asked.append(now)


def test_it_is_done_soon_after_the_start_and_then_once_a_day(tmp_path: Path) -> None:
    async def life(time: PlayedTime) -> None:
        rows = Rows()
        janitor = Janitor(StorageConfig(), tmp_path, rows, Copies(), time.clock)
        running = asyncio.create_task(janitor.run())
        await time.passes(5)
        assert rows.swept == 0, "a start has other things to do"
        await time.passes(30 * 60)
        assert rows.swept == 1
        woke = await time.passes(DAY)
        assert rows.swept == 2
        assert len(woke) <= DAY / LOOK + 2
        running.cancel()

    in_played_time(life)


def test_a_mac_that_slept_through_the_day_does_it_when_it_is_awake_again(tmp_path: Path) -> None:
    async def life(time: PlayedTime) -> None:
        rows = Rows()
        janitor = Janitor(StorageConfig(), tmp_path, rows, Copies(), time.clock)
        running = asyncio.create_task(janitor.run())
        await time.passes(30 * 60)
        time.clock.sleep(20 * 60 * 60 * 1_000)
        await time.passes(5 * 60 * 60)
        assert rows.swept == 2
        running.cancel()

    in_played_time(life)


def test_copies_that_nobody_has_fetched_are_looked_for_every_hour(tmp_path: Path) -> None:
    async def life(time: PlayedTime) -> None:
        copies = Copies()
        janitor = Janitor(StorageConfig(), tmp_path, Rows(), copies, time.clock, now=lambda: 7.0)
        running = asyncio.create_task(janitor.run())
        await time.passes(6 * 60 * 60)
        assert 5 <= len(copies.asked) <= 7 and set(copies.asked) == {7.0}
        running.cancel()

    in_played_time(life)


async def test_nothing_ends_if_it_fails(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    class Broken(Rows):
        async def enforce_retention(self) -> None:
            raise RuntimeError("the disk")

    from cortex.application.clock import FakeClock

    with caplog.at_level(logging.ERROR):
        await Janitor(StorageConfig(), tmp_path, Broken(), Copies(), FakeClock()).sweep()
    assert "could not be erased" in caplog.text


# -- the thread it is done in ----------------------------------------------------


async def test_work_that_is_done_aside_has_a_thread_of_its_own_that_keeps_nothing_alive() -> None:
    thread = await aside(threading.current_thread, "one")
    assert thread is not threading.current_thread()
    assert (thread.name, thread.daemon) == ("one", True)


async def test_what_goes_wrong_there_goes_wrong_here() -> None:
    def fail() -> None:
        raise LookupError("nobody there")

    with pytest.raises(LookupError, match="nobody there"):
        await aside(fail, "two")


async def test_whoever_stops_waiting_is_not_held_up() -> None:
    enough = threading.Event()
    waiting = asyncio.create_task(aside(lambda: enough.wait(5), "three"))
    await asyncio.sleep(0.01)
    waiting.cancel()
    before = asyncio.get_running_loop().time()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    assert asyncio.get_running_loop().time() - before < 0.5
    enough.set()
    await asyncio.sleep(0.05)
