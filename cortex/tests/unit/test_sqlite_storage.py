"""WP7 transactional SQLite, migration, maintenance, and backpressure gates."""

from __future__ import annotations

import errno
import json
import os
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.session_report import SessionReport
from cortex.services.consent.ladder import ConsentLadder
from cortex.storage import (
    CORTEX_APPLICATION_ID,
    CURRENT_SCHEMA_VERSION,
    SQLiteDatabase,
    StorageCapacityError,
    StorageCompatibilityError,
    StorageCorruptionError,
    StorageReadOnlyError,
)
from cortex.storage.key_value_store import SQLiteKeyValueStore
from cortex.storage.legacy_migrator import LegacyDataMigrator
from cortex.storage.maintenance import StorageMaintenance

_BOOT_ID = UUID("00000000-0000-0000-0000-000000000707")


def _clock() -> FakeClock:
    return FakeClock(
        wall_unix_ms=1_900_000_000_000,
        mono_ns=7_000_000_000,
        _boot_id=_BOOT_ID,
    )


def _database(root: Path, *, clock: FakeClock | None = None) -> SQLiteDatabase:
    return SQLiteDatabase(root / "cortex.sqlite3", clock=clock or _clock())


@pytest.mark.asyncio
async def test_database_enforces_rollback_journal_integrity_and_permissions(
    tmp_path: Path,
) -> None:
    database = _database(tmp_path)
    await database.start()
    health = await database.health()
    assert health["healthy"] is True
    assert health["journal_mode"] == "delete"
    assert health["synchronous"] == "full"
    assert health["foreign_keys"] is True
    assert health["schema_version"] == CURRENT_SCHEMA_VERSION
    assert database.path.stat().st_mode & 0o777 == 0o600
    assert database.path.parent.stat().st_mode & 0o777 == 0o700
    application_id = await database.read(
        lambda connection: int(connection.execute("PRAGMA application_id").fetchone()[0])
    )
    assert application_id == CORTEX_APPLICATION_ID

    await database.close()


@pytest.mark.asyncio
async def test_database_rejects_broad_or_symlinked_storage_targets(
    tmp_path: Path,
) -> None:
    broad = SQLiteDatabase(Path("/tmp") / "cortex-must-not-create.sqlite3")
    with pytest.raises(StorageCompatibilityError, match="dedicated"):
        await broad.start()
    assert not broad.path.exists()
    await broad.close()

    target = tmp_path / "target.sqlite3"
    first = SQLiteDatabase(target)
    await first.start()
    await first.close()
    target.chmod(0o644)
    link = tmp_path / "linked.sqlite3"
    link.symlink_to(target)
    linked = SQLiteDatabase(link)
    with pytest.raises(StorageCompatibilityError, match="symbolic link"):
        await linked.start()
    assert target.stat().st_mode & 0o777 == 0o644
    await linked.close()

    reopened = SQLiteDatabase(target)
    await reopened.start()
    assert target.stat().st_mode & 0o777 == 0o600
    await reopened.close()


@pytest.mark.asyncio
async def test_transaction_rolls_back_python_and_disk_full_faults(tmp_path: Path) -> None:
    database = _database(tmp_path)
    await database.start()

    def python_fault(connection: sqlite3.Connection) -> None:
        connection.execute(
            "INSERT INTO key_values(namespace, key, value_kind, value_json, "
            "value_sha256, updated_at_unix_ms) "
            "VALUES ('cortex', 'partial', 'integer', '1', ?, 1)",
            ("6b86b273ff34fce19d6b804eff5a3f5747ada4eaa22f1d49c01e52ddb7875b4b",),
        )
        raise RuntimeError("fault after write before commit")

    with pytest.raises(RuntimeError, match="before commit"):
        await database.transaction(python_fault)
    assert (
        await database.read(
            lambda connection: connection.execute(
                "SELECT COUNT(*) FROM key_values WHERE key='partial'"
            ).fetchone()[0]
        )
        == 0
    )

    def disk_full(connection: sqlite3.Connection) -> None:
        connection.execute(
            "INSERT INTO key_values(namespace, key, value_kind, value_json, "
            "value_sha256, updated_at_unix_ms) "
            "VALUES ('cortex', 'full', 'integer', '1', ?, 1)",
            ("6b86b273ff34fce19d6b804eff5a3f5747ada4eaa22f1d49c01e52ddb7875b4b",),
        )
        raise OSError(errno.ENOSPC, "synthetic disk full")

    with pytest.raises(StorageCapacityError):
        await database.transaction(disk_full)
    assert (
        await database.read(
            lambda connection: connection.execute(
                "SELECT COUNT(*) FROM key_values WHERE key='full'"
            ).fetchone()[0]
        )
        == 0
    )
    await database.close()


