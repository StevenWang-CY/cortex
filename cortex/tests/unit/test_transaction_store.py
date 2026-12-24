"""Transactions in SQLite: what is written, what is believed, and what erasing means."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from countermand.coordinator import CLOSED, State

from cortex.application.clock import FakeClock
from cortex.libs.schemas.intervention_transaction import (
    AuthorizationDenied,
    InterventionTransaction,
)
from cortex.services.consent.ladder import ConsentLadder
from cortex.services.intervention_engine.transaction import InterventionTransactionCoordinator
from cortex.services.intervention_engine.transaction_store import (
    InMemoryInterventionTransactionStore,
)
from cortex.services.keeping.local_time import this_mac
from cortex.services.presentation.hours import NIGHT_ENDS, at_hour, day_of
from cortex.storage import SQLiteDatabase, StorageCapacityError, StorageError
from cortex.storage.intervention_store import (
    SQLiteInterventionTransactionStore,
    _canonical_json,
    _sha256,
)
from cortex.storage.key_value_store import CONSENT, DIGESTS, GOALS, SAID, SQLiteKeyValueStore
from cortex.storage.maintenance import ActiveInterventionDataError, StorageMaintenance
from cortex.storage.whole_copy import WholeCopy
from cortex.tests.unit.transaction_desk import BROWSER, MINUTE_MS, Desk

FIXTURES = Path(__file__).parents[1] / "fixtures"
TABLES: dict[str, list[dict[str, Any]]] = json.loads(
    (FIXTURES / "transactions_0_6_0.json").read_text(encoding="utf-8")
)["tables"]
"""Every row Cortex 0.6.0 wrote for two transactions: one accepted, and one that
was taken back at the second attempt after a step had failed."""
TABLE = "intervention_transactions"
GOLDEN = {TABLE: TABLES[TABLE]}
"""What is left of them. The other tables repeated what stands in these rows."""


@pytest.fixture
async def database(tmp_path: Path) -> AsyncIterator[SQLiteDatabase]:
    found = SQLiteDatabase(tmp_path / "data" / "cortex.sqlite3")
    await found.start()
    yield found
    await found.close()


async def fill(database: SQLiteDatabase, rows: dict[str, list[dict[str, Any]]]) -> None:
    def write(connection: Any) -> None:
        for table, found in rows.items():
            for row in found:
                places = ",".join("?" for _ in row)
                connection.execute(
                    f"INSERT INTO {table}({','.join(row)}) VALUES ({places})", tuple(row.values())
                )

    await database.transaction(write)


async def count(database: SQLiteDatabase, table: str) -> int:
    return await database.read(
        lambda connection: int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    )


class Heard:
    """Listens to what SQLite is told."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self.database = database
        self.lines: list[str] = []

    async def __aenter__(self) -> list[str]:
        await self.database.read(lambda c: c.set_trace_callback(self.lines.append))
        return self.lines

    async def __aexit__(self, *_: object) -> None:
        await self.database.read(lambda c: c.set_trace_callback(None))


async def desk_on(database: SQLiteDatabase, *steps: str) -> Desk:
    desk = Desk(*steps)
    desk.store = SQLiteInterventionTransactionStore(database)  # type: ignore[assignment]
    desk.coordinator = desk._coordinator()
    await desk.show(desk.manifest)
    return desk


# -- rows of an older version ----------------------------------------------------------


async def test_rows_of_the_last_version_still_load(database: SQLiteDatabase) -> None:
    await fill(database, GOLDEN)
    journal = await SQLiteInterventionTransactionStore(database).load()
    applied, restored = journal.transactions["int_applied"], journal.transactions["int_restored"]
    assert (applied.state, restored.state) == ("applied", "restored")
    assert [len(item.receipts) for item in (applied, restored)] == [2, 4]
    # Fields it did not have yet.
    assert applied.open_until_unix_ms is None
    assert {receipt.disposition for receipt in restored.receipts} == {None}


def _desk_after(database: SQLiteDatabase, item: str, minutes: int) -> InterventionTransactionCoordinator:
    """A coordinator of this version, so long after the last one wrote this row."""

    [row] = [row for row in GOLDEN["intervention_transactions"] if row["intervention_id"] == item]
    clock = FakeClock(wall_unix_ms=row["updated_at_unix_ms"] + minutes * MINUTE_MS)
    store = SQLiteInterventionTransactionStore(database)
    return InterventionTransactionCoordinator(ConsentLadder(), store=store, clock=clock)


async def test_a_change_the_last_version_made_stays_and_can_be_undone(database: SQLiteDatabase) -> None:
    await fill(database, GOLDEN)
    coordinator = _desk_after(database, "int_applied", minutes=1)
    await coordinator.begin_again()
    undo = await coordinator.undo("int_applied")
    assert undo is not None and [back.action_id for back in undo.actions] == ["file", "docs"]
    stored = (await SQLiteInterventionTransactionStore(database).load()).transactions["int_applied"]
    assert stored.active_restore == undo


