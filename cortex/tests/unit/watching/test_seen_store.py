"""What the camera saw, on the disk: a row for every five minutes, and gone when it is erased."""

from __future__ import annotations

import sqlite3
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from cortex.storage.database import SQLiteDatabase, StorageError
from cortex.storage.seen_store import SeenRow, SeenStore

FIVE = 300_000
NINE = 1_800_000_000_000 // 86_400_000 * 86_400_000 + 9 * 3_600_000
EVER = 0, 1 << 60


@pytest.fixture
async def database(tmp_path: Path) -> AsyncIterator[SQLiteDatabase]:
    database = SQLiteDatabase(tmp_path / "data" / "cortex.sqlite3")
    await database.start()
    yield database
    await database.close()


async def opened(database: SQLiteDatabase) -> SeenStore:
    store = SeenStore(database)
    await store.load()
    return store


def row(place: int, **known: int) -> SeenRow:
    return SeenRow(NINE + place * FIVE, 300, 100, **known)


async def test_what_is_kept_is_there_at_once_and_after_a_new_start(database: SQLiteDatabase) -> None:
    store = await opened(database)
    whole = SeenRow(NINE + FIVE, 280, 97, 88, 716, 142, 31)
    for each in (row(2, pulse=720), whole, row(0)):
        store.keep(each)
    assert store.between(*EVER) == [row(0), whole, row(2, pulse=720)]
    assert store.between(NINE + 1, NINE + 2 * FIVE) == [whole], "those that begin in this time"
    await store.written()
    assert (await opened(database)).between(*EVER) == store.between(*EVER)


async def test_the_same_five_minutes_are_one_row_and_the_later_word_holds(database: SQLiteDatabase) -> None:
    store = await opened(database)
    for pulse in (700, 710, 720):
        store.keep(row(0, pulse=pulse))
    await store.written()
    assert (await opened(database)).between(*EVER) == store.between(*EVER) == [row(0, pulse=720)]


async def test_of_the_same_five_minutes_the_row_stays_that_has_seen_more_of_them(
    database: SQLiteDatabase,
) -> None:
    """Cortex was started again within them, or somebody has set the clock back."""

    store = await opened(database)
    whole = SeenRow(NINE, 275, 100, 97, 716)
    store.keep(whole)
    await store.written()
    again = await opened(database)
    again.keep(SeenRow(NINE, 15, 100))
    assert again.between(*EVER) == [whole]
    await again.written()
    assert (await opened(database)).between(*EVER) == [whole]
    again.keep(more := SeenRow(NINE, 280, 90))
    assert again.between(*EVER) == [more]


async def test_what_only_reaches_into_a_time_goes_with_it(database: SQLiteDatabase) -> None:
    store = await opened(database)
    for place in range(6):
        store.keep(row(place))
    await store.erase(NINE + 2 * FIVE + 1, NINE + 4 * FIVE)
    left = [row(0), row(1), row(4), row(5)]
    assert store.between(*EVER) == left and (await opened(database)).between(*EVER) == left


async def test_all_of_it_can_go_at_once_and_nothing_comes_after_that(database: SQLiteDatabase) -> None:
    store = await opened(database)
    store.keep(row(0))
    async with store.erased():
        store.keep(row(1))
        await database.transaction(lambda connection: connection.execute("DELETE FROM estimate_seen") and None)
    await store.written()
    assert store.between(*EVER) == (await opened(database)).between(*EVER) == []


async def test_a_row_that_makes_no_sense_is_refused_by_the_table(database: SQLiteDatabase) -> None:
    for wrong in (row(0, at_screen=101), row(0, pulse=-1), SeenRow(NINE, 0, 50), SeenRow(NINE, 601, 50)):
        with pytest.raises((StorageError, sqlite3.IntegrityError)):
            await database.transaction(
                lambda connection, wrong=wrong: connection.execute(
                    f"INSERT INTO estimate_seen VALUES ({', '.join('?' * len(wrong))})", wrong
                ) and None
            )  # fmt: skip