@pytest.mark.asyncio
async def test_future_and_corrupt_databases_fail_closed(tmp_path: Path) -> None:
    future_path = tmp_path / "future.sqlite3"
    first = SQLiteDatabase(future_path)
    await first.start()
    await first.close()
    with sqlite3.connect(future_path) as connection:
        connection.execute("PRAGMA user_version=999")
    future = SQLiteDatabase(future_path)
    with pytest.raises(StorageCompatibilityError, match="newer"):
        await future.start()
    await future.close()

    corrupt_path = tmp_path / "corrupt.sqlite3"
    corrupt_path.write_bytes(b"not a sqlite database\x00authority bytes retained")
    before = corrupt_path.read_bytes()
    corrupt = SQLiteDatabase(corrupt_path)
    with pytest.raises(StorageCorruptionError):
        await corrupt.start()
    assert corrupt_path.read_bytes() == before
    await corrupt.close()


@pytest.mark.asyncio
async def test_read_only_database_fails_startup_write_probe(tmp_path: Path) -> None:
    path = tmp_path / "readonly.sqlite3"
    first = SQLiteDatabase(path)
    await first.start()
    await first.close()
    path.chmod(0o400)
    readonly = SQLiteDatabase(path)
    try:
        with pytest.raises(StorageReadOnlyError):
            await readonly.start()
    finally:
        path.chmod(0o600)
        await readonly.close()