async def test_a_change_the_last_version_made_long_ago_is_kept(database: SQLiteDatabase) -> None:
    await fill(database, GOLDEN)
    coordinator = _desk_after(database, "int_applied", minutes=60)
    await coordinator.begin_again()
    assert (await coordinator.stop(), await coordinator.undo("int_applied")) == ([], None)
    kept = await coordinator.get_transaction("int_applied")
    assert kept is not None and kept.state == "kept"


def _cut_short(state: str) -> InterventionTransaction:
    """What the last version left behind if it died while it was in this state. It never did
    in ``authorized`` and ``partial``, because it went on from there in the same write."""

    [row] = [row for row in GOLDEN["intervention_transactions"] if row["lifecycle_state"] == "restored"]
    stored = json.loads(row["aggregate_json"])
    states = [move["to_state"] for move in stored["transitions"]]
    here = states.index(state)

    def by_then(first: str, known: list[Any]) -> list[Any]:
        return known if here >= states.index(first) else []

    receipts, undos = stored["receipts"], by_then("restoring", stored["restore_history"])
    answers = {"partial": 2, "restoring": 2, "restore_failed": 3}
    return InterventionTransaction.model_validate(
        stored
        | {
            "state": state,
            "transitions": stored["transitions"][: here + 1],
            "updated_at_unix_ms": stored["transitions"][here]["at_unix_ms"],
            "authorizations": by_then("authorized", stored["authorizations"]),
            "dispatch_history": by_then("applying", stored["dispatch_history"])[: 1 + len(undos)],
            "receipts": receipts[: answers.get(state, 0)],
            "restore_history": undos,
            "active_restore": undos[0] if undos else None,
            "consent_evidence_receipt_ids": [],
        }
    )


@pytest.mark.parametrize(
    ("left_in", "becomes", "takes_back"),
    [
        ("proposed", "abandoned", None),
        ("delivered", "abandoned", None),
        ("authorized", "failed", None),
        ("applying", "restoring", ["file", "docs"]),
        ("partial", "restoring", ["docs"]),
        ("restoring", "restoring", ["docs"]),
        ("restore_failed", "restore_failed", ["docs"]),
    ],
)
async def test_whatever_the_last_version_left_open_comes_to_an_end(
    database: SQLiteDatabase, left_in: str, becomes: str, takes_back: list[str] | None
) -> None:
    store = SQLiteInterventionTransactionStore(database)
    await store.commit([_cut_short(left_in)])
    coordinator = _desk_after(database, "int_restored", minutes=1)
    await coordinator.begin_again()
    found = (await store.load()).transactions["int_restored"]
    assert found.state == becomes
    undo = found.active_restore
    assert (undo and [back.action_id for back in undo.actions]) == takes_back
    assert await coordinator.close_what_is_over() == []


async def test_whoever_tries_again_although_nothing_is_left_hears_that_it_is_gone(
    database: SQLiteDatabase,
) -> None:
    [row] = [row for row in GOLDEN["intervention_transactions"] if row["lifecycle_state"] == "restored"]
    everything = InterventionTransaction.model_validate_json(row["aggregate_json"]).receipts
    failed = _cut_short("restore_failed").model_copy(update={"receipts": everything})
    await SQLiteInterventionTransactionStore(database).commit([failed])
    coordinator = _desk_after(database, "int_restored", minutes=1)
    assert await coordinator.undo("int_restored") is None
    found = await coordinator.get_transaction("int_restored")
    assert found is not None and found.state == "restored"


async def test_a_table_may_have_grown_by_a_column(database: SQLiteDatabase) -> None:
    await fill(database, GOLDEN)
    await database.transaction(
        lambda c: c.execute(f"ALTER TABLE {TABLE} ADD COLUMN added_later TEXT DEFAULT 'x'")
    )
    store = SQLiteInterventionTransactionStore(database)
    journal = await store.load()
    assert (set(journal.transactions), journal.set_aside) == ({"int_applied", "int_restored"}, 0)
    await store.commit([journal.transactions["int_applied"].model_copy(update={"revision": 99})])
    assert (await store.load()).transactions["int_applied"].revision == 99


# -- what is believed ----------------------------------------------------------------------



def _another(column: str, value: Any) -> object:
    """Something else that could stand there."""

    if column.endswith("sha256"):
        return "0" * 64
    if isinstance(value, int):
        return value + 1
    return str(value).replace(":17", ":18", 1) if column.endswith("_json") else "something_else"


