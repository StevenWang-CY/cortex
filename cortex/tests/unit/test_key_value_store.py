"""Small records under a name, in one namespace of the database."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.storage.database import SQLiteDatabase, StorageCorruptionError
from cortex.storage.key_value_store import Firmly, SQLiteKeyValueStore


class Watched(SQLiteDatabase):
    """Remembers how each transaction was committed."""

    firm: list[bool]

    async def transaction(self, operation: Any, *, firm: bool = False) -> Any:
        self.firm.append(firm)
        return await super().transaction(operation, firm=firm)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(wall_unix_ms=1_900_000_000_000)


@pytest.fixture
async def database(tmp_path: Path) -> AsyncIterator[Watched]:
    database = Watched(tmp_path / "cortex.sqlite3")
    database.firm = []
    yield database
    await database.close()


async def test_names_are_listed_by_how_they_begin(database: Watched, clock: FakeClock) -> None:
    store = SQLiteKeyValueStore(database, clock=clock)
    for key in ("day:2026-12-22", "day:2026-12-21", "days", "goal", "day%"):
        await store.set_json(key, {})
    assert await store.keys("day:") == ["day:2026-12-21", "day:2026-12-22"]
    assert await store.keys("day%") == ["day%"]
    assert await store.keys() == ["day%", "day:2026-12-21", "day:2026-12-22", "days", "goal"]


async def test_what_was_deleted_is_not_there(database: Watched, clock: FakeClock) -> None:
    store = SQLiteKeyValueStore(database, clock=clock)
    await store.set_json("kept", {"n": 1})
    await store.set_json("kept", {"n": 2})
    await store.set_json("gone", {})
    await store.delete("gone")
    await store.delete("never there")
    assert (await store.keys(), await store.get_json("kept")) == (["kept"], {"n": 2})
    assert await store.get_json("gone") is None


@pytest.mark.parametrize("damage", ["value_json='{\"n\":2}'", "value_json='{'", "value_json='[]'"])
async def test_what_somebody_has_edited_is_not_believed(
    database: Watched, clock: FakeClock, damage: str
) -> None:
    store = SQLiteKeyValueStore(database, clock=clock)
    await store.set_json("one", {"n": 1})
    await store.set_json("other", {"n": 1})
    await database.transaction(
        lambda connection: connection.execute(f"UPDATE key_values SET {damage} WHERE key='one'")
    )
    with pytest.raises(StorageCorruptionError, match="'one' is not what was written"):
        await store.get_json("one")
    assert await store.get_json("other") == {"n": 1}


async def test_namespaces_do_not_see_each_other(database: Watched, clock: FakeClock) -> None:
    one = SQLiteKeyValueStore(database, key_prefix="one", clock=clock)
    other = SQLiteKeyValueStore(database, key_prefix="other", clock=clock)
    await one.set_json("same", {"n": 1})
    await other.delete("same")
    assert (await one.get_json("same"), await other.keys()) == ({"n": 1}, [])


async def test_whoever_acts_on_what_they_wrote_can_have_it_written_firmly(
    database: Watched, clock: FakeClock
) -> None:
    store = SQLiteKeyValueStore(database, clock=clock)
    await store.set_json("plain", {})
    await Firmly(store).set_json("firm", {"n": 1})
    assert database.firm == [False, True]
    assert await Firmly(store).get_json("firm") == await store.get_json("firm") == {"n": 1}
