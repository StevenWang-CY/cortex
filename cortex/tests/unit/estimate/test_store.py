"""The rows on the disk: written in order, forgotten to the last byte, and nowhere else."""

from __future__ import annotations

import asyncio
import json
import random
import sqlite3
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from cortex.application.clock import FakeClock
from cortex.services.estimate import Estimate, SameError
from cortex.storage.database import (
    CURRENT_SCHEMA_VERSION,
    SQLiteDatabase,
    StorageCapacityError,
)
from cortex.storage.estimate_store import MOST, TABLES, EstimateStore
from cortex.storage.maintenance import StorageMaintenance
from cortex.storage.whole_copy import WholeCopy
from cortex.tests.unit.estimate.kept import NINE, Desk, Kept

FIVE = 300_000
DAY = 288 * FIVE
EVER = 0, 1 << 60
OPEN = NINE + 2 * FIVE, "h0"
"""Until when, and what tools belong to."""
OVER = 0, ""


@pytest.fixture
async def database(tmp_path: Path) -> AsyncIterator[SQLiteDatabase]:
    database = SQLiteDatabase(tmp_path / "data" / "cortex.sqlite3")
    await database.start()
    yield database
    await database.close()


async def written(store: EstimateStore, *, all_of_it: bool = True) -> None:
    async with asyncio.timeout(20):
        while all_of_it and store._waiting or store._writer and not store._writer.done():
            await asyncio.sleep(0.001)


async def on_disk(database: SQLiteDatabase, table: str) -> list[tuple]:
    query = f"SELECT * FROM {table} ORDER BY start_unix_ms"
    return await database.read(lambda c: [tuple(row) for row in c.execute(query)])


async def another(database: SQLiteDatabase) -> EstimateStore:
    store = EstimateStore(database)
    await store.load()
    return store


# -- keeping --------------------------------------------------------------------------


async def test_what_is_kept_is_there_at_once_and_after_a_new_start(database) -> None:
    store = await another(database)
    rows = (
        [(NINE, 80, False), (NINE + FIVE, 100, True)], [(NINE, NINE + 9, 900, "a1", *OVER)],
        [(NINE, NINE + 5, "same error", 16, False)],
    )
    # Whatever can be gone through once is enough.
    store.keep(*map(iter, rows))
    store.say((NINE, NINE + 9, "easy", NINE + 10))
    first = [ask(*EVER) for ask in (store.fives, store.pieces, store.hard, store.said)]
    assert first == [
        [(NINE, 80, False), (NINE + FIVE, 100, True)], [(NINE, NINE + 9, 900)],
        [(NINE, NINE + 5, "same error", 16)], [(NINE, NINE + 9, "easy", NINE + 10)],
    ]
    await store.written()
    store = await another(database)
    assert [ask(*EVER) for ask in (store.fives, store.pieces, store.hard, store.said)] == first


async def test_what_was_open_is_replaced_and_told_to_nobody(database) -> None:
    store = await another(database)
    store.keep([], [(NINE, NINE + 9, 60, "a1", *OPEN)], [(NINE, NINE + 9, "same error", 9, True)])
    # The second is mail or a film: it is open, and nothing belongs to it.
    rows = [(NINE, NINE + 20, 900, "a1", *OVER), (NINE + 20, NINE + 30, 9, "b2", OPEN[0], "")]
    store.keep([], rows, [])
    await store.written()
    assert await on_disk(database, "estimate_pieces") == rows
    assert await on_disk(database, "estimate_hard") == []
    assert store.pieces(*EVER) == [(NINE, NINE + 20, 900)]
    assert await EstimateStore(database).load() == (rows[1:], [])


async def test_the_same_five_minutes_have_one_row(database) -> None:
    store = await another(database)
    store.keep([(NINE, 80, True)], [], [])
    store.keep([(NINE, 30, False)], [], [])
    await store.written()
    assert store.fives(*EVER) == await on_disk(database, "estimate_fives") == [(NINE, 30, False)]


async def test_two_errors_at_the_same_time_are_two_rows(database) -> None:
    store = await another(database)
    rows = [(NINE, NINE + 9, "same error", minutes, False) for minutes in (40, 55)]
    store.keep([], [], rows)
    await store.written()
    store = await another(database)
    assert store.hard(*EVER) == [row[:4] for row in rows]


