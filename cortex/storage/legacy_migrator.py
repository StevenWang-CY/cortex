"""What versions up to 0.6 kept in files and is in the database now, taken over once.

Before anything of a file goes into the database it is copied as it is to
``migration-backups/legacy``. What was read of it and the note that it was read are written in one
transaction, so however often Cortex starts and wherever that ends, it is taken over once. Then the
file goes: nobody reads it any more, and what is in it would stay for good. Its copy has an end.
Only a session stays in its file, for that is where it is kept. A file that nobody can read is noted
too, and keeps nobody from starting. One that was erased and is still there counts as gone.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import sqlite3
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any
from uuid import UUID

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.libs.schemas.session_report import SessionReport
from cortex.libs.utils.atomic_write import atomic_copy
from cortex.storage.database import SQLiteDatabase, StorageCorruptionError
from cortex.storage.key_value_store import (
    CONSENT,
    GOALS,
    LEARNED,
    OLD_STORE,
    read_json,
    write_json,
)
from cortex.storage.leftovers import Leftovers
from cortex.storage.session_rows import write_session

logger = logging.getLogger(__name__)

_NO_BOOT = str(UUID(int=0))
_FOR_NOBODY = (
    "auth.token", "dismissal_model.json", "feedback/*.json",
    "launch.sh", "cortex_daemon.log", "cortex_launcher.log", "NativeMessaging/native_host_debug.log",
)  # fmt: skip
"""The key that versions up to 0.6 had, when somebody had sent them away, and what they had said
about them. Then how they were started, and what they wrote about that: the last of these never
stopped growing. No version since then has read any of it."""


@dataclass(frozen=True, slots=True)
class _Found:
    """What somebody has read of a file: how to write it down, and how much of it there is."""

    write: Callable[[sqlite3.Connection], None]
    taken: int
    left: int = 0


class LegacyDataMigrator:
    """``storage_root`` is the folder where everything is stored, and ``settings_root`` the one for
    what was set."""

    def __init__(
        self,
        database: SQLiteDatabase,
        *,
        storage_root: Path,
        settings_root: Path | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._database = database
        self._storage = storage_root.expanduser().resolve()
        self._settings = settings_root
        self._clock = clock
        self._leftovers = Leftovers(
            database, storage_root=self._storage, settings_root=settings_root, clock=clock
        )
        self._gone: frozenset[Path] = frozenset()

    async def migrate_all(self) -> None:
        await self._database.start()
        self._gone = await self._leftovers.there()
        if self._settings is not None:
            await self._move_in("key_value_json", self._settings / OLD_STORE, self._consent)
            await self._move_in("goals_json", self._settings / "goals.json", self._goals)
            for pattern in _FOR_NOBODY:
                for path in self._settings.glob(pattern):
                    _remove(path)
                    if path.parent != self._settings:
                        with suppress(OSError):  # Something else is in there.
                            path.parent.rmdir()
        await self._move_in(
            "consent_overrides_json", self._storage / "consent_overrides.json", self._levels
        )
        await self._sessions()
        for path in sorted((self._storage / "policy_log").glob("*.jsonl")):
            await self._move_in("legacy_amip_jsonl", path, self._decisions)

    async def _move_in(self, kind: str, path: Path, read: Callable[[bytes], _Found]) -> None:
        if await self._take_over(kind, path, read):
            _remove(path)

    async def _take_over(self, kind: str, path: Path, read: Callable[[bytes], _Found]) -> bool:
        """Says whether nobody needs the file any more, because it was taken over now or before.
        ``read`` raises ``ValueError`` if nobody can make anything of it."""

        if not path.is_file() or path in self._gone:
            return False
        try:
            raw = await asyncio.to_thread(path.read_bytes)
            digest = hashlib.sha256(raw).hexdigest()
            if await self._database.read(lambda connection: _is_known(connection, kind, digest)):
                return True
            copy = self._database.backup_dir / "legacy" / f"{kind}.{digest}{path.suffix}"
            copied = await asyncio.to_thread(atomic_copy, path, copy)
        except OSError as error:
            logger.warning("%s is taken over at the next start: %s", path.name, error)
            return False
        if copied != digest:
            logger.warning("%s was changed just now. It is taken over at the next start", path.name)
            return False
        trouble = None
        try:
            found = read(raw)
        except ValueError:
            # What it says in full would put the person's own words into a log.
            trouble = "unreadable"
            found = _Found(lambda connection: None, 0, 1)
            logger.warning("%s is not taken over, because nobody can read it", path.name)

        def write(connection: sqlite3.Connection) -> None:
            if _is_known(connection, kind, digest):
                return
            found.write(connection)
            connection.execute(
                "INSERT INTO legacy_migrations(source_kind, source_name, source_sha256, "
                "backup_name, backup_sha256, imported_records, skipped_records, status, "
                "diagnostic_code, imported_at_unix_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    kind, path.name, digest, copy.name, digest, found.taken, found.left,
                    "skipped" if trouble else "imported", trouble, self._clock.unix_ms(),
                ),
            )  # fmt: skip

        await self._database.transaction(write)
        return True

    # -- consent -------------------------------------------------------------

    def _consent(self, raw: bytes) -> _Found:
        """Of the old store only what is switched off counts. Nobody reads the rest any more, and
        what nobody knows could be a key."""

        data = _object(_object(json.loads(raw)).get("data", {}))
        state = data.get(f"{LEARNED}:{CONSENT}")
        if not isinstance(state, dict):
            return _Found(lambda connection: None, 0, len(data))

        return _Found(lambda connection: self._join(connection, state), 1, len(data) - 1)

    def _levels(self, raw: bytes) -> _Found:
        """How far each kind of change needed consent, and how far that went."""

        document = _object(json.loads(raw))
        levels = {
            kind: max(0, min(4, level))
            for kind, level in _object(document.get("levels")).items()
            if type(level) is int
        }
        most = document.get("global_max", 3)
        if type(most) is not int:
            raise ValueError("a limit that is no number")
        policy = {"levels": levels, "global_max": max(0, min(4, most))}
        return _Found(lambda connection: self._join(connection, {}, policy=policy), 1)

    def _join(
        self, connection: sqlite3.Connection, older: dict[str, Any], **rest: object
    ) -> None:
        """What stands in the database already goes before what is ``older``. If it is damaged it
        stays so, and nothing is offered until somebody says so."""

        try:
            state = read_json(connection, LEARNED, CONSENT)
        except StorageCorruptionError:
            return
        now = self._clock.unix_ms()
        write_json(connection, LEARNED, CONSENT, {**(state or older), **rest}, now)

    # -- goals ---------------------------------------------------------------

    def _goals(self, raw: bytes) -> _Found:
        """As they are: whoever keeps them now knows what every version has written. Half a
        character, left over where a title was cut, turns into a question mark."""

        text = json.dumps(_object(json.loads(raw)), ensure_ascii=False, allow_nan=False)
        kept = json.loads(text.encode("utf-8", "replace"))

        def write(connection: sqlite3.Connection) -> None:
            with suppress(StorageCorruptionError):  # A damaged one stays, too.
                if read_json(connection, LEARNED, GOALS) is None:
                    write_json(connection, LEARNED, GOALS, kept, self._clock.unix_ms())

        return _Found(write, 1)

    # -- sessions ------------------------------------------------------------

    async def _sessions(self) -> None:
        """Every session has a file, and a row that says when it was. Whichever file has none is
        from before the database, or its row was lost. Only the former are copied: what is
        written today is no older version of anything, and a copy would outlive it."""

        kind = "session_report_json"
        known = await self._database.read(
            lambda connection: {
                str(name)
                for (name,) in connection.execute(
                    "SELECT 'session_' || session_id || '.json' FROM session_aggregates "
                    "UNION SELECT source_name FROM legacy_migrations WHERE source_kind = ?",
                    (kind,),
                )
            }
        )
        for path in sorted((self._storage / "sessions").glob("session_*.json")):
            if path.name in known or path in self._gone or not path.is_file():
                continue
            report = _session(await asyncio.to_thread(path.read_bytes))
            if report is None or report.schema_version == 1:
                await self._take_over(kind, path, self._session)
            else:
                await self._database.transaction(partial(write_session, report=report))

    def _session(self, raw: bytes) -> _Found:
        report = SessionReport.model_validate_json(raw)
        return _Found(partial(write_session, report=report), 1)

    # -- what was decided ----------------------------------------------------

    def _decisions(self, raw: bytes) -> _Found:
        """What was decided, and how well each of it went, one line after the other."""

        decided: dict[str, dict[str, Any]] = {}
        went: dict[str, dict[str, Any]] = {}
        left = 0
        for line in raw.decode("utf-8", "replace").splitlines():
            if not line.strip():
                continue
            try:
                record = _object(json.loads(line))
                name = record["decision_id"]
            except (KeyError, ValueError):
                left += 1
                continue
            if "probabilities" in record and "action" in record:
                decided[str(name)] = record
            if "reward" in record:
                went[str(name)] = record

        def write(connection: sqlite3.Connection) -> None:
            for name, record in decided.items():
                self._write_decision(connection, name, record)
                if name in went:
                    self._write_reward(connection, name, went[name])

        return _Found(write, len(decided), left)

    def _write_decision(
        self, connection: sqlite3.Connection, name: str, record: dict[str, Any]
    ) -> None:
        action, chances = str(record["action"]), record["probabilities"]
        chance = _number(chances.get(action)) if isinstance(chances, dict) else 0.0
        text = _canonical_json({**record, "legacy_diagnostic_only": True})
        connection.execute(
            "INSERT INTO policy_decisions(decision_id, decision_point_id, policy_name, "
            "policy_version, policy_state_sha256, selected_arm, selected_probability, eligible, "
            "available, occurred_at_unix_ms, occurred_at_mono_ns, boot_id, payload_json, "
            "payload_sha256) VALUES (?, ?, 'legacy_amip_diagnostic', 'legacy-jsonl-v1', ?, ?, ?, "
            "1, 1, ?, 0, ?, ?, ?) ON CONFLICT(decision_id) DO NOTHING",
            (
                name, f"legacy:{name}", _sha256("legacy-amip-state-unavailable"), action,
                max(0.0, min(1.0, chance)), max(0, int(_number(record.get("timestamp")) * 1000)),
                _NO_BOOT, text, _sha256(text),
            ),
        )  # fmt: skip

    def _write_reward(
        self, connection: sqlite3.Connection, name: str, record: dict[str, Any]
    ) -> None:
        reward = max(-1.0, min(1.0, _number(record["reward"])))
        text = _canonical_json({"legacy_reward": reward, "diagnostic_only": True})
        connection.execute(
            "INSERT INTO policy_rewards(decision_id, reward_version, reward_value, "
            "finalized_at_unix_ms, components_json, payload_sha256) "
            "VALUES (?, 'legacy-latest-v1', ?, ?, ?, ?) "
            "ON CONFLICT(decision_id, reward_version) DO NOTHING",
            (name, reward, self._clock.unix_ms(), text, _sha256(text)),
        )


# -- small things ------------------------------------------------------------


def _remove(path: Path) -> None:
    """If somebody has locked it, it stays, and nobody reads it."""

    with suppress(OSError):
        path.unlink()


def _is_known(connection: sqlite3.Connection, kind: str, digest: str) -> bool:
    found = connection.execute(
        "SELECT 1 FROM legacy_migrations WHERE source_kind=? AND source_sha256=?", (kind, digest)
    )
    return found.fetchone() is not None


def _session(raw: bytes) -> SessionReport | None:
    try:
        return SessionReport.model_validate_json(raw)
    except ValueError:
        return None


def _object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("no object")
    return value


def _number(value: object) -> float:
    return float(value) if type(value) in (int, float) else 0.0  # type: ignore[arg-type]


def _canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


__all__ = ["LegacyDataMigrator"]
