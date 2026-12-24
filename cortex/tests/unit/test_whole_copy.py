"""The copy of everything has whatever can be erased, no key, and does not stay behind."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.services.following.names import Names
from cortex.storage.database import SQLiteDatabase
from cortex.storage.key_value_store import SQLiteKeyValueStore
from cortex.storage.maintenance import StorageMaintenance
from cortex.storage.whole_copy import FOLDER, LEFT_OUT, UNCLAIMED, WHAT, WholeCopy

OF_OLDER_VERSIONS = {
    "storage": [
        "sessions/session_1.json", "sessions/session_1.jsonl", "sessions/session_1.md",
        "chronotype/model.json", "chronotype/scheduler_state.json",
        "chronotype/daily/2026-09-05.json", "handovers/2026-09-05.md",
        "calibration/active.json", "calibration/profiles/one.json",
        "calibration/demo_profiles/two.json", "baselines/default.json",
        "baselines/baseline_2026.json", "projects/thesis.yaml", "policy_log/2026-09-05.jsonl",
        "research-exports/mrt_s1_1_e1.json", "reports/policy_diagnostics_2026-09-05.md",
        "reports/causal_2026-09-05.md", "reports/legacy_policy_diagnostics_2026-09-05.md",
        "consent_overrides.json",
    ],
    "settings": [
        "goals.json", "dismissal_model.json", "quiet_mode_history.json", "feedback/one.json",
    ],
}  # fmt: skip
"""Every file besides the database in which some version has written something about somebody."""


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(wall_unix_ms=1_900_000_000_000)


@pytest.fixture
async def database(tmp_path: Path, clock: FakeClock) -> AsyncIterator[SQLiteDatabase]:
    database = SQLiteDatabase(tmp_path / "storage" / "cortex.sqlite3", clock=clock)
    await database.start()
    yield database
    await database.close()


@pytest.fixture
def copy(tmp_path: Path, database: SQLiteDatabase, clock: FakeClock) -> WholeCopy:
    return WholeCopy(
        database, storage_root=tmp_path / "storage", settings_root=tmp_path / "settings",
        clock=clock,
    )  # fmt: skip


def read(path: Path) -> Any:
    return json.loads(path.read_text("utf-8"))


async def test_the_key_of_the_digests_does_not_leave(
    database: SQLiteDatabase, copy: WholeCopy, clock: FakeClock
) -> None:
    names = Names(SQLiteKeyValueStore(database, clock=clock))
    await names.load()
    path = await copy.make()
    assert read(path)["database"]["key_values"]["rows"] == []
    assert names._to_json()["key"] not in path.read_text("utf-8")


async def test_every_table_is_in_the_copy_or_there_is_a_reason(
    database: SQLiteDatabase, copy: WholeCopy
) -> None:
    """If this fails, a table is new. Say in ``whole_copy.WHAT`` what is in it, in words for the
    person, or in ``LEFT_OUT`` why nobody would want it, or why it must not leave: a key."""

    there = await database.read(
        lambda connection: {
            name
            for (name,) in connection.execute("SELECT name FROM sqlite_schema WHERE type='table'")
            if not name.startswith("sqlite_")
        }
    )
    assert there == {*WHAT, *LEFT_OUT}
    assert not WHAT.keys() & LEFT_OUT.keys()
    assert read(await copy.make())["database"].keys() == WHAT.keys()


async def test_every_file_that_is_erased_with_everything_was_in_the_copy(
    tmp_path: Path, database: SQLiteDatabase, copy: WholeCopy, clock: FakeClock
) -> None:
    files = [tmp_path / root / name for root, names in OF_OLDER_VERSIONS.items() for name in names]
    for number, file in enumerate(files):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f'{{"kept": "word-{number}"}}', encoding="utf-8")
    text = (await copy.make()).read_text("utf-8")
    assert [n for n in range(len(files)) if f'"word-{n}"' not in text.replace("\\", "")] == []

    maintenance = StorageMaintenance(
        database, storage_root=tmp_path / "storage", settings_root=tmp_path / "settings",
        clock=clock,
    )  # fmt: skip
    await maintenance.erase(("all",))
    left = {path.name for path in tmp_path.rglob("*") if path.is_file()}
    assert left == {"cortex.sqlite3"}, "the copy goes too"


async def test_what_was_set_is_in_it_as_well(database: SQLiteDatabase, copy: WholeCopy) -> None:
    await SQLiteKeyValueStore(database).set_json("day:2026-12-24", {"stays": [[1, 2]]})
    await SQLiteKeyValueStore(database, key_prefix="lasting").set_json("settings", {"name": "Zoë 你"})
    path = await copy.make()
    rows = read(path)["database"]["key_values"]["rows"]
    assert {(row["namespace"], row["key"]): row["value_json"] for row in rows} == {
        ("cortex", "day:2026-12-24"): {"stays": [[1, 2]]},
        ("lasting", "settings"): {"name": "Zoë 你"},
    }
    assert "Zoë 你" in path.read_text("utf-8"), "a person can read it without a program"


async def test_what_nobody_knew_in_the_old_store_is_not_copied(
    tmp_path: Path, copy: WholeCopy
) -> None:
    (tmp_path / "settings").mkdir()
    (tmp_path / "settings/store.json").write_text('{"data": {"cortex:api_token": "sk-1"}}')
    (tmp_path / "settings/auth.token").write_text("sk-2")
    text = (await copy.make()).read_text("utf-8")
    assert "sk-1" not in text and "sk-2" not in text


async def test_whoever_waits_with_writing_is_asked_to_do_it_first(
    database: SQLiteDatabase, copy: WholeCopy
) -> None:
    store = SQLiteKeyValueStore(database)
    copy.first(lambda: store.set_json("day:now", {"minutes": 5}))
    [row] = read(await copy.make())["database"]["key_values"]["rows"]
    assert (row["key"], row["value_json"]) == ("day:now", {"minutes": 5})


async def test_what_is_damaged_is_taken_along_as_it_is(
    tmp_path: Path, database: SQLiteDatabase, copy: WholeCopy
) -> None:
    """What is kept about somebody is theirs, whether Cortex can read it or not."""

    await SQLiteKeyValueStore(database).set_json("half", {})
    await database.transaction(lambda c: c.execute("UPDATE key_values SET value_json='{\"half'"))
    sessions = tmp_path / "storage/sessions"
    sessions.mkdir()
    (sessions / "session_bad.json").write_bytes(b'{"title": "caf\xe9')
    (sessions / "session_nan.json").write_text('{"mean": NaN}')
    kept = read(await copy.make())
    assert kept["database"]["key_values"]["rows"][0]["value_json"] == '{"half'
    assert kept["files"]["sessions/session_bad.json"] == '{"title": "caf�'
    assert kept["files"]["sessions/session_nan.json"] == {"mean": "NaN"}


@pytest.mark.parametrize("damaged", ["estimate_fives", "key_values"])
async def test_a_table_that_cannot_be_read_costs_no_other(
    database: SQLiteDatabase, copy: WholeCopy, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    damaged: str,
) -> None:  # fmt: skip
    await SQLiteKeyValueStore(database).set_json("kept", {})
    (tmp_path / "storage/sessions").mkdir()
    (tmp_path / "storage/sessions/session_one.json").write_text("{}")
    real = database.read

    class Damaged:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self._connection = connection

        def execute(self, statement: str, *what: Any) -> sqlite3.Cursor:
            if f"FROM {damaged}" in statement:
                raise sqlite3.DatabaseError("database disk image is malformed")
            return self._connection.execute(statement, *what)

    monkeypatch.setattr(database, "read", lambda ask: real(lambda found: ask(Damaged(found))))
    kept = read(await copy.make())
    tables = kept["database"]
    assert tables[damaged] == {"what": WHAT[damaged], "damaged": True}
    assert [name for name, table in tables.items() if "rows" not in table] == [damaged]
    assert kept["files"] == {"sessions/session_one.json": {}}


async def test_half_a_character_does_no_harm(tmp_path: Path, copy: WholeCopy) -> None:
    """Browsers cut titles where they like, also in the middle of a sign."""

    (tmp_path / "settings").mkdir()
    (tmp_path / "settings/goals.json").write_text('{"title": "Party \\ud83d"}')
    assert read(await copy.make())["files"]["goals.json"] == {"title": "Party ?"}


async def test_what_a_link_leads_to_is_not_copied(tmp_path: Path, copy: WholeCopy) -> None:
    (tmp_path / "diary.json").write_text('"mine"')
    (tmp_path / "settings").mkdir()
    (tmp_path / "settings/goals.json").symlink_to(tmp_path / "diary.json")
    kept = read(await copy.make())
    assert kept["files"]["goals.json"] is None


async def test_only_whoever_runs_cortex_can_read_it_and_it_says_when_it_was_made(
    copy: WholeCopy, clock: FakeClock
) -> None:
    path = await copy.make()
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.name.startswith("cortex-copy-2030-03-1")
    kept = read(path)
    assert kept["made_at_unix_ms"] == clock.unix_ms()
    assert "There are no keys in here." in kept["about"]
    assert [file.name for file in path.parent.iterdir()] == [path.name]


async def test_if_there_is_no_room_nothing_is_left(
    tmp_path: Path, copy: WholeCopy, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(_: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("cortex.libs.utils.atomic_write.os.fsync", full)
    with pytest.raises(OSError, match="No space"):
        await copy.make()
    assert list((tmp_path / "storage" / FOLDER).iterdir()) == []


async def test_a_copy_that_nobody_fetches_goes_and_other_files_stay(
    tmp_path: Path, copy: WholeCopy
) -> None:
    forgotten, wanted = await copy.make(), await copy.make()
    folder = tmp_path / "storage" / FOLDER
    half, older = folder / f"{forgotten.name}.abc.tmp", folder / "cortex-export-1.json"
    half.write_text("{")
    older.write_text("{}")
    now = wanted.stat().st_mtime + UNCLAIMED / 2
    for path in (forgotten, half, older):
        os.utime(path, (now - UNCLAIMED - 1,) * 2)
    copy.tidy(now)
    assert set(folder.iterdir()) == {wanted, older}, "a version up to 0.6 has told where that is"