@pytest.mark.asyncio
async def test_sigkill_mid_transaction_recovers_hot_rollback_journal(
    tmp_path: Path,
) -> None:
    path = tmp_path / "power-loss.sqlite3"
    initial = SQLiteDatabase(path)
    await initial.start()
    await initial.close()
    script = """
import sqlite3, sys, time
path = sys.argv[1]
connection = sqlite3.connect(path, isolation_level=None)
connection.execute('PRAGMA journal_mode=DELETE')
connection.execute('PRAGMA synchronous=FULL')
connection.execute('BEGIN IMMEDIATE')
connection.execute(
    \"INSERT INTO key_values(namespace,key,value_kind,value_json,value_sha256,updated_at_unix_ms) \"
    \"VALUES ('cortex','uncommitted','integer','1',\"
    \"'6b86b273ff34fce19d6b804eff5a3f5747ada4eaa22f1d49c01e52ddb7875b4b',1)\"
)
print('ready', flush=True)
time.sleep(60)
"""
    process = subprocess.Popen(
        [sys.executable, "-c", script, str(path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    assert process.stdout.readline().strip() == "ready"
    process.kill()
    process.wait(timeout=5)

    recovered = SQLiteDatabase(path)
    await recovered.start()
    assert (
        await recovered.read(
            lambda connection: connection.execute(
                "SELECT COUNT(*) FROM key_values WHERE key='uncommitted'"
            ).fetchone()[0]
        )
        == 0
    )
    assert (await recovered.health())["healthy"] is True
    await recovered.close()


@pytest.mark.asyncio
async def test_delete_all_leaves_no_derived_rollups_or_migration_backups(
    tmp_path: Path,
) -> None:
    """"Delete all Cortex data" must leave no copy of the user's records.

    Chronotype rollups (per-day baselines and hourly/task patterns derived from
    session history) are files, not rows, and sat outside every delete scope —
    so the Trends panel kept serving deleted days from disk. Migration backups
    are verbatim copies of the same records; only ledger-named legacy files
    were removed, so a whole-database backup, or a legacy copy whose ledger row
    had already gone, outlived a request to erase everything.
    """

    clock = _clock()
    database = _database(tmp_path, clock=clock)
    await database.start()

    chronotype = tmp_path / "chronotype"
    (chronotype / "daily").mkdir(parents=True)
    (chronotype / "model.json").write_text('{"baselines": []}', encoding="utf-8")
    (chronotype / "scheduler_state.json").write_text("{}", encoding="utf-8")
    (chronotype / "daily" / "2026-09-05.json").write_text('{"hr": 61}', encoding="utf-8")

    stale_backup = database.backup_dir / "legacy" / "session_report_json.deadbeef.json"
    stale_backup.parent.mkdir(parents=True, exist_ok=True)
    stale_backup.write_text('{"session_id": "s1"}', encoding="utf-8")
    whole_db_backup = database.backup_dir / "pre-migration-0002.sqlite3"
    whole_db_backup.write_bytes(b"SQLite format 3\x00")

    maintenance = StorageMaintenance(
        database,
        storage_root=tmp_path,
        clock=clock,
        retention_days={"sessions": 7, "policy": 90, "interventions": 90},
    )

    await maintenance.erase(("all",))

    survivors = [
        path
        for path in (
            chronotype / "model.json",
            chronotype / "scheduler_state.json",
            chronotype / "daily" / "2026-09-05.json",
            stale_backup,
            whole_db_backup,
        )
        if path.exists()
    ]
    assert survivors == [], f"delete-all left user records on disk: {survivors}"
    await database.close()


@pytest.mark.asyncio
async def test_delete_reports_unremovable_files_instead_of_failing_the_request(
    tmp_path: Path,
) -> None:
    """The rows are already gone by the time files are swept.

    Letting one ``OSError`` escape answered the request with HTTP 500 after the
    database had been erased: the operation looked failed while most of it had
    succeeded, and the caller could not tell what remained on disk.
    """

    clock = _clock()
    database = _database(tmp_path, clock=clock)
    await database.start()

    chronotype = tmp_path / "chronotype"
    (chronotype / "daily").mkdir(parents=True)
    (chronotype / "model.json").write_text("{}", encoding="utf-8")
    stubborn = chronotype / "daily" / "2026-09-05.json"
    stubborn.write_text('{"hr": 61}', encoding="utf-8")

    maintenance = StorageMaintenance(
        database,
        storage_root=tmp_path,
        clock=clock,
        retention_days={"sessions": 7, "policy": 90, "interventions": 90},
    )

    real_unlink = Path.unlink

    def refuse_one(self: Path, *args: object, **kwargs: object) -> None:
        if self.name == "2026-09-05.json":
            raise PermissionError(errno.EACCES, "Operation not permitted")
        real_unlink(self, *args, **kwargs)  # type: ignore[arg-type]

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Path, "unlink", refuse_one)
        erased = await maintenance.erase(("all",))

    assert erased.counts.get("files_not_removed") == 1, "the survivor must be reported"
    assert stubborn.exists(), "the unremovable file is genuinely still there"
    assert not (chronotype / "model.json").exists(), "every other file still goes"
    await database.close()


@pytest.mark.asyncio
async def test_the_ledger_cannot_name_a_file_that_is_none_of_its_own(tmp_path: Path) -> None:
    """No version writes such a name. Whoever has altered the ledger does not decide what else
    is removed, and hears that something of it is still there."""

    clock = _clock()
    database = _database(tmp_path, clock=clock)
    await database.start()
    precious = tmp_path / "precious.json"
    precious.write_text("mine", encoding="utf-8")
    copies = database.backup_dir / "legacy"
    copies.mkdir(parents=True)
    (copies / "store.json").write_text("{}", encoding="utf-8")
    names = ("store.json", os.path.relpath(precious, copies))
    await database.transaction(
        lambda connection: connection.executemany(
            "INSERT INTO legacy_migrations(source_kind, source_name, source_sha256, backup_name, "
            "backup_sha256, imported_records, imported_at_unix_ms) "
            "VALUES ('key_value_json', ?, ?, ?, ?, 1, 0)",
            [(name, str(number) * 64, name, "0" * 64) for number, name in enumerate(names)],
        )
    )
    maintenance = StorageMaintenance(
        database, storage_root=tmp_path,
        clock=clock,
    )
    erased = await maintenance.erase(("derived",))
    assert (erased.counts["projection_files"], erased.counts["files_not_removed"]) == (1, 1)
    assert precious.exists() and not (copies / "store.json").exists()
    await database.close()


@pytest.mark.asyncio
async def test_a_file_that_cannot_be_removed_is_not_imported_again(tmp_path: Path) -> None:
    """The person has erased what is in it. The note that it was taken over goes with the rows, and
    what keeps it out from then on is that it was erased."""

    clock = _clock()
    path = tmp_path / "store.json"
    path.write_text(json.dumps({"data": {"cortex:consent_ladder_state": {"revision": 4}}}))
    database = _database(tmp_path, clock=clock)

    async def after_a_start() -> object:
        await LegacyDataMigrator(
            database, storage_root=tmp_path, settings_root=tmp_path, clock=clock
        ).migrate_all()
        return await SQLiteKeyValueStore(database, clock=clock).get_json("consent_ladder_state")

    maintenance = StorageMaintenance(
        database, storage_root=tmp_path, settings_root=tmp_path, clock=clock
    )
    real_unlink = Path.unlink

    def refuse_one(self: Path, *args: object, **kwargs: object) -> None:
        if self == path:
            raise PermissionError(errno.EACCES, "Operation not permitted")
        real_unlink(self, *args, **kwargs)  # type: ignore[arg-type]

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Path, "unlink", refuse_one)
        assert await after_a_start() == {"revision": 4}
        erased = await maintenance.erase(("all",))
        assert (erased.counts["files_not_removed"], erased.vacuumed) == (1, True)
        await maintenance.finish_erasing()
        assert path.exists()
        assert await after_a_start() is None

    # As soon as it can be removed, nothing has to be remembered about it any more.
    await maintenance.finish_erasing()
    assert not path.exists()
    path.write_text(json.dumps({"data": {"cortex:consent_ladder_state": {"revision": 5}}}))
    assert await after_a_start() == {"revision": 5}, "that is another one"
    await database.close()


@pytest.mark.asyncio
async def test_legacy_amip_rewards_import_against_the_composite_reward_key(
    tmp_path: Path,
) -> None:
    """Migration 0002 replaced ``policy_rewards``' single-column primary key with
    ``PRIMARY KEY(decision_id, reward_version)``. SQLite resolves an upsert target
    against a real unique index, so an ``ON CONFLICT(decision_id)`` clause raises
    ``OperationalError`` on every schema-v2 database and aborts the whole legacy
    AMIP import transaction — decisions included."""

    clock = _clock()
    policy_dir = tmp_path / "policy_log"
    policy_dir.mkdir(parents=True)
    (policy_dir / "amip.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "decision_id": "legacy_d1",
                        "action": "show_overlay",
                        "probabilities": {"show_overlay": 0.5},
                        "timestamp": 1_700_000_000.0,
                    }
                ),
                json.dumps({"decision_id": "legacy_d1", "reward": 0.25}),
            ]
        ),
        encoding="utf-8",
    )
    database = _database(tmp_path, clock=clock)
    migrator = LegacyDataMigrator(database, storage_root=tmp_path, clock=clock)

    await migrator.migrate_all()

    rewards = await database.read(
        lambda connection: [
            tuple(row)
            for row in connection.execute(
                "SELECT decision_id, reward_version, reward_value FROM policy_rewards"
            ).fetchall()
        ]
    )
    assert rewards == [("legacy_d1", "legacy-latest-v1", 0.25)]
    decisions = await database.read(
        lambda connection: connection.execute(
            "SELECT COUNT(*) FROM policy_decisions WHERE decision_id='legacy_d1'"
        ).fetchone()[0]
    )
    assert decisions == 1
    await database.close()