@pytest.mark.parametrize("column", GOLDEN[TABLE][0])
async def test_a_row_that_somebody_has_edited_is_set_aside_and_the_others_go_on(
    database: SQLiteDatabase, column: str
) -> None:
    await fill(database, GOLDEN)

    def edit(connection: Any) -> str:
        row, owner, value = connection.execute(
            f"SELECT rowid, intervention_id, {column} FROM {TABLE} LIMIT 1"
        ).fetchone()
        other = _another(column, value)
        assert other != value
        connection.execute(f"UPDATE {TABLE} SET {column}=? WHERE rowid=?", (other, row))
        return str(owner)

    touched = await database.transaction(edit)
    journal = await SQLiteInterventionTransactionStore(database).load()
    names = {row["intervention_id"] for row in GOLDEN[TABLE]}
    assert (set(journal.transactions), journal.set_aside) == (names - {touched}, 1)
    assert await count(database, TABLE) == 2, "nothing is thrown away"


async def test_one_damaged_row_stops_nobody_and_is_counted(
    database: SQLiteDatabase, caplog: pytest.LogCaptureFixture
) -> None:
    desk = await desk_on(database, "docs")
    await desk.say(await desk.agree(), docs="made")
    await desk.show(desk.propose("int_2", "docs"))
    damage = "UPDATE intervention_transactions SET aggregate_json=? WHERE intervention_id='int_2'"
    await database.transaction(lambda c: c.execute(damage, ('{"headline": "my own words"}',)))
    assert await desk.restart() == []
    assert desk.coordinator.set_aside == 1
    assert "my own words" not in caplog.text
    assert await desk.undo() is not None
    await desk.show(desk.propose("int_3", "docs"))
    assert await desk.coordinator.get_transaction("int_2") is None
    assert await count(database, "intervention_transactions") == 3


def _a_byte(column: str) -> str:
    """SQL that makes the second byte of a text one that no text has."""

    return (
        f"CAST(CAST(substr({column}, 1, 1) AS BLOB) || x'ff' "
        f"|| CAST(substr({column}, 3) AS BLOB) AS TEXT)"
    )


@pytest.mark.parametrize("column", ["aggregate_json", "aggregate_sha256", "lifecycle_state"])
async def test_one_damaged_byte_stops_nobody_either(database: SQLiteDatabase, column: str) -> None:
    """SQLite hands no text over that is none, nor anything that is read beside it."""

    await fill(database, GOLDEN)
    await database.transaction(
        lambda c: c.execute(
            f"UPDATE intervention_transactions SET {column}={_a_byte(column)} "
            "WHERE intervention_id='int_applied'"
        )
    )
    journal = await SQLiteInterventionTransactionStore(database).load()
    assert (set(journal.transactions), journal.set_aside) == ({"int_restored"}, 1)


@pytest.mark.parametrize(
    "missing",
    [
        ("revision",), ("state",), ("receipts",), ("consent_evidence_receipt_ids",),
        ("receipts", 0, "attempt"), ("receipts", 0, "receipt_id"), ("authorizations", 0, "state"),
        ("authorizations", 0, "consumed_at_unix_ms"), ("restore_history", 0, "restore_id"),
        ("transitions", 1, "reason"), ("dispatch_history",), ("transitions",),
    ],
    ids=str,
)
async def test_a_record_that_lacks_what_every_version_has_written_is_set_aside(
    database: SQLiteDatabase, missing: tuple[str | int, ...]
) -> None:
    """Most of these have a default, so the record would pass for a good one. Its digest was
    made anew, so somebody has altered it on purpose."""

    await fill(database, GOLDEN)

    def alter(connection: Any) -> None:
        [text] = connection.execute(
            "SELECT aggregate_json FROM intervention_transactions WHERE intervention_id='int_restored'"
        ).fetchone()
        record = json.loads(text)
        *way, last = missing
        part = record
        for step in way:
            part = part[step]
        del part[last]
        altered = _canonical_json(record)
        connection.execute(
            "UPDATE intervention_transactions SET aggregate_json=?, aggregate_sha256=? "
            "WHERE intervention_id='int_restored'",
            (altered, _sha256(altered)),
        )

    await database.transaction(alter)
    journal = await SQLiteInterventionTransactionStore(database).load()
    assert (set(journal.transactions), journal.set_aside) == ({"int_applied"}, 1)


# -- what is written --------------------------------------------------------------------------


async def test_only_what_changed_is_written(database: SQLiteDatabase) -> None:
    desk = await desk_on(database, "docs")
    for name in ("int_2", "int_3"):
        await desk.show(desk.propose(name, "docs"))
    command = await desk.agree()
    async with Heard(database) as lines:
        await desk.say(command, docs="made")
    assert any("int_1" in line for line in lines)
    assert not any("int_2" in line or "int_3" in line for line in lines)


async def test_what_a_coordinator_wrote_another_one_reads(database: SQLiteDatabase) -> None:
    desk = await desk_on(database, "docs", "file")
    command = await desk.agree()
    answer = await desk.say(command, docs="made", file="failed")
    assert answer.undo is not None
    await desk.hand_out(answer.undo)
    await desk.say(answer.undo, docs="left")
    before = await desk.transaction()
    await desk.restart()
    assert await desk.transaction() == before
    assert before.receipts[-1].disposition == "left"