async def test_a_word_is_said_once_and_can_be_taken_back(database) -> None:
    store = await another(database)
    store.say((NINE, NINE + 9, "hard", 1))
    store.say((NINE, NINE + 9, "hard", 2))
    store.say((NINE, NINE + 9, "easy", 3))
    store.unsay(NINE, NINE + 9, "easy")
    await store.written()
    assert store.said(*EVER) == await on_disk(database, "estimate_said") == [
        (NINE, NINE + 9, "hard", 2),
    ]


async def test_a_row_belongs_to_every_time_it_reaches_into(database) -> None:
    store = await another(database)
    store.keep([(NINE, 80, False)], [(NINE, NINE + 100, 900, "a1", *OVER)], [])
    for start, end, there in ((0, NINE, 0), (0, NINE + 1, 1), (NINE + 99, NINE + 101, 1),
                              (NINE + 100, NINE + 101, 0)):
        assert len(store.pieces(start, end)) == there
    assert store.fives(NINE + FIVE - 1, NINE + FIVE) == [(NINE, 80, False)]
    assert store.fives(NINE + FIVE, NINE + 2 * FIVE) == []
    await store.written()


async def test_the_rows_in_memory_that_other_tests_use_are_like_these(database) -> None:
    store, kept, dice = await another(database), Kept(), random.Random(5)
    asks = "fives", "pieces", "hard", "said"

    def stretch() -> tuple[int, int]:
        """Many of them end just where another begins."""

        start = NINE + dice.randrange(30) * 100_000
        return start, start + dice.randrange(1, 10) * 100_000

    for turn in range(400):
        what = dice.random()
        if what < 0.6:
            five = NINE + dice.randrange(12) * FIVE, dice.randrange(1, 101), dice.random() < 0.4
            start, end = stretch()
            still = OPEN if dice.random() < 0.4 else OVER
            pieces = [(start + turn, end + turn, 900 + turn, "a1", *still)]
            hard = [(*stretch(), "same error", 16 + turn, dice.random() < 0.4)]
            for rows in (store, kept):
                rows.keep([five], pieces, hard)
        elif what < 0.9:
            name = *stretch(), dice.choice(("hard", "easy", "not one thing"))
            for rows in (store, kept):
                rows.say((*name, turn))
                if turn % 3 == 0:
                    rows.unsay(*name)
        else:
            when = stretch()
            for rows in (store, kept):
                await rows.erase(*when)
        when = stretch()
        for ask in asks:
            assert sorted(getattr(store, ask)(*when)) == sorted(getattr(kept, ask)(*when)), ask
    for rows in (store, kept):
        rows.keep([], [(NINE, NINE + 9, 60, "a1", *OPEN)], [(NINE, NINE + 9, "same error", 9, True)])
    await store.written()
    store = EstimateStore(database)
    assert await store.load() == kept.still
    for ask in asks:
        assert sorted(getattr(store, ask)(*EVER)) == sorted(getattr(kept, ask)(*EVER)), ask


async def test_nobody_waits_for_the_disk(database) -> None:
    store = await another(database)
    gate = asyncio.get_running_loop().create_future()
    real, transactions = database.transaction, []

    async def slow(operation, *, firm=False):
        transactions.append(firm)
        await gate
        return await real(operation, firm=firm)

    database.transaction = slow
    for place in range(5):
        store.keep([(NINE + place * FIVE, 50, False)], [], [])
        await asyncio.sleep(0)
    assert len(store.fives(*EVER)) == 5 and await on_disk(database, "estimate_fives") == []
    gate.set_result(None)
    await written(store)
    assert len(await on_disk(database, "estimate_fives")) == 5
    # The first one alone, and all that came meanwhile together.
    assert transactions == [False, False]


# -- a disk that cannot be written ----------------------------------------------------


async def full(operation, *, firm=False):
    raise StorageCapacityError("full")


