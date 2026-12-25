"""A database of the first schema becomes one of today, and a copy of it is kept."""

from __future__ import annotations

import hashlib
import sqlite3
from importlib import resources
from pathlib import Path

from cortex.application.clock import FakeClock
from cortex.libs.config.settings import StorageConfig
from cortex.services.janitor import DAY, how_long, sweep
from cortex.storage.database import (
    CORTEX_APPLICATION_ID,
    CURRENT_SCHEMA_VERSION,
    SQLiteDatabase,
)


async def test_the_first_schema_is_brought_up_to_date_and_backed_up(tmp_path: Path) -> None:
    clock = FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=8_000_000_000)
    path = tmp_path / "data" / "cortex.sqlite3"
    path.parent.mkdir(parents=True)
    script = resources.files("cortex.storage.migrations").joinpath("0001_initial.sql")
    source = script.read_text(encoding="utf-8")
    with sqlite3.connect(path) as connection:
        connection.executescript(source)
        connection.execute(
            "INSERT INTO schema_migrations(version, name, source_sha256, applied_at_unix_ms) "
            "VALUES (1, '0001_initial.sql', ?, ?)",
            (hashlib.sha256(source.encode()).hexdigest(), clock.unix_ms()),
        )
        connection.execute(f"PRAGMA application_id={CORTEX_APPLICATION_ID}")
        connection.execute("PRAGMA user_version=1")
    connection.close()

    database = SQLiteDatabase(path, clock=clock)
    await database.start()
    health = await database.health()
    assert (health["healthy"], health["schema_version"]) == (True, CURRENT_SCHEMA_VERSION)
    tables = await database.read(
        lambda conn: {
            str(row[0]) for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    )
    assert {"policy_outcome_windows", "policy_observations", "research_exports"} <= tables
    [copy] = database.backup_dir.glob("cortex.pre-schema-1.*.sqlite3")
    assert copy.stat().st_mode & 0o777 == 0o600
    with sqlite3.connect(copy) as backup:
        assert backup.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert backup.execute("PRAGMA user_version").fetchone()[0] == 1
    await database.close()

    half_a_year = copy.stat().st_mtime + 181 * DAY
    sweep(path.parent, how_long(StorageConfig()), half_a_year)
    assert not copy.exists() and path.exists(), "the daily round finds it where it was put"