async def test_all_of_a_write_or_nothing_of_it(database: SQLiteDatabase) -> None:
    desk = await desk_on(database, "docs")
    await desk.say(await desk.agree(), docs="made")
    store = SQLiteInterventionTransactionStore(database)
    before = await store.load()
    good = before.transactions["int_1"].model_copy(deep=True, update={"revision": 99})
    # SQLite does not take it, because nothing was changed fewer times than never.
    wrong = good.model_copy(update={"intervention_id": "int_2", "revision": -1})
    with pytest.raises(StorageError):
        await store.commit([good, wrong], ["int_1"])
    assert await store.load() == before


async def test_one_change_is_one_row(database: SQLiteDatabase) -> None:
    """Whatever was agreed to, done and answered before."""

    desk = await desk_on(database, "docs", "file")
    await desk.say(await desk.agree(), docs="made", file="made")
    undo = await desk.undo()
    assert undo is not None

    async def rows() -> int:
        return await database.read(lambda connection: int(connection.total_changes))

    before = await rows()
    async with Heard(database) as lines:
        await desk.say(undo, docs="undone")
    assert await rows() - before == 1
    assert [line for line in lines if "intervention_" in line and TABLE not in line] == []


async def test_what_is_forgotten_is_gone(database: SQLiteDatabase) -> None:
    await fill(database, GOLDEN)
    store = SQLiteInterventionTransactionStore(database)
    await store.commit([], ["int_restored"])
    assert set((await store.load()).transactions) == {"int_applied"}
    await store.commit([], ["int_applied", "never_heard_of"])
    assert await count(database, TABLE) == 0


async def test_what_has_changed_and_is_forgotten_at_once_is_gone(database: SQLiteDatabase) -> None:
    """In every store, because the coordinator does not look which one it has."""

    await fill(database, GOLDEN)
    on_disk = SQLiteInterventionTransactionStore(database)
    known = (await on_disk.load()).transactions["int_applied"]
    for store in (on_disk, InMemoryInterventionTransactionStore()):
        await store.commit([known], ["int_applied"])
        assert "int_applied" not in (await store.load()).transactions


async def test_what_precedes_an_act_outside_survives_a_power_cut(database: SQLiteDatabase) -> None:
    def settings(connection: Any) -> tuple[int, int]:
        ask = connection.execute
        return ask("PRAGMA synchronous").fetchone()[0], ask("PRAGMA fullfsync").fetchone()[0]

    full, extra = (2, 0), (3, 1)
    assert await database.transaction(settings) == full
    assert await database.transaction(settings, firm=True) == extra
    assert await database.read(settings) == full

    def fails(_: Any) -> None:
        raise RuntimeError("no")

    with pytest.raises(RuntimeError):
        await database.transaction(fails, firm=True)
    assert await database.read(settings) == full

    desk = await desk_on(database, "docs")
    async with Heard(database) as lines:
        await desk.press("docs")
    said = [line for line in lines if line.startswith(("PRAGMA", "BEGIN", "COMMIT"))]
    assert said == [
        "PRAGMA synchronous=EXTRA", "PRAGMA fullfsync=ON", "BEGIN IMMEDIATE", "COMMIT",
        "PRAGMA synchronous=FULL", "PRAGMA fullfsync=OFF",
    ]


# -- erasing -------------------------------------------------------------------------------------


async def _whole_house(database: SQLiteDatabase, tmp_path: Path) -> tuple[Desk, StorageMaintenance]:
    """Coordinator, consent and storage, joined as the daemon joins them."""

    desk = Desk("docs")
    desk.shelf = SQLiteKeyValueStore(database, clock=desk.clock)  # type: ignore[assignment]
    desk.ladder = desk.next_ladder()
    desk.store = SQLiteInterventionTransactionStore(database)  # type: ignore[assignment]
    desk.coordinator = desk._coordinator()
    maintenance = StorageMaintenance(
        database,
        storage_root=tmp_path / "data",
        clock=desk.clock,
        retention_days={"interventions": 3},
    )
    maintenance.when_erased("consent", desk.ladder.forget)
    maintenance.while_erased("interventions", desk.coordinator.forget)
    await desk.show(desk.manifest)
    return desk, maintenance


def _session_file(folder: Path) -> Path:
    """One of those that go with everything else."""

    session = folder / "sessions" / "session_one.json"
    session.parent.mkdir(parents=True, exist_ok=True)
    session.write_text("{}")
    return session


async def test_what_is_erased_does_not_come_back(database: SQLiteDatabase, tmp_path: Path) -> None:
    desk, maintenance = await _whole_house(database, tmp_path)
    await desk.say(await desk.agree(), docs="made")
    await desk.ladder.switch("search_error", on=False)
    erased = await maintenance.erase(("all",))
    assert (erased.counts["interventions"], erased.counts["consent"]) == (1, 1)
    assert erased.may_stay == ()

    assert await desk.coordinator.get_transaction("int_1") is None
    assert set((await desk.ladder.kinds()).values()) == {True}
    # Whoever writes next writes only what is new.
    desk.name, desk.manifest = "int_2", desk.propose("int_2", "docs")
    await desk.show(desk.manifest)
    await desk.ladder.switch("open_url", on=False)
    assert set((await desk.store.load()).transactions) == {"int_2"}
    [stored] = await database.read(lambda c: c.execute("SELECT value_json FROM key_values").fetchall())
    assert "search_error" not in str(stored[0])