@pytest.mark.asyncio
async def test_what_was_switched_off_before_the_database_still_is(tmp_path: Path) -> None:
    """Versions up to 0.6 kept it in two files. Of the other things in the store nothing is read
    any more, and what nobody knows could be a key."""

    old_store, overrides = tmp_path / "store.json", tmp_path / "consent_overrides.json"
    old_store.write_text(
        json.dumps(
            {
                "data": {
                    "cortex:consent_ladder_state": {"action_states": {}, "revision": 4},
                    "cortex:api_token": {"token": "must-not-migrate"},
                },
                "expiry": {"cortex:api_token": 9},
            }
        )
    )
    overrides.write_text(json.dumps({"levels": {"open_url": 4, "odd": "x"}, "global_max": 3}))
    database, store = _database(tmp_path), None
    for _ in range(2):
        await LegacyDataMigrator(
            database, storage_root=tmp_path, settings_root=tmp_path
        ).migrate_all()
        store = SQLiteKeyValueStore(database)
        assert await store.get_json("consent_ladder_state") == {
            "action_states": {}, "revision": 4,
            "policy": {"levels": {"open_url": 4}, "global_max": 3},
        }  # fmt: skip
    assert store is not None
    assert (await ConsentLadder(store=store).kinds())["open_url"] is False
    assert await store.get_json("api_token") is None
    ledger = await database.read(
        lambda connection: [
            tuple(row)
            for row in connection.execute(
                "SELECT source_kind, imported_records, skipped_records FROM legacy_migrations "
                "ORDER BY source_kind"
            )
        ]
    )
    assert ledger == [("consent_overrides_json", 1, 0), ("key_value_json", 1, 1)]

    maintenance = StorageMaintenance(database, storage_root=tmp_path, settings_root=tmp_path)
    assert not old_store.exists() and not overrides.exists(), "nobody reads them any more"
    erased = await maintenance.erase(("consent",))
    assert erased.counts["consent"] == 1
    assert await store.get_json("consent_ladder_state") is None
    await database.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("scope", ["consent", "derived"])