async def test_what_could_not_be_written_waits_for_the_next(database, caplog) -> None:
    store = await another(database)
    real, database.transaction = database.transaction, full
    store.keep([(NINE, 80, False)], [], [])
    store.say((NINE, NINE + 9, "hard", 1))
    await asyncio.sleep(0.01)
    assert "could not be written down yet" in caplog.text
    with pytest.raises(StorageCapacityError):
        await store.erase(NINE, NINE + 1)
    assert store.fives(*EVER) == []
    for place in range(MOST + 50):
        store.keep([(NINE + (1 + place) * FIVE, 80, False)], [], [])
        await asyncio.sleep(0)
    assert len(store._waiting) == MOST
    database.transaction = real
    store.keep([], [], [])
    await written(store)
    # What was to be erased is not among what comes back with the disk, and neither is what
    # had waited for the longest.
    assert await on_disk(database, "estimate_said") == []
    rows = await on_disk(database, "estimate_fives")
    assert len(rows) == MOST - 2 and rows[-1][0] == NINE + (MOST + 50) * FIVE


async def test_it_is_written_in_the_order_in_which_it_was_told_whatever_goes_wrong(database) -> None:
    """They say something and take it back while the disk is full."""

    store = await another(database)
    gate = asyncio.get_running_loop().create_future()
    real = database.transaction

    async def slow_and_full(operation, *, firm=False):
        await gate
        await full(operation)

    database.transaction = slow_and_full
    store.say((NINE, NINE + 9, "hard", 1))
    await asyncio.sleep(0)
    store.unsay(NINE, NINE + 9, "hard")
    gate.set_result(None)
    await written(store, all_of_it=False)
    database.transaction = real
    store.keep([], [], [])
    await written(store)
    assert await on_disk(database, "estimate_said") == []


async def test_what_was_asked_to_go_goes_although_it_has_waited_for_the_longest(database) -> None:
    store = await another(database)
    store.keep([(NINE, 80, False)], [], [])
    await written(store)
    real, database.transaction = database.transaction, full
    with pytest.raises(StorageCapacityError):
        await store.erase(NINE, NINE + 1)
    for place in range(MOST + 50):
        store.say((NINE + DAY, NINE + DAY + 9, "hard", place))
        await asyncio.sleep(0)
    await written(store, all_of_it=False)
    database.transaction = real
    store.unsay(NINE + DAY, NINE + DAY + 9, "hard")
    await written(store)
    assert await on_disk(database, "estimate_fives") == []


async def test_what_was_asked_to_go_goes_however_much_else_is_waiting(database) -> None:
    store = await another(database)
    store.keep([(NINE, 80, False)], [], [])
    await written(store)
    gate = asyncio.get_running_loop().create_future()
    real = database.transaction

    async def slow(operation, *, firm=False):
        await gate
        return await real(operation, firm=firm)

    database.transaction = slow
    for place in range(MOST):
        store.say((NINE, NINE + 9, "hard", place))
    await asyncio.sleep(0)
    erasing = asyncio.create_task(store.erase(NINE, NINE + 1))
    await asyncio.sleep(0)
    store.keep([(NINE + FIVE, 80, False)], [], [])
    gate.set_result(None)
    await erasing
    await written(store)
    assert await on_disk(database, "estimate_fives") == [(NINE + FIVE, 80, False)]
    assert await on_disk(database, "estimate_said") == []


@pytest.mark.parametrize(
    "refused",
    [
        lambda store: store.say((-5, NINE, "hard", 1)),
        lambda store: store.say((NINE, 1 << 63, "hard", 1)),
        lambda store: store.keep(
            [(NINE - FIVE, 80, False)], [(NINE, NINE + 9, 900, "a1", *OVER)],
            [(NINE, NINE + 9, "boredom", 16, False)],
        ),
    ],
    ids=["before 1970", "larger than any number there", "no such fact"],
)
async def test_what_the_database_refuses_is_left_out_and_nothing_else(
    database, caplog, refused
) -> None:
    store = await another(database)
    gate = asyncio.get_running_loop().create_future()
    real = database.transaction

    async def slow(operation, *, firm=False):
        await gate
        return await real(operation, firm=firm)

    # All in one transaction.
    database.transaction = slow
    store.keep([], [], [])
    await asyncio.sleep(0)
    store.keep([], [(NINE, NINE + 5, 60, "a0", *OPEN)], [])
    refused(store)
    store.keep([(NINE, 80, False)], [], [])
    store.say((NINE, NINE + 9, "easy", 1))
    gate.set_result(None)
    await store.written()
    assert "was refused and is left out" in caplog.text
    assert await on_disk(database, "estimate_fives") == [(NINE, 80, False)]
    assert await on_disk(database, "estimate_said") == [(NINE, NINE + 9, "easy", 1)]
    # Of a change that is refused nothing is made.
    assert await on_disk(database, "estimate_pieces") == []


