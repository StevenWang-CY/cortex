"""What went to Claude stands here for a week, whatever happens meanwhile, and goes when it is to."""

from __future__ import annotations

import json
import signal
import sqlite3
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.ports.went import ANSWERED, UNKNOWN, Question
from cortex.storage import SQLiteDatabase, StorageCapacityError
from cortex.storage.maintenance import StorageMaintenance
from cortex.storage.went_store import KEPT_DAYS, MOST, WentStore
from cortex.storage.whole_copy import WholeCopy

NOW = 1_900_000_000_000
DAY = 86_400_000


def question(words: str = "<NOTICED>\nThe same error.\n</NOTICED>", **changes: object) -> Question:
    given = {"rule": "same error", "receiver": "Anthropic", "model": "Claude Sonnet 5.6"}
    return Question(**{**given, "words": words, "read": False, **changes})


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
    name = await world.store.goes(question(), 48_000)
    [went] = await world.store.of_the_week()
    assert (went.id, went.at, went.question, went.came, went.micros) == (
        name, NOW, question(), "", 48_000,
    )  # fmt: skip
    await world.store.ends(name, ANSWERED, answer="A name hides str.", micros=4_200)
    [went] = await world.store.of_the_week()
    assert (went.came, went.answer, went.micros) == (ANSWERED, "A name hides str.", 4_200)


async def test_what_did_not_go_after_all_is_not_kept(world: World) -> None:
    await world.store.stays(await world.store.goes(question("a secret of theirs"), 1))
    assert await world.store.of_the_week() == []
    assert b"a secret of theirs" not in world.bytes


async def test_the_latest_comes_first_and_the_oldest_goes_for_a_newer_one(world: World) -> None:
    for number in range(MOST + 3):
        await world.store.goes(question(f"request {number:02}, {'x' * 6_000}"), 1)
        world.later(1_000)
    words = [one[:10] for one in await world.words()]
    assert words == [f"request {number:02}" for number in range(MOST + 2, 2, -1)]
    assert b"request 02" not in world.bytes and b"request 03" in world.bytes


async def test_after_a_week_nobody_can_read_it_any_more(world: World) -> None:
    await world.store.goes(question("the older one"), 1)
    world.later(DAY)
    await world.store.goes(question("the newer one"), 1)
    world.later((KEPT_DAYS - 1) * DAY)
    assert await world.words() == ["the newer one"]
    assert b"the older one" in world.bytes, "nobody has swept yet"
    assert (await world.maintenance.enforce_retention())["claude"] == 1
    assert b"the older one" not in world.bytes and b"the newer one" in world.bytes


CRASHES = """
import asyncio, os, signal, sys
from pathlib import Path

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.config.settings import LLMConfig
from cortex.services.llm_engine.anthropic_planner import AnthropicPlanner
from cortex.storage import SQLiteDatabase
from cortex.storage.went_store import WentStore
from cortex.tests.support.claude import AGREED, KEY, NoKeychain, outbound, stand_in


class NoLimits:
    async def reserve(self, micros):
        return True


class Crashes(WentStore):
    async def goes(self, question, micros):
        await super().goes(question, micros)
        os.kill(os.getpid(), signal.SIGKILL)


async def main():
    patch = pytest.MonkeyPatch()
    stand_in(patch, "http://127.0.0.1:9")
    NoKeychain(patch).keep("direct", KEY)
    clock = FakeClock(wall_unix_ms=1_900_000_000_000)
    book = Crashes(SQLiteDatabase(Path(sys.argv[1]) / "cortex.sqlite3", clock=clock), clock)
    planner = AnthropicPlanner(LLMConfig(privacy=AGREED), spending=NoLimits(), book=book)
    await planner.write_plan(outbound(), unless=lambda: "")


asyncio.run(main())
"""


async def test_after_a_crash_between_written_and_sent_it_says_that_it_may_have_gone(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "data"
    done = subprocess.run(
        [sys.executable, "-c", CRASHES, str(folder)], capture_output=True, text=True, timeout=60
    )
    assert done.returncode == -signal.SIGKILL, done.stderr
    world = World(folder)
    [went] = await world.store.of_the_week()
    assert went.came == UNKNOWN
    assert went.question.words.startswith("<NOTICED>\nThe same error for eight minutes.")
    assert went.micros > 0, "so much it can have cost"
    await world.database.close()


# -- erasing ----------------------------------------------------------------


async def test_whatever_is_forgotten_is_gone_from_the_file(world: World) -> None:
    for number in range(20):
        await world.store.goes(question(f"request {number:02}, {'x' * 9_000}"), 1)
        world.later(1_000)
    await world.store.forget(NOW + 5_000)
    left = world.bytes
    assert [f"request {n:02}".encode() in left for n in (4, 5)] == [False, True]
    await world.store.forget()
    assert await world.store.of_the_week() == [] and b"xxxxxxxx" not in world.bytes


async def test_an_answer_that_comes_after_that_brings_nothing_back(world: World) -> None:
    name = await world.store.goes(question(), 1)
    await world.store.forget()
    await world.store.ends(name, ANSWERED, answer="too late", micros=1)
    assert await world.store.of_the_week() == [] and b"too late" not in world.bytes


async def test_on_a_full_disk_the_rows_are_gone_all_the_same(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def full(_: object) -> None:
        raise StorageCapacityError("the disk is full")

    await world.store.goes(question("forget me"), 1)
    monkeypatch.setattr(world.database, "maintenance", full)
    await world.store.forget()
    assert await world.store.of_the_week() == [] and b"forget me" not in world.bytes


@pytest.mark.parametrize(("scopes", "stays"), [(("all",), 0), (("derived",), 0), (("sessions",), 1)])
async def test_it_goes_with_everything_else_that_is_known(
    world: World, scopes: tuple[str, ...], stays: int
) -> None:
    await world.store.goes(question(), 1)
    erased = await world.maintenance.erase(scopes)
    assert erased.counts.get("claude", 0) == 1 - stays
    assert len(await world.store.of_the_week()) == stays


async def test_it_is_in_the_copy_somebody_asks_for_and_in_no_other(
    world: World, tmp_path: Path
) -> None:
    await world.store.goes(question("what they worked on"), 1)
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
