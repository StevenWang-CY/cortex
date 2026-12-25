"""What somebody had from an earlier Cortex is there after the update, whatever comes between."""

from __future__ import annotations

import json
import signal
import socket
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cortex.tests import unit
from cortex.tests.support.program import Home, Program
from cortex.tests.unit.test_after_an_update import _was_kept
from cortex.tests.unit.test_sqlite_migration_ledger import _of_version_0_6
from cortex.tests.whole.conftest import Opens

_TABLES = json.loads(
    (Path(unit.__file__).parents[1] / "fixtures" / "transactions_0_6_0.json").read_text("utf-8")
)["tables"]
_DAYS = 40
_ITS_KEY = "ab" * 32


def _as_0_6_left_it(home: Home) -> None:
    """Weeks of sessions in files, everything it had offered in its database, and its key, which its
    extensions have shown to whoever listened in the place of Cortex."""

    def fill(connection: sqlite3.Connection) -> None:
        for table, rows in _TABLES.items():
            for row in rows:
                places = ",".join("?" for _ in row)
                connection.execute(f"INSERT INTO {table}({','.join(row)}) VALUES ({places})", tuple(row.values()))

    _of_version_0_6(home.database, fill)
    noon = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0)
    for ago in range(1, _DAYS + 1):
        _was_kept(home.data, f"{ago:08}", noon - timedelta(days=ago), 2)
    (home.support / "auth.token").write_text(_ITS_KEY)


def _what_is_there(home: Home) -> dict[str, list[tuple[object, ...]]]:
    """All that somebody has had, without what depends on the moment."""

    return {question: home.rows(question) for question in (
        "SELECT session_id, started_at_unix_ms, ended_at_unix_ms FROM session_aggregates ORDER BY 1",
        "SELECT intervention_id FROM intervention_transactions ORDER BY 1",
        "SELECT key FROM key_values WHERE key GLOB 'day:*' ORDER BY 1",
        "SELECT source_kind, count(*) FROM legacy_migrations GROUP BY 1 ORDER BY 1",
    )}


def _taking_over(program: Program) -> None:
    """Come back as soon as it has its ports: from then on it reads what is there."""

    def has_begun() -> bool:
        with socket.socket() as knock:
            return knock.connect_ex(("127.0.0.1", program.http)) == 0

    program.until(has_begun, "it begins")


def test_the_plug_is_pulled_twice_during_the_update(opens: Opens, home: Home, tmp_path: Path) -> None:
    """The same as if nothing had come between."""

    undisturbed = Home(tmp_path / "undisturbed")
    for one in (home, undisturbed):
        _as_0_6_left_it(one)
    programs = [opens(at=undisturbed)]
    for after in (0.02, 0.08):
        program = opens()
        _taking_over(program)
        time.sleep(after)
        program.kill()
    programs.append(opens())
    for program in programs:
        program.ready().send(signal.SIGTERM)
        assert program.ends(within=15) == 0
        assert program.in_order() == []
    found = _what_is_there(home)
    assert found == _what_is_there(undisturbed)
    assert len(next(iter(found.values()))) == _DAYS, "every session, and each of them once"
    for one in (home, undisturbed):
        assert not (one.support / "auth.token").exists()
        assert one.key.read_text().strip() != _ITS_KEY