async def test_a_day_with_a_word_that_is_refused_is_written_down(database) -> None:
    clock = FakeClock(wall_unix_ms=NINE, mono_ns=10**15)
    store = EstimateStore(database)
    estimate = Estimate(store, clock, lambda name: f"#{name}")
    await estimate.load()
    estimate.turn("parser")
    store.say((0, 1 << 63, "hard", NINE))
    for _ in range(8 * 360):
        clock.advance(wall_ms=10_000, monotonic_ns=10**10)
        estimate.here()
    await estimate.close()
    assert len(await on_disk(database, "estimate_fives")) == 96


async def test_nobody_who_ends_cortex_is_held_up_by_it(database, caplog) -> None:
    async def broken(operation, *, firm=False):
        raise RuntimeError("nobody has thought of this")

    store = await another(database)
    database.transaction = broken
    store.keep([(NINE, 80, False)], [], [])
    await store.written()
    assert "nobody has thought of this" in caplog.text


# -- forgetting -----------------------------------------------------------------------


def bytes_of(database: SQLiteDatabase) -> bytes:
    """Everything in the folder: the file, a journal, copies."""

    return b"".join(
        path.read_bytes() for path in database.path.parent.rglob("*") if path.is_file()
    )


def digest_of(day: int, place: int) -> str:
    return f"digest-{day:02d}-{place:03d}-of-something-long-enough-to-be-found"


async def fill(store: EstimateStore, days: int) -> None:
    for day in range(days):
        at = NINE + day * DAY
        store.keep(
            [(at + place * FIVE, 1 + place % 100, place % 3 == 0) for place in range(200)],
            [(at + place, at + place + 9, 900, digest_of(day, place), *OVER)
             for place in range(100)],
            [(at + place, at + place + 9, "same error", 1000 * day + place + 1, False)
             for place in range(50)],
        )
        store.say((at, at + 9, "hard", at))
    await written(store)


async def test_a_day_that_is_forgotten_is_gone_from_the_file_to_the_last_byte(database) -> None:
    store = await another(database)
    await fill(store, 5)
    assert digest_of(2, 50).encode() in bytes_of(database)
    await store.erase(NINE + 2 * DAY - 1, NINE + 3 * DAY - 1)
    after = bytes_of(database)
    for place in range(100):
        assert digest_of(2, place).encode() not in after
        assert digest_of(1, place).encode() in after and digest_of(3, place).encode() in after
    for ask, a_day in ((store.fives, 200), (store.pieces, 100), (store.hard, 50), (store.said, 1)):
        assert ask(NINE + 2 * DAY, NINE + 3 * DAY - 1) == []
        assert len(ask(*EVER)) == 4 * a_day
    for table, a_day in zip(TABLES, (200, 100, 50, 1), strict=True):
        assert len(await on_disk(database, table)) == 4 * a_day
    # Everything else goes on as it did: without zeros over what others delete.
    secure = await database.read(lambda c: c.execute("PRAGMA secure_delete").fetchone()[0])
    assert secure == 2
    # And a day of which nothing is left takes no memory.
    await store.erase(*EVER)
    assert not store._fives and not store._pieces


async def test_however_long_a_time_is_to_be_forgotten_it_is(database) -> None:
    """The database refuses such numbers, and what it refuses is left out."""

    store = await another(database)
    await fill(store, 1)
    await store.erase(-1 << 70, 1 << 70)
    assert [await on_disk(database, table) for table in TABLES] == [[], [], [], []]