@pytest.mark.parametrize("damage", ["'{}'", _a_byte("value_json")], ids=["altered", "no text"])
async def test_damaged_consent_holds_up_nothing_but_new_changes(
    database: SQLiteDatabase, tmp_path: Path, damage: str
) -> None:
    desk, _ = await _whole_house(database, tmp_path)
    await desk.say(await desk.agree(), docs="made")
    await desk.ladder.withdraw("search_error")
    await database.transaction(lambda c: c.execute(f"UPDATE key_values SET value_json={damage}"))
    desk.ladder = desk.next_ladder()
    await desk.restart()
    desk.wait(5 * MINUTE_MS)
    [closed] = await desk.coordinator.close_what_is_over()
    assert closed.state == "kept"
    assert desk.propose("int_2", "docs").action_count == 0, "nobody knows what was switched off"


async def test_a_damaged_page_holds_up_no_more_than_a_damaged_row(
    database: SQLiteDatabase, tmp_path: Path
) -> None:
    """SQLite cannot even look for the consent any more. That is damage, and no reason to stand
    still for ever."""

    desk, _ = await _whole_house(database, tmp_path)
    await desk.say(await desk.agree(), docs="made")
    await desk.ladder.switch("search_error", on=False)

    def damage(connection: Any) -> None:
        [page] = connection.execute(
            "SELECT rootpage FROM sqlite_master WHERE name='key_values'"
        ).fetchone()
        [size] = connection.execute("PRAGMA page_size").fetchone()
        connection.execute("PRAGMA cache_size=0")
        with database.path.open("r+b") as file:
            file.seek((page - 1) * size)
            file.write(b"\xff" * size)

    await database.read(damage)
    assert database.last_error is None
    desk.ladder = desk.next_ladder()
    assert set((await desk.ladder.kinds()).values()) == {False}
    assert database.last_error, "whoever looks after the storage hears of it"
    await desk.restart()
    desk.wait(5 * MINUTE_MS)
    [closed] = await desk.coordinator.close_what_is_over()
    assert closed.state == "kept"
    with pytest.raises(StorageError):
        await desk.ladder.switch("search_error", on=True)


@pytest.mark.parametrize("lost", ["erased", "damaged"])
async def test_a_withdrawal_counts_although_the_earlier_ones_are_not_known_any_more(
    database: SQLiteDatabase, tmp_path: Path, lost: str
) -> None:
    """The page was agreed to under revision 2. Then the numbers are lost, and the next one
    must not be the first again."""

    desk, maintenance = await _whole_house(database, tmp_path)
    await desk.ladder.switch("search_error", on=False)
    await desk.ladder.switch("search_error", on=True)
    command = await desk.agree()
    assert command.authorization.consent_revision == 2
    await desk.say(command, docs="made")
    if lost == "erased":
        await maintenance.erase(("consent",))
    else:
        await database.transaction(lambda c: c.execute("UPDATE key_values SET value_json='{}'"))
    desk.ladder = desk.next_ladder()
    assert await desk.restart() == [], "forgotten consent is not withdrawn consent"
    await desk.ladder.withdraw()
    [taken] = await desk.coordinator.close_what_is_over()
    assert taken.state == "restoring"


async def test_what_is_damaged_can_still_be_taken_along(
    database: SQLiteDatabase, tmp_path: Path
) -> None:
    """What is kept about somebody is theirs, whether Cortex can read it or not."""

    desk, _ = await _whole_house(database, tmp_path)
    await database.transaction(
        lambda c: c.execute("UPDATE intervention_transactions SET aggregate_json=?", ('{"half',))
    )
    copy = WholeCopy(
        database, storage_root=tmp_path / "data", settings_root=tmp_path, clock=desk.clock
    )
    kept = json.loads((await copy.make()).read_text("utf-8"))["database"]
    [row] = kept["intervention_transactions"]["rows"]
    assert (row["intervention_id"], row["aggregate_json"]) == ("int_1", '{"half')


async def test_an_accepted_change_is_no_reason_not_to_erase(
    database: SQLiteDatabase, tmp_path: Path
) -> None:
    desk, maintenance = await _whole_house(database, tmp_path)
    await desk.say(await desk.agree(), docs="made")
    assert await desk.state() == "applied"
    assert (await maintenance.erase(("interventions",))).may_stay == ()
    assert await count(database, "intervention_transactions") == 0