async def test_an_old_store_that_is_still_there_goes_with_either_of_the_two_in_it(
    tmp_path: Path, scope: Any
) -> None:
    path = tmp_path / "store.json"
    path.write_text('{"data": {"cortex:learned": 1, "cortex:consent_ladder_state": {}}}')
    database = _database(tmp_path)
    await StorageMaintenance(database, storage_root=tmp_path, settings_root=tmp_path).erase((scope,))
    assert not path.exists()
    await database.close()


@pytest.mark.asyncio
async def test_what_older_versions_have_kept_beside_the_database_does_not_stay_for_good(
    tmp_path: Path,
) -> None:
    """What is taken over goes at once, for a copy of it is there. So does what nobody reads."""

    storage, settings = tmp_path / "data", tmp_path / "settings"
    goes = [
        storage / "consent_overrides.json", storage / "policy_log/2026-09-05.jsonl",
        settings / "store.json", settings / "goals.json",
        settings / "auth.token", settings / "dismissal_model.json", settings / "feedback/one.json",
        settings / "launch.sh", settings / "cortex_daemon.log", settings / "cortex_launcher.log",
        settings / "NativeMessaging/native_host_debug.log",
    ]  # fmt: skip
    session, host = storage / "sessions/session_ab.json", settings / "NativeMessaging/native_host.py"
    for path in (*goes, session, host):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}")
    database = _database(storage)
    for _ in range(2):
        await LegacyDataMigrator(
            database, storage_root=storage, settings_root=settings
        ).migrate_all()
        assert [path.name for path in goes if path.exists()] == []
        assert session.exists(), "a session is kept in its file"
        assert host.exists(), "a browser may start this one"
        assert not (settings / "feedback").exists(), "nor does an empty folder"
    copies = {path.name.split(".")[0] for path in (database.backup_dir / "legacy").iterdir()}
    assert copies >= {
        "consent_overrides_json", "legacy_amip_jsonl", "key_value_json", "goals_json",
    }  # fmt: skip
    await database.close()