@pytest.mark.parametrize("seed", [0, 2, 6])
async def test_nothing_is_left_in_places_from_which_rows_were_moved(database, seed: int) -> None:
    """Rows that come in no order make the database move others about, and it leaves them where
    they were as well."""

    store, dice, made = await another(database), random.Random(seed), {}
    for turn in range(60):
        rows = []
        for place in range(8):
            start = NINE + dice.randrange(40 * DAY)
            digest = f"{(8 * turn + place + 1) * 2654435761 % 2**64:016x}"
            rows.append((start, start + dice.randrange(900_000, 9_000_000), 900, digest, *OVER))
            made[digest] = rows[-1][:2]
        store.keep([], rows, [])
        await written(store)
        if turn % 5 == 4:
            start = NINE + dice.randrange(40 * DAY)
            await store.erase(start, start + 5 * DAY)
    live = {row[3] for row in await on_disk(database, "estimate_pieces")}
    after, gone = bytes_of(database), made.keys() - live
    assert len(gone) > 100 and len(live) > 100
    assert not [digest for digest in gone if digest.encode() in after]
    times = [b"".join(at.to_bytes(6, "big") for at in made[digest]) for digest in gone]
    assert not [time for time in times if time in after]


async def test_without_room_to_write_the_file_anew_the_rows_are_gone_all_the_same(
    database, caplog
) -> None:
    store = await another(database)
    await fill(store, 1)
    database.maintenance = full
    await store.erase(*EVER)
    assert [await on_disk(database, table) for table in TABLES] == [[], [], [], []]
    assert "the file was not written anew" in caplog.text


async def test_an_hour_that_is_forgotten_takes_the_piece_that_reaches_into_it(database) -> None:
    """Also what is open on the disk, which ends with the last five minutes. Then it is killed."""

    clock = FakeClock(wall_unix_ms=NINE + 4 * FIVE, mono_ns=10**15)
    store = EstimateStore(database)
    estimate = Estimate(store, clock, lambda name: digest_of(0, len(name)))
    await estimate.load()
    estimate.turn("parser")
    for _ in range(260):
        clock.advance(wall_ms=10_000, monotonic_ns=10**10)
        estimate.here()
    await written(store)
    assert digest_of(0, 6).encode() in bytes_of(database)
    await estimate.forget(NINE + 12 * FIVE, NINE + 24 * FIVE)
    assert digest_of(0, 6).encode() not in bytes_of(database)
    assert await on_disk(database, "estimate_pieces") == []


async def test_what_was_open_leaves_nothing_behind_either(database) -> None:
    store = await another(database)
    rows = [
        (NINE + place, NINE + place + 9, 60, digest_of(0, place), OPEN[0], digest_of(1, place))
        for place in range(200)
    ]
    store.keep([], rows, [])
    await written(store)
    store.keep([], [], [])
    await written(store)
    assert b"digest-" not in bytes_of(database)


async def test_it_is_erased_firmly_and_what_waited_before_it_as_well(database) -> None:
    store = await another(database)
    real, transactions = database.transaction, []

    async def note(operation, *, firm=False):
        transactions.append(firm)
        return await real(operation, firm=firm)

    database.transaction = note
    store.keep([], [(NINE, NINE + 9, 900, digest_of(0, 0), *OVER)], [])
    await store.erase(NINE, NINE + 1)
    assert transactions[-1] is True and digest_of(0, 0).encode() not in bytes_of(database)
    assert await on_disk(database, "estimate_pieces") == []


def maintenance(database: SQLiteDatabase) -> StorageMaintenance:
    return StorageMaintenance(
        database, storage_root=database.path.parent,
    )


async def test_erasing_the_days_erases_what_was_estimated_of_them(database) -> None:
    clock = FakeClock(wall_unix_ms=NINE, mono_ns=10**15)
    store = EstimateStore(database)
    estimate = Estimate(store, clock, lambda name: digest_of(0, len(name)))
    await estimate.load()
    keeper = maintenance(database)
    keeper.when_erased("derived", estimate.erased)
    estimate.turn("parser", "work")
    for _ in range(130):
        clock.advance(wall_ms=10_000, monotonic_ns=10**10)
        estimate.here()
    estimate.struggling("E1", clock.continuous_ns() / 1e9 - 1000, SameError(16))
    await written(store)
    assert digest_of(0, 6).encode() in bytes_of(database)
    erased = await keeper.erase(("derived",))
    assert erased.counts["estimate"] == 5
    assert estimate.now().piece is None and estimate.day(*EVER) == ((), (), ())
    await estimate.close()
    assert [await on_disk(database, table) for table in TABLES] == [[], [], [], []]
    assert digest_of(0, 6).encode() not in bytes_of(database)


