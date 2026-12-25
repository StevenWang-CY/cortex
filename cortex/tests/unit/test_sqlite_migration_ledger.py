"""What was applied to the database is written down in it, and compared at each start.

Also in here: what a study has drawn outlives the time after which other decisions go, and whoever
closes the file closes one that was only just being opened.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta
from importlib import resources
from pathlib import Path
from uuid import UUID

import pytest

from cortex.application.clock import FakeClock
from cortex.storage import (
    CORTEX_APPLICATION_ID,
    CURRENT_SCHEMA_VERSION,
    SQLiteDatabase,
    StorageCorruptionError,
    StorageError,
)
from cortex.storage.key_value_store import SQLiteKeyValueStore
from cortex.storage.maintenance import RESEARCH_POLICY_MODE, StorageMaintenance

# Pinned sha256 of the packaged migrations. If a test here fails because
# you edited a shipped .sql file: existing installs keep the schema those
# files produced, so (a) add a NEW migration instead of editing a shipped
# one, or (b) if the edit is genuinely cosmetic, update the pin and note
# that installs will log a compatibility warning on next start.
PINNED_MIGRATION_SHA256 = {
    1: "15fd3e3538e00780129d2fdec5b0d255107262153b64222db637ae6ff5e4f00c",
    2: "2394acb17f10b7c55953837cdc925af709bb9a0b8c7fee9c94be4a479161d6e1",
    3: "d048ebf2f2e45edd9b4a2dc0967525425e503f773de5c097eb05344add175056",
    4: "ac19b8e18cb91674d32e30198d8890de66ea1075a3c22f11ce6eebb0c06ae79d",
    5: "9eee6b65a8051e7c8fc0459a3b6f0ab8f58abc083b9e957882d730747cca358e",
    6: "137da8f6cf204febacfb29d297fec028fa95175c9b862abd5b60e8c56fc75a6d",
    7: "b425498cca152a0c6695d2451c96ce7f02c100e2a45d23aabbeaacde76890eb2",
}

_BOOT_ID = UUID("00000000-0000-0000-0000-000000000909")


def _clock(wall_unix_ms: int = 1_900_000_000_000) -> FakeClock:
    return FakeClock(wall_unix_ms=wall_unix_ms, mono_ns=7_000_000_000, _boot_id=_BOOT_ID)


def _decision_row(decision_id: str, *, occurred_at_unix_ms: int, policy_mode: str | None) -> str:
    columns = (
        "decision_id, decision_point_id, policy_name, policy_version, policy_state_sha256, "
        "selected_arm, selected_probability, eligible, available, occurred_at_unix_ms, "
        "occurred_at_mono_ns, boot_id, payload_json, payload_sha256"
    )
    values = (
        f"'{decision_id}', 'dp-{decision_id}', 'policy', 'v1', '{'a' * 64}', 'arm', 0.5, 1, 1, "
        f"{occurred_at_unix_ms}, 1, '{_BOOT_ID}', '{{}}', '{'b' * 64}'"
    )
    if policy_mode is not None:
        columns += ", policy_mode"
        values += f", '{policy_mode}'"
    return f"INSERT INTO policy_decisions({columns}) VALUES ({values})"


# -- what was applied -------------------------------------------------------


def test_packaged_migration_checksums_are_pinned(tmp_path: Path) -> None:
    database = SQLiteDatabase(tmp_path / "unused.sqlite3")
    assert set(PINNED_MIGRATION_SHA256) == set(range(1, CURRENT_SCHEMA_VERSION + 1))
    for version, expected in PINNED_MIGRATION_SHA256.items():
        name, source, sha = database._read_migration(version)
        assert sha == expected, f"{name} changed on disk; see the note above the pin table"
        raw = resources.files("cortex.storage.migrations").joinpath(name).read_bytes()
        assert hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() == expected


@pytest.mark.asyncio
async def test_checksum_mismatch_on_applied_version_is_a_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "cortex.sqlite3"
    first = SQLiteDatabase(path, clock=_clock())
    await first.start()
    await first.close()
    with sqlite3.connect(path) as connection:
        connection.execute(
            "UPDATE schema_migrations SET source_sha256=? WHERE version=?",
            ("f" * 64, CURRENT_SCHEMA_VERSION),
        )

    reopened = SQLiteDatabase(path, clock=_clock())
    with caplog.at_level(logging.WARNING, logger="cortex.storage.database"):
        await reopened.start()
    try:
        notices = [r for r in caplog.records if "compatibility" in r.getMessage()]
        assert notices, "expected a compatibility warning for the edited migration"
        assert (await reopened.health())["healthy"] is True
    finally:
        await reopened.close()


@pytest.mark.asyncio
async def test_ledger_count_mismatch_still_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / "cortex.sqlite3"
    first = SQLiteDatabase(path, clock=_clock())
    await first.start()
    await first.close()
    with sqlite3.connect(path) as connection:
        connection.execute("DELETE FROM schema_migrations WHERE version=?", (CURRENT_SCHEMA_VERSION,))

    reopened = SQLiteDatabase(path, clock=_clock())
    with pytest.raises(StorageCorruptionError, match="ledger"):
        await reopened.start()
    await reopened.close()


@pytest.mark.asyncio
async def test_upgrade_from_schema_v1_backs_up_prunes_and_ledgers(tmp_path: Path) -> None:
    path = tmp_path / "cortex.sqlite3"
    helper = SQLiteDatabase(path)
    name_v1, source_v1, sha_v1 = helper._read_migration(1)

    # Build a genuine schema-1 database the way the 0001 migration did.
    with sqlite3.connect(path, isolation_level=None) as connection:
        connection.execute(f"PRAGMA application_id={CORTEX_APPLICATION_ID}")
        for statement in SQLiteDatabase._migration_statements(source_v1):
            connection.execute(statement)
        connection.execute(
            "INSERT INTO schema_migrations(version, name, source_sha256, applied_at_unix_ms) "
            "VALUES (1, ?, ?, 1)",
            (name_v1, sha_v1),
        )
        connection.execute(_decision_row("legacy-1", occurred_at_unix_ms=5, policy_mode=None))
        connection.execute(
            "INSERT INTO policy_rewards(decision_id, reward_version, reward_value, "
            "finalized_at_unix_ms, components_json, payload_sha256) "
            "VALUES ('legacy-1', 'v1', 0.25, 6, '{}', ?)",
            ("c" * 64,),
        )
        connection.execute("PRAGMA user_version=1")
    path.chmod(0o600)

    # Three stale pre-schema backups already exist; retention keeps three.
    backup_dir = tmp_path / "migration-backups"
    backup_dir.mkdir()
    stale: list[Path] = []
    for index in range(3):
        candidate = backup_dir / f"cortex.pre-schema-1.{100 + index}.sqlite3"
        candidate.write_bytes(b"stale backup")
        os.utime(candidate, (1_000 + index, 1_000 + index))
        stale.append(candidate)

    clock = _clock()
    database = SQLiteDatabase(path, clock=clock)
    await database.start()
    try:
        version, ledger = await database.read(
            lambda connection: (
                int(connection.execute("PRAGMA user_version").fetchone()[0]),
                [
                    (int(row[0]), str(row[1]), str(row[2]))
                    for row in connection.execute(
                        "SELECT version, name, source_sha256 FROM schema_migrations ORDER BY version"
                    )
                ],
            )
        )
        assert version == CURRENT_SCHEMA_VERSION == 7
        assert ledger == [
            (1, "0001_initial.sql", PINNED_MIGRATION_SHA256[1]),
            (2, "0002.sql", PINNED_MIGRATION_SHA256[2]),
            (3, "0003.sql", PINNED_MIGRATION_SHA256[3]),
            (4, "0004.sql", PINNED_MIGRATION_SHA256[4]),
            (5, "0005.sql", PINNED_MIGRATION_SHA256[5]),
            (6, "0006.sql", PINNED_MIGRATION_SHA256[6]),
            (7, "0007.sql", PINNED_MIGRATION_SHA256[7]),
        ]
        mode, reward = await database.read(
            lambda connection: (
                str(
                    connection.execute(
                        "SELECT policy_mode FROM policy_decisions WHERE decision_id='legacy-1'"
                    ).fetchone()[0]
                ),
                float(
                    connection.execute(
                        "SELECT reward_value FROM policy_rewards WHERE decision_id='legacy-1'"
                    ).fetchone()[0]
                ),
            )
        )
        assert mode == "legacy_diagnostic"
        assert reward == 0.25
    finally:
        await database.close()

    backups = sorted(backup_dir.glob("cortex.pre-schema-*.sqlite3"))
    assert len(backups) == 3, backups
    assert not stale[0].exists(), "oldest stale backup must be pruned"
    fresh = [b for b in backups if b.name == f"cortex.pre-schema-1.{clock.unix_ms()}.sqlite3"]
    assert len(fresh) == 1, backups
    assert fresh[0].stat().st_mode & 0o777 == 0o600
    with sqlite3.connect(fresh[0]) as backup:
        assert backup.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert int(backup.execute("PRAGMA user_version").fetchone()[0]) == 1
        assert backup.execute("SELECT COUNT(*) FROM policy_rewards").fetchone()[0] == 1

    # And the upgraded database re-opens cleanly (ledger verified).
    again = SQLiteDatabase(path, clock=clock)
    await again.start()
    await again.close()


def _of_version_0_6(path: Path, fill: Callable[[sqlite3.Connection], object]) -> None:
    """A database as version 0.6 left it."""

    helper = SQLiteDatabase(path)
    with sqlite3.connect(path, isolation_level=None) as connection:
        connection.execute(f"PRAGMA application_id={CORTEX_APPLICATION_ID}")
        for version in (1, 2):
            name, source, sha = helper._read_migration(version)
            for statement in SQLiteDatabase._migration_statements(source):
                connection.execute(statement)
            connection.execute(
                "INSERT INTO schema_migrations(version, name, source_sha256, applied_at_unix_ms) "
                "VALUES (?, ?, ?, 1)",
                (version, name, sha),
            )
        fill(connection)
        connection.execute("PRAGMA user_version=2")
    path.chmod(0o600)


async def _rows_after_the_update(path: Path, *questions: str) -> list[list[tuple[object, ...]]]:
    database = SQLiteDatabase(path, clock=_clock())
    try:
        return [
            await database.read(lambda c, ask=ask: [tuple(row) for row in c.execute(ask)])
            for ask in questions
        ]
    finally:
        await database.close()


async def test_what_the_camera_had_measured_of_somebody_goes_with_the_update(tmp_path: Path) -> None:
    """Versions up to 0.6 kept how somebody blinks and holds their head."""

    def fill(connection: sqlite3.Connection) -> None:
        connection.execute(
            "INSERT INTO calibration_profiles(profile_id, profile_sha256, provenance, "
            "approved_at_unix_ms, created_at_unix_ms, profile_json) "
            "VALUES ('one', ?, 'measured', 1, 1, '{}')",
            ("a" * 64,),
        )
        connection.execute(
            "INSERT INTO active_calibration(singleton, profile_id, profile_sha256, "
            "activated_at_unix_ms) VALUES (1, 'one', ?, 1)",
            ("a" * 64,),
        )

    _of_version_0_6(tmp_path / "cortex.sqlite3", fill)
    [rows] = await _rows_after_the_update(
        tmp_path / "cortex.sqlite3", "SELECT name FROM sqlite_master WHERE type='table'"
    )
    tables = {name for (name,) in rows}
    assert not tables & {"calibration_profiles", "active_calibration", "analytics_events"}
    assert {"intervention_transactions", "session_aggregates"} <= tables


async def test_an_update_keeps_every_suggestion_and_what_was_switched_off_and_nothing_else(
    tmp_path: Path,
) -> None:
    """The record of a suggestion says everything. What stood beside it only repeated that, and
    what older versions had learned nobody reads any more."""

    tables = json.loads(
        (Path(__file__).parents[1] / "fixtures" / "transactions_0_6_0.json").read_text("utf-8")
    )["tables"]
    learned = [
        ("cortex", "consent_ladder_state", "json"), ("cortex", "bandit_weights", "json"),
        ("cortex", "tab_relevance:x", "json"), ("cortex", "daily_baseline:1", "json"),
        ("cortex", "visits", "integer"), ("cortex", "suggestions_by_rule", "json"),
        ("cortex", "day:2026-12-24", "json"), ("lasting", "settings", "json"),
    ]  # fmt: skip

    def fill(connection: sqlite3.Connection) -> None:
        for table, rows in tables.items():
            for row in rows:
                places = ",".join("?" for _ in row)
                connection.execute(
                    f"INSERT INTO {table}({','.join(row)}) VALUES ({places})", tuple(row.values())
                )
        connection.executemany(
            "INSERT INTO key_values(namespace, key, value_kind, value_json, value_sha256, "
            "updated_at_unix_ms) VALUES (?, ?, ?, '{}', hex(zeroblob(32)), 1)",
            learned,
        )

    _of_version_0_6(tmp_path / "cortex.sqlite3", fill)
    found, suggestions, kept = await _rows_after_the_update(
        tmp_path / "cortex.sqlite3",
        "SELECT name FROM sqlite_master WHERE type='table' AND name GLOB 'intervention_*'",
        "SELECT * FROM intervention_transactions ORDER BY intervention_id",
        "SELECT namespace, key FROM key_values ORDER BY namespace, key",
    )
    assert found == [("intervention_transactions",)]
    before = sorted(tables["intervention_transactions"], key=lambda row: str(row["intervention_id"]))
    assert suggestions == [tuple(row.values()) for row in before]
    assert kept == [
        ("cortex", "consent_ladder_state"), ("cortex", "day:2026-12-24"),
        ("cortex", "suggestions_by_rule"), ("lasting", "settings"),
    ]  # fmt: skip


# -- what a study has drawn -------------------------------------------------


@pytest.mark.asyncio
async def test_a_day_goes_when_the_time_of_its_sessions_is_over(tmp_path: Path) -> None:
    now = 1_797_944_400_000
    clock = _clock(wall_unix_ms=now)
    database = SQLiteDatabase(tmp_path / "cortex.sqlite3", clock=clock)
    learned = SQLiteKeyValueStore(database, clock=clock)
    today = datetime.fromtimestamp(now / 1000).date()
    for ago in (0, 7, 91, 92, 93, 200):
        # As long as a full one, which takes more than one page of the file.
        day = {"ago": ago, "name": f"it was {ago} days ago", "stays": [now] * 700}
        await learned.set_json(f"day:{(today - timedelta(days=ago)).isoformat()}", day)
    await learned.set_json("goals", {"goals": []})
    maintenance = StorageMaintenance(
        database, storage_root=tmp_path, clock=clock, retention_days={"sessions": 92}
    )
    done: list[str] = []

    async def stumbles() -> None:
        done.append("the first")
        raise OSError("it is locked")

    async def tidies() -> None:
        done.append("the second")

    maintenance.when_old(stumbles)
    maintenance.when_old(tidies)
    assert (await maintenance.enforce_retention())["days"] == 2
    left = [await learned.get_json(name) for name in await learned.keys("day:")]
    assert sorted(day["ago"] for day in left if day) == [0, 7, 91, 92]
    inside = (tmp_path / "cortex.sqlite3").read_bytes()
    assert [ago for ago in (91, 92, 93, 200) if b"it was %d days ago" % ago in inside] == [91, 92]
    assert await learned.get_json("goals") is not None
    assert done == ["the first", "the second"], "nobody keeps the others from it"
    await database.close()


@pytest.mark.asyncio
async def test_research_randomized_decisions_survive_policy_retention(tmp_path: Path) -> None:
    clock = _clock(wall_unix_ms=200 * 86_400_000)
    database = SQLiteDatabase(tmp_path / "cortex.sqlite3", clock=clock)
    ancient = 1_000  # far older than any retention window

    def seed(connection: sqlite3.Connection) -> None:
        connection.execute(
            _decision_row("ordinary-1", occurred_at_unix_ms=ancient, policy_mode="deterministic")
        )
        connection.execute(
            _decision_row(
                "research-1", occurred_at_unix_ms=ancient, policy_mode=RESEARCH_POLICY_MODE
            )
        )
        connection.execute(
            _decision_row("legacy-1", occurred_at_unix_ms=ancient, policy_mode=None)
        )

    await database.transaction(seed)
    maintenance = StorageMaintenance(
        database,
        storage_root=tmp_path,
        clock=clock,
        retention_days={"sessions": 180, "policy": 90, "interventions": 90},
    )
    deleted = await maintenance.enforce_retention()
    assert deleted["policy"] == 2
    remaining = await database.read(
        lambda connection: sorted(
            str(row[0]) for row in connection.execute("SELECT decision_id FROM policy_decisions")
        )
    )
    assert remaining == ["research-1"]

    # An explicit user erase still removes everything.
    erased = (await maintenance.erase(("policy",))).counts
    assert erased["policy"] == 1
    await database.close()


# -- the end ----------------------------------------------------------------


async def test_an_opening_that_nobody_waits_for_any_more_is_closed_too(tmp_path: Path) -> None:
    """Somebody quits while the file is being opened, which can take a while after an update."""

    database = SQLiteDatabase(tmp_path / "cortex.sqlite3", clock=_clock())
    opening = asyncio.create_task(database.start())
    await asyncio.sleep(0)
    opening.cancel()
    await asyncio.gather(opening, return_exceptions=True)
    await database.close()
    assert database.closed and database._connection is None
    with pytest.raises(StorageError, match="closed"):
        await database.read(lambda connection: None)
