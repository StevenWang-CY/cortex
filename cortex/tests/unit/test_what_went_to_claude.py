"""What went to Claude stands here for a week, whatever happens meanwhile, and goes when it is to."""

from __future__ import annotations

import json
import signal
import sqlite3
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.ports.went import ANSWERED, UNKNOWN, Question
from cortex.storage import SQLiteDatabase, StorageCapacityError, StorageError, went_store
from cortex.storage.maintenance import StorageMaintenance
from cortex.storage.went_store import KEPT_DAYS, MOST, WentStore
from cortex.storage.whole_copy import WholeCopy

NOW = 1_900_000_000_000
DAY = 86_400_000


def question(words: str = "The same error.\nparser.py, line 88") -> Question:
    return Question("Anthropic", "Claude Sonnet 5.6", words, read=False)


class World:
    def __init__(self, folder: Path) -> None:
        self.clock = FakeClock(wall_unix_ms=NOW, mono_ns=10**12)
        self.folder = folder
        self.database = SQLiteDatabase(folder / "cortex.sqlite3", clock=self.clock)
        self.store = WentStore(self.database, self.clock)
        self.maintenance = StorageMaintenance(
            self.database, storage_root=folder, clock=self.clock
        )

    def later(self, milliseconds: int) -> None:
        self.clock.advance(wall_ms=milliseconds, monotonic_ns=milliseconds * 1_000_000)

    async def goes(self, words: str, name: str = "") -> str:
        name = name or f"ask {words[:12]}"
        await self.store.goes(name, question(words), 1)
        return name

    async def words(self) -> list[str]:
        return [went.question.words for went in await self.store.of_the_week()]

    @property
    def bytes(self) -> bytes:
        return (self.folder / "cortex.sqlite3").read_bytes()


@pytest.fixture
async def world(tmp_path: Path) -> AsyncIterator[World]:
    world = World(tmp_path / "data")
    await world.database.start()
    yield world
    await world.database.close()


async def test_it_stands_there_before_it_leaves_and_afterwards_with_what_came(world: World) -> None:
    await world.store.goes("ask 1", question(), 48_000)
    [went] = await world.store.of_the_week()
    assert (went.name, went.at, went.question, went.came, went.micros, went.at_most) == (
        "ask 1", NOW, question(), "", 48_000, True,
    )  # fmt: skip
    assert await world.store.ends("ask 1", ANSWERED, answer="A name hides str.", micros=4_200)
    [went] = await world.store.of_the_week()
    assert (went.came, went.answer, went.micros, went.at_most) == (
        ANSWERED, "A name hides str.", 4_200, False,
    )  # fmt: skip