@pytest.mark.asyncio
async def test_what_was_chosen_since_goes_before_what_an_older_version_kept(tmp_path: Path) -> None:
    (tmp_path / "store.json").write_text(
        json.dumps({"data": {"cortex:consent_ladder_state": {"revision": 1}}})
    )
    database = _database(tmp_path)
    store = SQLiteKeyValueStore(database)
    await store.set_json("consent_ladder_state", {"switched_off": ["open_url"], "revision": 9})
    await LegacyDataMigrator(database, storage_root=tmp_path, settings_root=tmp_path).migrate_all()
    assert (await store.get_json("consent_ladder_state") or {})["revision"] == 9

    # What is damaged stays so. Then nothing is offered until somebody says so.
    await database.transaction(lambda c: c.execute("UPDATE key_values SET value_json='{'"))
    (tmp_path / "consent_overrides.json").write_text('{"levels": {}}')
    await LegacyDataMigrator(database, storage_root=tmp_path, settings_root=tmp_path).migrate_all()
    with pytest.raises(StorageCorruptionError):
        await store.get_json("consent_ladder_state")
    await database.close()


@pytest.mark.asyncio
async def test_a_file_that_nobody_may_read_now_is_tried_again(tmp_path: Path) -> None:
    path = tmp_path / "consent_overrides.json"
    path.write_text('{"levels": {}, "global_max": 1}')
    path.chmod(0)
    database = _database(tmp_path)
    store = SQLiteKeyValueStore(database)
    await LegacyDataMigrator(database, storage_root=tmp_path).migrate_all()
    assert await store.get_json("consent_ladder_state") is None
    path.chmod(0o600)
    await LegacyDataMigrator(database, storage_root=tmp_path).migrate_all()
    assert await store.get_json("consent_ladder_state") == {
        "policy": {"levels": {}, "global_max": 1}
    }
    await database.close()


@pytest.mark.asyncio
async def test_a_session_from_before_the_database_is_taken_over_and_erased(
    tmp_path: Path,
) -> None:
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    start = datetime(2026, 1, 1, tzinfo=UTC)
    report = SessionReport(
        session_id="session-safe-id",
        start_time=start,
        end_time=start + timedelta(minutes=30),
        duration_seconds=1_800,
        time_in_flow_seconds=900,
        interventions_triggered=2,
        interventions_accepted=1,
    )
    (sessions / "session_session-safe-id.json").write_text(
        json.dumps(report.model_dump(mode="json")),
        encoding="utf-8",
    )
    clock = _clock()
    database = _database(tmp_path, clock=clock)
    await LegacyDataMigrator(database, storage_root=tmp_path, clock=clock).migrate_all()
    maintenance = StorageMaintenance(
        database,
        storage_root=tmp_path,
        clock=clock,
        retention_days={"sessions": 7, "policy": 90, "interventions": 90},
    )
    [row] = await database.read(
        lambda connection: connection.execute("SELECT * FROM session_aggregates").fetchall()
    )
    assert (row["session_id"], row["duration_seconds"], row["flow_seconds"]) == (
        "session-safe-id", 1_800, 900,
    )  # fmt: skip
    assert row["ended_at_unix_ms"] - row["started_at_unix_ms"] == 1_800_000

    erased = await maintenance.erase(("sessions",))
    assert erased.counts["sessions"] == 1
    assert erased.counts["projection_files"] == 2
    assert not (sessions / "session_session-safe-id.json").exists()
    assert not list((database.backup_dir / "legacy").glob("session_report_json.*"))
    assert erased.vacuumed is True
    await database.close()