async def test_what_came_after_a_moment_stays_and_can_be_undone_when_what_was_before_is_erased(
    database: SQLiteDatabase, tmp_path: Path
) -> None:
    """Somebody had everything erased on another of their Macs, and this one hears of it late."""

    desk, maintenance = await _whole_house(database, tmp_path)
    await desk.ladder.switch("search_error", on=False)
    await desk.say(await desk.agree(), docs="made")
    for name in ("day:2026-12-01", GOALS, DIGESTS, SAID, "suggestions_by_rule"):
        await desk.shelf.set_json(name, {})
    desk.wait(60 * MINUTE_MS)
    moment = desk.clock.unix_ms()
    desk.wait(MINUTE_MS)
    desk.name, desk.manifest = "int_2", desk.propose("int_2", "docs")
    await desk.show(desk.manifest)
    await desk.say(await desk.agree(), docs="made")

    files = {name: tmp_path / "data" / name for name in (
        "sessions/session_older.json", "sessions/session_later.json", "exports/cortex-copy-later.json",
    )}
    for name, file in files.items():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("{}")
        written = moment + (-1_000 if "older" in name else 1_000)
        os.utime(file, times=(written / 1_000, written / 1_000))

    await maintenance.erase_between(0, moment)
    assert set((await desk.store.load()).transactions) == {"int_2"}
    left = await desk.shelf.keys()  # type: ignore[attr-defined]
    assert left == [CONSENT, "day:2026-12-01", DIGESTS, GOALS, SAID], "each of them has an owner who sees to it"
    assert not (await desk.ladder.kinds())["search_error"], "nobody allows it from elsewhere"
    there = {name for name, file in files.items() if file.exists()}
    assert there == {"sessions/session_later.json"}, "in every copy there is something older"
    assert await desk.undo() is not None


async def test_of_one_day_goes_what_was_offered_on_it_and_every_file_that_may_be_about_it(
    database: SQLiteDatabase, tmp_path: Path
) -> None:
    """While something from another day is just being made, and is to be taken back as well."""

    day = 24 * 60 * MINUTE_MS
    desk, maintenance = await _whole_house(database, tmp_path)
    began, command = desk.clock.unix_ms(), None
    for number in (1, 2, 3):
        if number > 1:
            desk.name, desk.manifest = f"int_{number}", desk.propose(f"int_{number}", "docs")
            await desk.show(desk.manifest)
        command = await desk.agree()
        if number < 3:
            await desk.say(command, docs="made")
            await desk.undo()
            desk.wait(day)
    dates = [day_of(began + number * day, this_mac()) for number in range(3)]
    first, until = (at_hour(date, NIGHT_ENDS, this_mac()) for date in dates[1:])
    files = {
        **{f"policy_log/{date}.jsonl": 9 for date in dates},
        **{f"{name} {n}.json": n for n in range(3) for name in (
            "exports/cortex-copy", "calibration/profiles/profile", "sessions/session_about",
        )},
    }  # fmt: skip
    for name, written in files.items():
        file = tmp_path / "data" / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("{}")
        os.utime(file, times=2 * ((began + written * day + MINUTE_MS) / 1000,))

    erased = await maintenance.erase_between(first, until)
    assert (erased.may_stay, erased.vacuumed) == (("One tab in Chrome may stay open.",), True)
    assert erased.counts == {"projection_files": 5}
    assert set((await desk.store.load()).transactions) == {"int_1", "int_3"}
    assert {name for name in files if not (tmp_path / "data" / name).exists()} == {
        f"policy_log/{dates[1]}.jsonl",
        # Nobody can take a day out of these, and it may stand in whatever was written since.
        "exports/cortex-copy 1.json", "exports/cortex-copy 2.json",
        "calibration/profiles/profile 1.json", "calibration/profiles/profile 2.json",
    }, "sessions have an owner who sees to it"
    assert command is not None and (await desk.say(command, docs="made")).verdict != "unknown"


async def test_nothing_is_erased_in_the_seconds_in_which_something_is_being_made(
    database: SQLiteDatabase, tmp_path: Path
) -> None:
    desk, maintenance = await _whole_house(database, tmp_path)
    await desk.ladder.switch("search_error", on=False)
    command = await desk.agree()
    with pytest.raises(ActiveInterventionDataError):
        await maintenance.erase(("all",))
    with pytest.raises(ActiveInterventionDataError):
        await maintenance.erase_between(0, desk.clock.unix_ms() + 1)
    # A refusal takes nothing from anybody.
    assert await desk.state() == "applying"
    assert (await desk.ladder.kinds())["search_error"] is False
    desk.wait(command.authorization.ttl_ms)
    assert (await maintenance.erase(("all",))).may_stay == ("One tab in the browser may stay open.",)
    assert (await desk.say(command, docs="made")).verdict == "unknown"


async def test_a_permission_from_the_future_does_not_stand_in_the_way(
    database: SQLiteDatabase, tmp_path: Path
) -> None:
    """The clock was set back since, so by its date it would be good for another hour."""

    desk, maintenance = await _whole_house(database, tmp_path)
    await desk.agree()
    desk.clock.jump_wall(-60 * MINUTE_MS)
    erased = await maintenance.erase(("interventions",))
    assert erased.may_stay == ("One tab in the browser may stay open.",)