async def test_it_is_written_and_forgotten_so_firmly_that_a_power_cut_changes_nothing(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After an ordinary commit it may still be in the cache of the drive."""

    held: list[tuple[int, int]] = []
    add, remove = went_store._add, went_store.remove

    def look(connection: sqlite3.Connection) -> None:
        synchronous, empties = (
            connection.execute(f"PRAGMA {what}").fetchone()[0] for what in ("synchronous", "fullfsync")
        )
        held.append((synchronous, empties))

    def adds(row: Any, connection: sqlite3.Connection) -> None:
        look(connection)
        add(row, connection)

    def removes(connection: sqlite3.Connection, *which: Any) -> int:
        look(connection)
        return remove(connection, *which)

    monkeypatch.setattr(went_store, "_add", adds)
    await world.goes("this one")
    monkeypatch.setattr(went_store, "remove", removes)
    await world.store.forget()
    extra = 3
    assert held == [(extra, 1), (extra, 1)]


async def test_it_does_not_go_twice_under_one_name(world: World) -> None:
    await world.goes("the one that somebody has read", "ask 1")
    with pytest.raises(StorageError):
        await world.goes("another one", "ask 1")
    assert await world.words() == ["the one that somebody has read"]


async def test_what_did_not_go_after_all_is_not_kept(world: World) -> None:
    await world.store.stays(await world.goes("a secret of theirs"))
    assert await world.store.of_the_week() == []
    assert b"a secret of theirs" not in world.bytes


async def test_the_latest_comes_first_and_the_oldest_goes_for_a_newer_one(world: World) -> None:
    for number in range(MOST + 3):
        await world.goes(f"request {number:02}, {'x' * 6_000}")
        world.later(1_000)
    words = [one[:10] for one in await world.words()]
    assert words == [f"request {number:02}" for number in range(MOST + 2, 2, -1)]
    assert b"request 02" not in world.bytes and b"request 03" in world.bytes


async def test_after_a_week_nobody_can_read_it_any_more(world: World) -> None:
    await world.goes("the older one")
    world.later(DAY)
    await world.goes("the newer one")
    world.later((KEPT_DAYS - 1) * DAY)
    assert await world.words() == ["the newer one"]
    assert b"the older one" in world.bytes, "nobody has swept yet"
    assert (await world.maintenance.enforce_retention())["claude"] == 1
    assert b"the older one" not in world.bytes and b"the newer one" in world.bytes


async def test_the_week_of_one_that_is_from_tomorrow_begins_when_it_is_found(world: World) -> None:
    """The clock was wrong by a year when it was written, and somebody has set it right."""

    world.clock.jump_wall(365 * DAY)
    await world.goes("from the future")
    world.clock.jump_wall(-365 * DAY)
    await world.goes("the newer one")
    [first, second] = await world.store.of_the_week()
    assert (first.question.words, second.question.words) == ("the newer one", "from the future")
    assert second.at == NOW
    world.later(KEPT_DAYS * DAY + 1)
    assert await world.words() == []
    assert (await world.maintenance.enforce_retention())["claude"] == 2


async def test_it_is_found_by_whoever_sweeps_although_nobody_reads_the_list(world: World) -> None:
    world.clock.jump_wall(365 * DAY)
    await world.goes("from the future")
    world.clock.jump_wall(-365 * DAY)
    await world.maintenance.enforce_retention()
    world.later(KEPT_DAYS * DAY + 1)
    assert (await world.maintenance.enforce_retention())["claude"] == 1
    assert b"from the future" not in world.bytes


async def test_a_clock_that_is_set_right_by_a_little_changes_nothing(world: World) -> None:
    await world.goes("just now")
    world.clock.jump_wall(-30_000)
    [went] = await world.store.of_the_week()
    assert went.at == NOW


CRASHES = """
import asyncio, os, signal, sys
from pathlib import Path

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.config.settings import LLMConfig
from cortex.services.llm_engine import anthropic_planner
from cortex.services.llm_engine.anthropic_planner import AnthropicPlanner
from cortex.storage import SQLiteDatabase
from cortex.storage.went_store import WentStore
from cortex.tests.support.claude import AGREED, KEY, NoKeychain, Reply, Server, outbound, refused, stand_in

when = sys.argv[2]


def dies():
    os.kill(os.getpid(), signal.SIGKILL)


class NoLimits:
    async def reserve(self, micros):
        return True

    async def settle(self, reserved, spent):
        pass


class Crashes(WentStore):
    async def goes(self, name, question, micros):
        await super().goes(name, question, micros)
        if when == "before the first":
            dies()

    async def ends(self, name, came, **how):
        found = await super().ends(name, came, **how)
        if when == ("between the two" if came else "before the second"):
            dies()
        return found


async def main():
    patch = pytest.MonkeyPatch()
    anthropic_planner._PAUSE = (0.0, 0.0)
    async with Server(Reply(refused("overloaded_error"), 529)) as server:
        stand_in(patch, server.address)
        NoKeychain(patch).keep("direct", KEY)
        clock = FakeClock(wall_unix_ms=1_900_000_000_000)
        book = Crashes(SQLiteDatabase(Path(sys.argv[1]) / "cortex.sqlite3", clock=clock), clock)
        planner = AnthropicPlanner(LLMConfig(privacy=AGREED), spending=NoLimits(), book=book)
        await planner.write_plan(outbound(), unless=lambda: "")


asyncio.run(main())
"""


@pytest.mark.parametrize(
    ("when", "came"),
    [("before the first", UNKNOWN), ("between the two", "busy"), ("before the second", UNKNOWN)],
)
async def test_after_a_crash_it_says_what_is_known_and_no_more(
    tmp_path: Path, when: str, came: str
) -> None:
    """It may have gone, or it has, or a second time. Nobody can say more than what stands there."""

    folder = tmp_path / "data"
    done = subprocess.run(
        [sys.executable, "-c", CRASHES, str(folder), when], capture_output=True, text=True, timeout=60
    )
    assert done.returncode == -signal.SIGKILL, done.stderr
    world = World(folder)
    [went] = await world.store.of_the_week()
    assert went.came == came
    assert went.question.words.startswith("The same error for eight minutes.\nparser.py, line 88")
    assert (went.micros > 0) is (came == UNKNOWN), "so much it can have cost"
    await world.database.close()


# -- erasing ----------------------------------------------------------------


async def test_whatever_is_forgotten_is_gone_from_the_file(world: World) -> None:
    for number in range(20):
        await world.goes(f"request {number:02}, {'x' * 9_000}")
        world.later(1_000)
    await world.store.forget(0, NOW + 5_000)
    await world.store.forget(NOW + 8_000, NOW + 12_000)
    left = [number for number in range(20) if f"request {number:02}".encode() in world.bytes]
    assert left == [5, 6, 7, *range(12, 20)]
    await world.store.forget()
    assert await world.store.of_the_week() == [] and b"xxxxxxxx" not in world.bytes


async def test_an_answer_that_comes_after_that_brings_nothing_back(world: World) -> None:
    name = await world.goes("this one")
    await world.store.forget()
    assert not await world.store.ends(name, ANSWERED, answer="too late", micros=1)
    assert await world.store.of_the_week() == [] and b"too late" not in world.bytes


async def test_on_a_full_disk_the_rows_are_gone_all_the_same(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def full(_: object) -> None:
        raise StorageCapacityError("the disk is full")

    await world.goes("forget me")
    monkeypatch.setattr(world.database, "maintenance", full)
    await world.store.forget()
    assert await world.store.of_the_week() == [] and b"forget me" not in world.bytes


@pytest.mark.parametrize(("scopes", "stays"), [(("all",), 0), (("derived",), 0), (("sessions",), 1)])
async def test_it_goes_with_everything_else_that_is_known(
    world: World, scopes: tuple[str, ...], stays: int
) -> None:
    await world.goes("this one")
    erased = await world.maintenance.erase(scopes)
    assert erased.counts.get("claude", 0) == 1 - stays
    assert len(await world.store.of_the_week()) == stays


async def test_it_is_in_the_copy_somebody_asks_for_and_in_no_other(
    world: World, tmp_path: Path
) -> None:
    await world.goes("what they worked on")
    database = world.database
    before_a_migration = await database.read(
        lambda connection: database._backup_sync(tmp_path / "copy.sqlite3", connection=connection)
    )
    with sqlite3.connect(before_a_migration) as found:
        assert found.execute("SELECT count(*) FROM claude_requests").fetchone()[0] == 0
    assert b"what they worked on" not in before_a_migration.read_bytes()
    copy = WholeCopy(
        world.database, storage_root=world.folder, settings_root=tmp_path, clock=world.clock
    )
    kept = json.loads((await copy.make()).read_text("utf-8"))["database"]["claude_requests"]
    assert [row["words"] for row in kept["rows"]] == ["what they worked on"]