async def test_once_it_is_closed_everything_is_on_the_disk(database) -> None:
    clock = FakeClock(wall_unix_ms=NINE, mono_ns=10**15)
    estimate = Estimate(EstimateStore(database), clock, lambda name: digest_of(0, len(name)))
    await estimate.load()
    estimate.turn("parser", "work")
    for _ in range(100):
        estimate.here()
        clock.advance(wall_ms=10_000, monotonic_ns=10**10)
    await estimate.close()
    assert await on_disk(database, "estimate_pieces") == [
        # They may come back until five minutes after they were last seen.
        (NINE, NINE + 990_000, 990, digest_of(0, 6), NINE + 1_290_000, digest_of(0, 6)),
    ]
    assert len(await on_disk(database, "estimate_fives")) == 3


async def test_whatever_is_told_while_others_erase_does_not_come_back(database) -> None:
    store = await another(database)
    await fill(store, 1)

    def erase(connection: sqlite3.Connection) -> None:
        for table in TABLES:
            connection.execute(f"DELETE FROM {table}")

    async with store.erased():
        store.keep([(NINE, 80, False)], [(NINE, NINE + 9, 900, "a1", *OVER)], [])
        store.say((NINE, NINE + 9, "hard", 1))
        await database.transaction(erase)
    await written(store)
    assert [ask(*EVER) for ask in (store.fives, store.pieces, store.hard, store.said)] == [[]] * 4
    assert [await on_disk(database, table) for table in TABLES] == [[]] * 4


async def test_other_things_are_erased_without_it(database) -> None:
    store = await another(database)
    store.keep([(NINE, 80, False)], [], [])
    await written(store)
    await maintenance(database).erase(("policy", "sessions"))
    assert await on_disk(database, "estimate_fives") == [(NINE, 80, False)]


async def test_no_copy_of_the_database_has_any_of_it(database, tmp_path) -> None:
    """One is made before each migration, and stays."""

    store = await another(database)
    await fill(store, 2)
    copy = await database.read(
        lambda connection: database._backup_sync(tmp_path / "copy.sqlite3", connection=connection)
    )
    with sqlite3.connect(copy) as found:
        assert [found.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES] == [0] * 4
        assert found.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION
    assert b"digest-" not in copy.read_bytes()
    assert len(await on_disk(database, "estimate_pieces")) == 200


async def test_the_copy_that_somebody_asks_for_has_all_of_it(database, tmp_path) -> None:
    """A copy that is made before a migration has none: nobody has asked for that one."""

    store = await another(database)
    await fill(store, 1)
    copy = WholeCopy(
        database, storage_root=tmp_path / "data", settings_root=tmp_path / "settings",
        clock=FakeClock(wall_unix_ms=NINE),
    )  # fmt: skip
    kept = json.loads((await copy.make()).read_text("utf-8"))["database"]
    for table in TABLES:
        assert [tuple(row.values()) for row in kept[table]["rows"]] == await on_disk(database, table)
        assert kept[table]["rows"]


# -- how much it is -------------------------------------------------------------------


async def test_a_season_takes_less_than_a_hundred_kilobytes_of_memory(database) -> None:
    store = await another(database)
    for day in range(92):
        at = NINE + day * DAY
        store.keep(
            [(at + place * FIVE, 50, place > 100) for place in range(108)],
            [(at + place * 3_000_000, at + place * 3_000_000 + 2_400_000, 2400, "d" * 16, *OVER)
             for place in range(10)],
            [(at, at + 1_000_000, "same error", 16, False)],
        )
        store.say((at, at + 1_000_000, "hard", at))
    await written(store)
    size = sum(
        sys.getsizeof(part)
        for part in (store._fives, *store._fives.values(), store._pieces, store._hard, store._said)
    ) + sum(sys.getsizeof(row) + 4 * 32 for row in (*store._hard, *store._said))
    assert size < 100_000


async def test_a_day_costs_a_hundred_small_writes(database) -> None:
    store = await another(database)
    desk = Desk(rows=store)  # type: ignore[arg-type]
    real, transactions = database.transaction, 0

    async def note(operation, *, firm=False):
        nonlocal transactions
        transactions += 1
        return await real(operation, firm=firm)

    database.transaction = note
    for hour in range(9):
        desk.at(f"thing {hour}")
        for _ in range(12):
            desk.work(300)
            await written(store)
    assert transactions <= 110
    assert database.path.stat().st_size < 400_000