@pytest.mark.asyncio
async def test_a_session_of_today_is_no_older_version_of_anything(tmp_path: Path) -> None:
    """Its row can be lost. A copy of the file would outlive what somebody has deleted."""

    start = datetime(2026, 1, 1, tzinfo=UTC)
    report = SessionReport(
        schema_version=2, session_id="new", start_time=start, end_time=start + timedelta(minutes=30),
        duration_seconds=1_800, goal_title="a private goal",
    )  # fmt: skip
    folder = tmp_path / "sessions"
    folder.mkdir()
    (folder / "session_new.json").write_text(report.model_dump_json(), encoding="utf-8")
    database = _database(tmp_path, clock=_clock())
    for _ in range(2):
        await LegacyDataMigrator(database, storage_root=tmp_path, clock=_clock()).migrate_all()
        rows = await database.read(
            lambda connection: connection.execute(
                "SELECT session_id, duration_seconds FROM session_aggregates"
            ).fetchall()
        )
        assert [tuple(row) for row in rows] == [("new", 1_800)]
    assert not (database.backup_dir / "legacy").exists()
    await database.close()


@pytest.mark.asyncio
async def test_what_the_camera_had_measured_goes_with_everything_that_was_learned(
    tmp_path: Path,
) -> None:
    """Versions up to 0.6 kept it in files, and a copy of each that they had taken over."""

    database = _database(tmp_path)
    await database.start()
    copy = database.backup_dir / "legacy" / "calibration_profile_json.aa.json"
    files = [
        tmp_path / "calibration" / "active.json",
        tmp_path / "calibration" / "profiles" / "one.json",
        tmp_path / "calibration" / "demo_profiles" / "two.json",
        tmp_path / "baselines" / "default.json",
        tmp_path / "baselines" / "baseline_2026.json",
        copy,
    ]
    for file in files:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("{}", encoding="utf-8")
    await database.transaction(
        lambda connection: connection.execute(
            "INSERT INTO legacy_migrations(source_kind, source_name, source_sha256, backup_name, "
            "backup_sha256, imported_records, skipped_records, imported_at_unix_ms) "
            "VALUES ('calibration_profile_json', 'one.json', ?, ?, ?, 1, 0, 1)",
            ("a" * 64, copy.name, "a" * 64),
        )
    )
    maintenance = StorageMaintenance(database, storage_root=tmp_path)
    await maintenance.erase(("sessions",))
    assert all(file.exists() for file in files)
    erased = await maintenance.erase(("derived",))
    assert not [file for file in files if file.exists()]
    assert erased.counts["projection_files"] == len(files)
    await database.close()


@pytest.mark.asyncio
async def test_corrupt_legacy_projections_are_backed_up_skipped_and_do_not_block(
    tmp_path: Path,
) -> None:
    (tmp_path / "sessions").mkdir()
    (tmp_path / "sessions" / "session_bad.json").write_bytes(b"{bad-session")
    legacy_store = tmp_path / "store.json"
    legacy_store.write_bytes(b"{bad-store")
    consent = tmp_path / "consent_overrides.json"
    consent.write_bytes(b"{bad-consent")

    database = _database(tmp_path)
    older = LegacyDataMigrator(database, storage_root=tmp_path, settings_root=tmp_path)
    await older.migrate_all()
    store = SQLiteKeyValueStore(database)
    assert await store.get_json("consent_ladder_state") is None
    skipped = await database.read(
        lambda connection: [
            (str(row[0]), str(row[1]))
            for row in connection.execute(
                "SELECT source_kind, diagnostic_code FROM legacy_migrations "
                "WHERE status='skipped' ORDER BY source_kind"
            )
        ]
    )
    assert skipped == [
        ("consent_overrides_json", "unreadable"),
        ("key_value_json", "unreadable"),
        ("session_report_json", "unreadable"),
    ]
    assert len(list((database.backup_dir / "legacy").iterdir())) == 3

    await older.migrate_all()
    assert (
        await database.read(
            lambda connection: connection.execute(
                "SELECT COUNT(*) FROM legacy_migrations"
            ).fetchone()[0]
        )
        == 3
    )
    await database.close()