async def test_what_the_last_process_left_does_not_stand_in_the_way(
    database: SQLiteDatabase, tmp_path: Path
) -> None:
    """Whether it can be read or not. Nobody can act on that permission any more."""

    desk, maintenance = await _whole_house(database, tmp_path)
    await desk.agree()
    await database.transaction(
        lambda c: c.execute("UPDATE intervention_transactions SET aggregate_json='{}'")
    )
    desk.wait(MINUTE_MS)
    await desk.restart()
    maintenance.while_erased("interventions", desk.coordinator.forget)
    assert (await maintenance.erase(("interventions",))).counts["interventions"] == 1


async def test_an_undo_that_waits_is_given_up_and_the_person_hears_what_may_stay(
    database: SQLiteDatabase, tmp_path: Path
) -> None:
    desk, maintenance = await _whole_house(database, tmp_path)
    await desk.say(await desk.agree(), docs="made")
    undo = await desk.undo()
    assert undo is not None
    assert (await maintenance.erase(("all",))).may_stay == ("One tab in Chrome may stay open.",)
    assert await count(database, "intervention_transactions") == 0
    assert (await desk.ask(BROWSER, just_connected=True)).undos == ()
    assert (await desk.say(undo, docs="undone")).verdict == "unknown"


async def test_what_could_not_be_taken_back_does_not_stand_in_the_way(
    database: SQLiteDatabase, tmp_path: Path
) -> None:
    """The person knows that it is still there, and may want the rest gone all the same."""

    desk, maintenance = await _whole_house(database, tmp_path)
    await desk.say(await desk.agree(), docs="made")
    undo = await desk.undo()
    assert undo is not None
    await desk.say(undo, docs="stuck")
    assert (await maintenance.erase(("interventions",))).may_stay == ("One tab in Chrome may stay open.",)
    assert await count(database, "intervention_transactions") == 0


async def test_what_was_erased_does_not_come_back_with_the_power(
    database: SQLiteDatabase, tmp_path: Path
) -> None:
    desk, maintenance = await _whole_house(database, tmp_path)
    await desk.coordinator.abandon("int_1", "no")
    async with Heard(database) as lines:
        await maintenance.erase(("interventions",))
    erased = next(at for at, line in enumerate(lines) if line.startswith("DELETE FROM intervention"))
    assert "PRAGMA fullfsync=ON" in lines[:erased]
    assert "PRAGMA fullfsync=OFF" not in lines[: lines.index("COMMIT", erased)]


@pytest.mark.parametrize("step", ["maintenance", "transaction"])
async def test_what_goes_wrong_after_the_rows_are_gone_is_told_and_brings_nothing_back(
    database: SQLiteDatabase, tmp_path: Path, step: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The person has to hear what may stay outside, whatever became of the file of the database
    or of the note which other files are to go."""

    desk, maintenance = await _whole_house(database, tmp_path)
    session = _session_file(tmp_path / "data")
    await desk.ladder.switch("search_error", on=False)
    await desk.ladder.apply_remote_revocation("highlight_tab", "a name")
    await desk.say(await desk.agree(), docs="made")
    assert await desk.undo() is not None
    transaction, answered = database.transaction, []

    async def refuses(*_: object, **__: object) -> None:
        # Nobody has to wait while the file is written anew.
        answered.append(await asyncio.wait_for(desk.ladder.kinds(), 5))
        raise StorageCapacityError("the disk is full")

    async def only_the_first(*args: Any, **kwargs: Any) -> Any:
        monkeypatch.setattr(database, "transaction", refuses)
        return await transaction(*args, **kwargs)

    monkeypatch.setattr(database, step, refuses if step == "maintenance" else only_the_first)
    erased = await maintenance.erase(("all",))
    monkeypatch.undo()
    assert (erased.vacuumed, erased.may_stay) == (
        step == "transaction", ("One tab in Chrome may stay open.",)
    )  # fmt: skip
    [kinds] = answered
    assert set(kinds.values()) == {True}
    assert not session.exists()
    await maintenance.finish_erasing()

    assert await desk.coordinator.get_transaction("int_1") is None
    await desk.ladder.switch("open_url", on=False)
    [stored] = await database.read(lambda c: c.execute("SELECT value_json FROM key_values").fetchall())
    assert "search_error" not in stored[0] and "a name" not in stored[0]
    # Whoever tries again has the file written anew, although there is not much left to erase.
    assert (await maintenance.erase(("interventions",))).vacuumed


@pytest.mark.parametrize(("step", "call"), [("transaction", 1), ("transaction", 2), ("maintenance", 1)])
async def test_whoever_stops_waiting_for_the_erase_brings_nothing_back(
    database: SQLiteDatabase, tmp_path: Path, step: str, call: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cut off while the rows go, and in each step after that. A write that has begun is seen
    through, so they are gone, but nobody hears of it."""

    desk, maintenance = await _whole_house(database, tmp_path)
    session = _session_file(tmp_path / "data")
    await desk.ladder.switch("search_error", on=False)
    real, calls = getattr(database, step), []

    async def cut(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        if len(calls) == call:
            erase.cancel()
        return await real(*args, **kwargs)

    monkeypatch.setattr(database, step, cut)
    erase = asyncio.ensure_future(maintenance.erase(("all",)))
    with pytest.raises(asyncio.CancelledError):
        await erase
    monkeypatch.undo()
    await maintenance.finish_erasing()  # As the next start does.
    assert await count(database, "key_values") == 0
    assert not session.exists()
    assert await desk.coordinator.get_transaction("int_1") is None
    await desk.ladder.switch("highlight_tab", on=False)
    after = await desk.next_ladder().kinds()
    assert {kind for kind, allowed in after.items() if not allowed} == {"highlight_tab"}


@pytest.mark.parametrize("after_an_error", [False, True])
async def test_erasing_and_agreeing_do_not_wait_for_each_other_for_ever(
    database: SQLiteDatabase, tmp_path: Path, after_an_error: bool
) -> None:
    """Both need the coordinator and then the ladder. After an error the press reads the
    disk while it has only the first of the two."""

    desk, maintenance = await _whole_house(database, tmp_path)
    for turns in range(10):
        desk.name = f"race_{turns}"
        desk.manifest = desk.propose(desk.name, "docs")
        await desk.show(desk.manifest)
        if after_an_error:
            with pytest.raises(KeyError):
                await desk.coordinator.mark_delivered("nobody knows it")
        press = asyncio.ensure_future(desk.press("docs"))
        for _ in range(turns):
            await asyncio.sleep(0)
        erase = maintenance.erase(("interventions", "consent"))
        [command, erased] = await asyncio.wait_for(
            asyncio.gather(press, erase, return_exceptions=True), 5
        )
        # Whoever was first, the disk and the memory say the same.
        stored = (await desk.store.load()).transactions.get(desk.name)
        assert await desk.coordinator.get_transaction(desk.name) == stored
        if stored is None:
            assert isinstance(command, AuthorizationDenied)
            assert command.reason_code == "unknown_intervention"
        else:
            assert isinstance(erased, ActiveInterventionDataError)
            await desk.hand_out(command)
            await desk.say(command, docs="failed")


@pytest.mark.parametrize("state", State)
async def test_what_may_be_swept_and_what_stands_in_the_way(
    database: SQLiteDatabase, tmp_path: Path, state: State
) -> None:
    _, maintenance = await _whole_house(database, tmp_path)
    [row] = [{**row} for row in GOLDEN["intervention_transactions"][:1]]
    long_ago = {"lifecycle_state": state.value, "updated_at_unix_ms": row["created_at_unix_ms"]}
    await maintenance.erase(("interventions",))
    await fill(database, {"intervention_transactions": [row | long_ago]})
    await maintenance.enforce_retention()
    swept = state in CLOSED or state is State.RESTORE_FAILED
    assert await count(database, "intervention_transactions") == (not swept)
    await maintenance.erase(("interventions",))
    assert await count(database, "intervention_transactions") == 0


async def test_closed_transactions_go_after_their_time_from_the_disk_and_from_memory(
    database: SQLiteDatabase, tmp_path: Path
) -> None:
    desk, maintenance = await _whole_house(database, tmp_path)
    await desk.say(await desk.agree(), docs="made")
    await desk.show(desk.propose("int_open", "docs"))
    await desk.coordinator.put_away("int_1")
    desk.wait(3 * 86_400_000 - 1)
    assert (await maintenance.enforce_retention())["interventions"] == 0
    desk.wait(1)
    assert (await maintenance.enforce_retention())["interventions"] == 1
    assert await desk.coordinator.get_transaction("int_1") is None
    assert await desk.coordinator.get_transaction("int_open") is not None


async def test_after_its_time_it_is_gone_from_the_file_to_the_last_byte(
    database: SQLiteDatabase, tmp_path: Path
) -> None:
    """What was agreed to and what came of it take whole pages, and the words of a search are made from
    what somebody had in front of them."""

    desk, maintenance = await _whole_house(database, tmp_path)
    file, words = tmp_path / "data" / "cortex.sqlite3", b"TypeError in split"
    for number in range(4):
        desk.name = f"int_long_{number}"
        desk.manifest = desk.propose(desk.name, "docs", "search", "file")
        await desk.show(desk.manifest)
        await desk.say(await desk.agree(), docs="made", search="made", file="made")
        await desk.coordinator.put_away(desk.name)
    assert words in file.read_bytes()
    desk.wait(3 * 86_400_000)
    assert (await maintenance.enforce_retention())["interventions"] >= 4
    assert words not in file.read_bytes()
