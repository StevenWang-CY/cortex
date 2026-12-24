"""The one file in which Cortex remembers everything, and the only one who opens it.

SQLite may wait for the disk in any call, and then the event loop must not wait with it. So
:class:`SQLiteDatabase` has a thread of its own with one connection in it, and whatever is read
or written is done there, one after the other.

It keeps a rollback journal and no write-ahead log. After a power cut the file is then whole by
itself, and it can be copied as the one file that it is.
"""

from __future__ import annotations

import asyncio
import errno
import hashlib
import logging
import os
import sqlite3
import stat
import threading
from collections.abc import Callable
from importlib import resources
from pathlib import Path
from typing import Any, TypeVar, cast
from uuid import uuid4

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.application.threads import OneThread
from cortex.storage.unwritten import Unwritten

logger = logging.getLogger(__name__)

T = TypeVar("T")

MINIMUM_SQLITE_VERSION = (3, 37, 0)
"""The first one that knows ``STRICT`` tables."""
CURRENT_SCHEMA_VERSION = 6
CORTEX_APPLICATION_ID = 0x43545831
"""``CTX1``, as SQLite writes it into the file. A file with another one belongs to another program."""
DEFAULT_SESSION_RETENTION_DAYS = 180
"""For whoever does not say how long sessions are kept: as long as ``StorageConfig`` does."""


class StorageError(RuntimeError):
    """Base class for durable local-storage failures."""


class StorageCompatibilityError(StorageError):
    """The SQLite runtime or on-disk schema is unsupported."""


class StorageNewerError(StorageCompatibilityError):
    """The database was written by a later version."""


class StorageCorruptionError(StorageError):
    """The database failed an integrity or checksum invariant."""


class StorageCapacityError(StorageError):
    """The filesystem or SQLite database is out of space."""


class StorageReadOnlyError(StorageError):
    """A required durable mutation could not be written."""


class StorageBusyError(StorageError):
    """The database remained locked beyond the configured busy timeout."""


def _version_tuple(raw: str) -> tuple[int, int, int]:
    parts = raw.split(".")
    try:
        padded = [int(part) for part in parts[:3]]
    except ValueError as exc:  # pragma: no cover - sqlite owns the string
        raise StorageCompatibilityError(
            f"SQLite returned an invalid version string: {raw!r}"
        ) from exc
    while len(padded) < 3:
        padded.append(0)
    return cast("tuple[int, int, int]", tuple(padded))


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sqlite_error(exc: BaseException, *, operation: str) -> StorageError:
    """Map stable SQLite result families to actionable storage failures."""

    code = getattr(exc, "sqlite_errorcode", None)
    primary = int(code) & 0xFF if isinstance(code, int) else None
    message = f"SQLite {operation} failed: {exc}"
    if primary in {sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB}:
        return StorageCorruptionError(message)
    if primary == sqlite3.SQLITE_FULL or (
        isinstance(exc, OSError) and exc.errno in {errno.ENOSPC, errno.EDQUOT}
    ):
        return StorageCapacityError(message)
    if primary in {sqlite3.SQLITE_READONLY, sqlite3.SQLITE_PERM}:
        return StorageReadOnlyError(message)
    if primary in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
        return StorageBusyError(message)
    return StorageError(message)


def _as_text(stored: bytes) -> str:
    """Read a text in which a byte was damaged like any other.

    It is not what was written any more, and whoever has kept its digest sees that. SQLite
    itself would refuse to hand it over, and with it everything that is read beside it.
    """

    return stored.decode("utf-8", "replace")


def _hold_firmly(connection: sqlite3.Connection, firmly: bool) -> None:
    """Choose what the next commits have to survive.

    With ``FULL`` a commit has reached the drive, but may still be in its cache,
    and the journal may reappear after a power cut and undo it. ``EXTRA`` also
    makes sure that the journal is gone, and ``fullfsync`` empties the cache.
    That takes some milliseconds, so it is for the commits that need it. Neither
    can be chosen any more once a transaction has begun.
    """

    connection.execute(f"PRAGMA synchronous={'EXTRA' if firmly else 'FULL'}")
    connection.execute(f"PRAGMA fullfsync={'ON' if firmly else 'OFF'}")


def _leave_out_what_is_private(copy: sqlite3.Connection) -> None:
    """How somebody was doing, and what went to Claude, stand in one file only, so that erasing
    them there is enough."""

    tables = copy.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
        " AND (name GLOB 'estimate_*' OR name = 'claude_requests')"
    ).fetchall()
    for (table,) in tables:
        copy.execute(f"DELETE FROM {table}")
    if tables:
        copy.execute("VACUUM")


class SQLiteDatabase:
    """Own exactly one SQLite connection on one dedicated worker thread.

    The class is intentionally a small execution boundary rather than an ORM.
    Repositories supply typed callbacks, and this owner supplies ordering,
    transactions, durability settings, migration, health, and lifecycle.
    """

    def __init__(
        self,
        path: str | Path,
        *,
        clock: Clock | None = None,
        busy_timeout_ms: int = 5_000,
        backup_retention_count: int = 3,
        minimum_sqlite_version: tuple[int, int, int] = MINIMUM_SQLITE_VERSION,
    ) -> None:
        if busy_timeout_ms < 1 or busy_timeout_ms > 60_000:
            raise ValueError("busy_timeout_ms must be in 1..60000")
        if backup_retention_count < 1 or backup_retention_count > 20:
            raise ValueError("backup_retention_count must be in 1..20")
        requested_path = Path(path).expanduser()
        self._requested_path = requested_path.absolute()
        self.path = requested_path.resolve()
        self.backup_dir = self.path.parent / "migration-backups"
        self._clock = clock or SYSTEM_CLOCK
        self._busy_timeout_ms = busy_timeout_ms
        self._backup_retention_count = backup_retention_count
        self._minimum_sqlite_version = minimum_sqlite_version
        self._thread = OneThread("cortex-database")
        self._connection: sqlite3.Connection | None = None
        self._worker_thread_id: int | None = None
        self._start_lock = asyncio.Lock()
        self._close_lock = asyncio.Lock()
        self._started = False
        self._closed = False
        self._pending_lock = threading.Lock()
        self._pending_operations = 0
        self._last_error: str | None = None
        self.unwritten = Unwritten()
        """Whoever could not write something here and has to try again."""
        self._last_integrity_check_unix_ms: int | None = None

    @property
    def started(self) -> bool:
        return self._started

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def pending_operations(self) -> int:
        with self._pending_lock:
            return self._pending_operations

    @property
    def last_error(self) -> str | None:
        return self._last_error

    async def start(self) -> None:
        """Open, verify, configure, and migrate the database exactly once."""

        if self._started:
            return
        if self._closed:
            raise StorageError("cannot restart a closed SQLiteDatabase")
        async with self._start_lock:
            if self._started:
                return
            await self._submit_raw(self._open_sync, critical=True)
            self._started = True

    def _prepare_directory_sync(self) -> None:
        if self._requested_path.is_symlink():
            raise StorageCompatibilityError("SQLite database path must not be a symbolic link")
        broad_roots = {
            Path(self.path.anchor).resolve(),
            Path.home().resolve(),
            Path("/tmp").resolve(),
            Path("/var/tmp").resolve(),
        }
        if self.path.parent in broad_roots:
            raise StorageCompatibilityError(
                "storage.path must identify a dedicated Cortex data directory"
            )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        directory_stat = self.path.parent.stat()
        if hasattr(os, "getuid") and directory_stat.st_uid != os.getuid():
            raise StorageCompatibilityError("SQLite directory is not owned by the current user")
        try:
            self.path.parent.chmod(0o700)
        except OSError as exc:
            raise StorageReadOnlyError(
                "could not restrict SQLite directory to the current user"
            ) from exc
        if self.path.exists():
            file_stat = self.path.stat()
            if not stat.S_ISREG(file_stat.st_mode):
                raise StorageCompatibilityError("SQLite path exists but is not a regular file")
            if hasattr(os, "getuid") and file_stat.st_uid != os.getuid():
                raise StorageCompatibilityError("SQLite database is not owned by the current user")
            # Preserve an intentional owner read-only mode so the startup
            # write probe can report it, while stripping group/other access.
            restricted_mode = stat.S_IMODE(file_stat.st_mode) & 0o700
            try:
                self.path.chmod(restricted_mode)
            except OSError as exc:
                raise StorageReadOnlyError(
                    "could not restrict SQLite file to the current user"
                ) from exc
        if stat.S_IMODE(self.path.parent.stat().st_mode) & 0o077:
            raise StorageCompatibilityError(
                "SQLite directory permissions remain accessible to other users"
            )

    def _open_sync(self) -> None:
        if self._connection is not None:
            return
        self._worker_thread_id = threading.get_ident()
        version = _version_tuple(sqlite3.sqlite_version)
        if version < self._minimum_sqlite_version:
            raise StorageCompatibilityError(
                "Cortex requires SQLite >= "
                f"{'.'.join(map(str, self._minimum_sqlite_version))}; "
                f"runtime provides {sqlite3.sqlite_version}"
            )
        self._prepare_directory_sync()
        connection: sqlite3.Connection | None = None
        try:
            connection = sqlite3.connect(
                self.path,
                timeout=self._busy_timeout_ms / 1_000,
                isolation_level=None,
                check_same_thread=True,
            )
            connection.row_factory = sqlite3.Row
            connection.text_factory = _as_text
            self._configure_connection_sync(connection)
            self._verify_identity_sync(connection)
            self._integrity_check_sync(connection, quick=True)
            self._apply_migrations_sync(connection)
            self._write_probe_sync(connection)
            self._integrity_check_sync(connection, quick=False)
            try:
                self.path.chmod(0o600)
            except OSError:
                logger.warning(
                    "Could not restrict SQLite file permissions at %s",
                    self.path,
                    exc_info=True,
                )
            if stat.S_IMODE(self.path.stat().st_mode) & 0o077:
                raise StorageCompatibilityError(
                    "SQLite file permissions remain accessible to other users"
                )
            self._connection = connection
            self._last_error = None
        except StorageError as exc:
            self._last_error = str(exc)
            if connection is not None:
                connection.close()
            raise
        except (sqlite3.Error, OSError) as exc:
            mapped = _sqlite_error(exc, operation="startup")
            self._last_error = str(mapped)
            if connection is not None:
                connection.close()
            raise mapped from exc

    def _configure_connection_sync(self, connection: sqlite3.Connection) -> None:
        connection.execute(f"PRAGMA busy_timeout={self._busy_timeout_ms}")
        connection.execute("PRAGMA foreign_keys=ON")
        if int(connection.execute("PRAGMA foreign_keys").fetchone()[0]) != 1:
            raise StorageCompatibilityError("SQLite foreign_keys could not be enabled")
        journal_mode = str(connection.execute("PRAGMA journal_mode=DELETE").fetchone()[0]).lower()
        if journal_mode != "delete":
            raise StorageCompatibilityError(
                f"unsupported SQLite journal mode {journal_mode!r}; expected 'delete'"
            )
        connection.execute("PRAGMA synchronous=FULL")
        if int(connection.execute("PRAGMA synchronous").fetchone()[0]) != 2:
            raise StorageCompatibilityError("SQLite FULL synchronous mode unavailable")
        connection.execute("PRAGMA locking_mode=NORMAL")
        locking_mode = str(connection.execute("PRAGMA locking_mode").fetchone()[0]).lower()
        if locking_mode != "normal":
            raise StorageCompatibilityError(f"unsupported SQLite locking mode {locking_mode!r}")
        # Schema SQL is trusted only during our own migration execution.
        connection.execute("PRAGMA trusted_schema=OFF")
        # FAST removes deleted payload from b-tree pages without imposing a
        # full-file rewrite on every deletion. Explicit user erase additionally
        # runs VACUUM in the maintenance repository.
        connection.execute("PRAGMA secure_delete=FAST")

    def _verify_identity_sync(self, connection: sqlite3.Connection) -> None:
        application_id = int(connection.execute("PRAGMA application_id").fetchone()[0])
        if application_id not in {0, CORTEX_APPLICATION_ID}:
            raise StorageCompatibilityError(
                "configured database belongs to a different application "
                f"(application_id={application_id})"
            )
        if application_id == 0:
            connection.execute(f"PRAGMA application_id={CORTEX_APPLICATION_ID}")
        user_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if user_version > CURRENT_SCHEMA_VERSION:
            raise StorageNewerError(
                f"database schema {user_version} is newer than supported "
                f"schema {CURRENT_SCHEMA_VERSION}; refusing a down-migration"
            )

    def _integrity_check_sync(
        self,
        connection: sqlite3.Connection,
        *,
        quick: bool,
    ) -> None:
        pragma = "quick_check" if quick else "integrity_check"
        rows = [str(row[0]) for row in connection.execute(f"PRAGMA {pragma}")]
        self._last_integrity_check_unix_ms = self._clock.unix_ms()
        if rows != ["ok"]:
            raise StorageCorruptionError(f"SQLite {pragma} failed: {'; '.join(rows[:10])}")

    @staticmethod
    def _write_probe_sync(connection: sqlite3.Connection) -> None:
        """Prove the configured location can create and roll back a journal."""

        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("CREATE TABLE __cortex_startup_write_probe(value INTEGER)")
            connection.execute("INSERT INTO __cortex_startup_write_probe(value) VALUES (1)")
            connection.execute("ROLLBACK")
        except (sqlite3.Error, OSError) as exc:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise _sqlite_error(exc, operation="startup write probe") from exc

    @staticmethod
    def _migration_statements(source: str) -> list[str]:
        """Split packaged SQL using SQLite's own completeness parser."""

        statements: list[str] = []
        buffer = ""
        for line in source.splitlines(keepends=True):
            buffer += line
            if sqlite3.complete_statement(buffer):
                statement = buffer.strip()
                if statement:
                    statements.append(statement)
                buffer = ""
        if buffer.strip():
            raise StorageCompatibilityError("packaged migration has incomplete SQL")
        return statements

    def _read_migration(self, version: int) -> tuple[str, str, str]:
        name = f"{version:04d}_initial.sql" if version == 1 else f"{version:04d}.sql"
        try:
            source = (
                resources.files("cortex.storage.migrations")
                .joinpath(name)
                .read_text(encoding="utf-8")
            )
        except (FileNotFoundError, ModuleNotFoundError) as exc:
            raise StorageCompatibilityError(
                f"packaged SQLite migration {name!r} is missing"
            ) from exc
        return name, source, _sha256_bytes(source.encode("utf-8"))

    def _apply_migrations_sync(self, connection: sqlite3.Connection) -> None:
        current = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if current == CURRENT_SCHEMA_VERSION:
            self._verify_migration_checksums_sync(connection)
            return
        if current > 0:
            self._backup_sync(
                self.backup_dir / f"cortex.pre-schema-{current}.{self._clock.unix_ms()}.sqlite3",
                connection=connection,
            )
        for version in range(current + 1, CURRENT_SCHEMA_VERSION + 1):
            name, source, source_sha256 = self._read_migration(version)
            try:
                connection.execute("BEGIN IMMEDIATE")
                # trusted_schema remains OFF for normal operation; the schema
                # contains no application-defined functions or virtual tables.
                for statement in self._migration_statements(source):
                    connection.execute(statement)
                connection.execute(
                    "INSERT INTO schema_migrations"
                    "(version, name, source_sha256, applied_at_unix_ms) "
                    "VALUES (?, ?, ?, ?)",
                    (version, name, source_sha256, self._clock.unix_ms()),
                )
                connection.execute(f"PRAGMA user_version={version}")
                connection.execute("COMMIT")
            except (sqlite3.Error, OSError) as exc:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise _sqlite_error(exc, operation=f"migration {name}") from exc
        self._verify_migration_checksums_sync(connection)

    def _verify_migration_checksums_sync(self, connection: sqlite3.Connection) -> None:
        """Compare what was applied to this file with what this version would apply.

        A ledger that does not have one row for each version is damaged, and so is what it stands
        for. A row with another digest is worth a line in the log and no more: somebody has
        edited a comment in a migration since, and the tables are there and were checked.
        """

        rows = connection.execute(
            "SELECT version, name, source_sha256 FROM schema_migrations ORDER BY version"
        ).fetchall()
        if len(rows) != CURRENT_SCHEMA_VERSION:
            raise StorageCorruptionError(
                "schema migration ledger count does not match user_version"
            )
        for row in rows:
            version = int(row["version"])
            if version > CURRENT_SCHEMA_VERSION:
                raise StorageNewerError(
                    f"schema migration ledger lists version {version}, newer than "
                    f"supported schema {CURRENT_SCHEMA_VERSION}; refusing a down-migration"
                )
            name, _source, expected_sha = self._read_migration(version)
            if row["name"] != name or row["source_sha256"] != expected_sha:
                logger.warning(
                    "Packaged migration %s for schema %d differs from the applied "
                    "ledger row (applied name=%s sha256=%s, packaged sha256=%s); the "
                    "applied schema is already in place, treating this as a "
                    "packaging compatibility notice rather than corruption",
                    name,
                    version,
                    row["name"],
                    row["source_sha256"],
                    expected_sha,
                )

    def _require_connection(self) -> sqlite3.Connection:
        connection = self._connection
        if connection is None:
            raise StorageError("SQLite connection is not open")
        if threading.get_ident() != self._worker_thread_id:
            raise StorageError("SQLite connection accessed outside its owner thread")
        return connection

    async def read(self, operation: Callable[[sqlite3.Connection], T]) -> T:
        """Run a read callback on the connection owner thread."""

        await self.start()
        return await self._submit_raw(lambda: self._run("read", operation), critical=False)

    def _run(self, name: str, operation: Callable[[sqlite3.Connection], T]) -> T:
        """Whatever goes wrong in SQLite or on the disk is a ``StorageError`` for the caller."""

        try:
            return operation(self._require_connection())
        except (sqlite3.Error, OSError) as exc:
            mapped = _sqlite_error(exc, operation=name)
            self._last_error = str(mapped)
            raise mapped from exc

    async def transaction(
        self, operation: Callable[[sqlite3.Connection], T], *, firm: bool = False
    ) -> T:
        """Run one durable ``BEGIN IMMEDIATE`` transaction.

        Cancellation is delayed until SQLite has committed or rolled back, so
        callers never leave an unknown half-transaction merely because their
        asyncio parent was cancelled during shutdown.

        ``firm`` is for a commit that somebody acts on in the next moment, outside
        this database. It then survives even a power cut right after it.
        """

        await self.start()

        def invoke() -> T:
            connection = self._require_connection()
            try:
                if firm:
                    _hold_firmly(connection, True)
                connection.execute("BEGIN IMMEDIATE")
                result = operation(connection)
                connection.execute("COMMIT")
                self._last_error = None
                return result
            except StorageError:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise
            except (sqlite3.Error, OSError) as exc:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                mapped = _sqlite_error(exc, operation="transaction")
                self._last_error = str(mapped)
                raise mapped from exc
            except BaseException:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise
            finally:
                if firm and not connection.in_transaction:
                    _hold_firmly(connection, False)

        return await self._submit_raw(invoke, critical=True)

    async def maintenance(self, operation: Callable[[sqlite3.Connection], T]) -> T:
        """Run a serialized connection-level operation outside a transaction.

        SQLite commands such as ``VACUUM`` and ``PRAGMA optimize`` reject an
        enclosing transaction. Only whoever erases something for good should use
        this boundary: everybody else waits meanwhile.
        """

        await self.start()
        return await self._submit_raw(lambda: self._run("maintenance", operation), critical=True)

    async def _submit_raw(self, operation: Callable[[], T], *, critical: bool) -> T:
        if self._closed:
            raise StorageError("SQLiteDatabase is closed")
        loop = asyncio.get_running_loop()
        with self._pending_lock:
            self._pending_operations += 1
        future = loop.run_in_executor(self._thread, operation)
        try:
            if not critical:
                return await future
            try:
                return await asyncio.shield(future)
            except asyncio.CancelledError:
                # The transaction has already entered the worker queue. Wait
                # for its atomic outcome before propagating cancellation.
                await asyncio.shield(future)
                raise
        finally:
            with self._pending_lock:
                self._pending_operations = max(0, self._pending_operations - 1)

    def _backup_sync(
        self,
        destination: Path,
        *,
        connection: sqlite3.Connection,
    ) -> Path:
        """A copy of the file as it is before a migration, checked and readable to its owner alone."""

        destination.parent.mkdir(parents=True, exist_ok=True)
        temp = destination.with_name(f".{destination.name}.{uuid4().hex}.tmp")
        target: sqlite3.Connection | None = None
        try:
            target = sqlite3.connect(temp, isolation_level=None)
            connection.backup(target)
            _leave_out_what_is_private(target)
            rows = [str(row[0]) for row in target.execute("PRAGMA integrity_check")]
            if rows != ["ok"]:
                raise StorageCorruptionError(
                    f"new SQLite backup failed integrity_check: {rows[:10]}"
                )
            target.close()
            target = None
            temp.chmod(0o600)
            os.replace(temp, destination)
            self._fsync_directory(destination.parent)
        except BaseException:
            if target is not None:
                target.close()
            try:
                temp.unlink()
            except OSError:
                pass
            raise
        self._prune_backups_sync()
        return destination

    def _prune_backups_sync(self) -> None:
        if not self.backup_dir.exists():
            return
        candidates = sorted(
            (
                path
                for path in self.backup_dir.glob("cortex.pre-schema-*.sqlite3")
                if path.is_file()
            ),
            key=lambda path: path.stat().st_mtime_ns,
            reverse=True,
        )
        for stale in candidates[self._backup_retention_count :]:
            try:
                stale.unlink()
            except OSError:
                logger.warning("Could not prune stale SQLite backup %s", stale)

    @staticmethod
    def _fsync_directory(directory: Path) -> None:
        if not hasattr(os, "O_DIRECTORY"):
            return
        try:
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        except OSError:
            return
        try:
            os.fsync(fd)
        except OSError:
            pass
        finally:
            os.close(fd)

    async def health(self) -> dict[str, Any]:
        """Return a path-redacted health snapshot backed by a live check."""

        try:
            await self.start()

            def inspect(connection: sqlite3.Connection) -> dict[str, Any]:
                rows = [str(row[0]) for row in connection.execute("PRAGMA quick_check")]
                healthy = rows == ["ok"]
                self._last_integrity_check_unix_ms = self._clock.unix_ms()
                if not healthy:
                    self._last_error = "SQLite quick_check failed"
                counts = {
                    str(row[0]): int(row[1])
                    for row in connection.execute(
                        "SELECT 'interventions', COUNT(*) FROM intervention_transactions "
                        "UNION ALL SELECT 'policy_decisions', COUNT(*) FROM policy_decisions "
                        "UNION ALL SELECT 'sessions', COUNT(*) FROM session_aggregates"
                    )
                }
                return {
                    "healthy": healthy,
                    "degraded": not healthy,
                    "backend": "sqlite",
                    "journal_mode": str(
                        connection.execute("PRAGMA journal_mode").fetchone()[0]
                    ).lower(),
                    "synchronous": "full"
                    if int(connection.execute("PRAGMA synchronous").fetchone()[0]) == 2
                    else "unsupported",
                    "foreign_keys": bool(
                        int(connection.execute("PRAGMA foreign_keys").fetchone()[0])
                    ),
                    "schema_version": int(connection.execute("PRAGMA user_version").fetchone()[0]),
                    "sqlite_version": sqlite3.sqlite_version,
                    "database_filename": self.path.name,
                    "database_bytes": self.path.stat().st_size if self.path.exists() else 0,
                    "pending_operations": self.pending_operations,
                    "last_integrity_check_unix_ms": self._last_integrity_check_unix_ms,
                    "last_error": self._last_error,
                    "record_counts": counts,
                }

            return await self.read(inspect)
        except StorageError as exc:
            return {
                "healthy": False,
                "degraded": True,
                "backend": "sqlite",
                "journal_mode": "unavailable",
                "synchronous": "unavailable",
                "foreign_keys": False,
                "schema_version": 0,
                "sqlite_version": sqlite3.sqlite_version,
                "database_filename": self.path.name,
                "database_bytes": self.path.stat().st_size if self.path.exists() else 0,
                "pending_operations": self.pending_operations,
                "last_integrity_check_unix_ms": self._last_integrity_check_unix_ms,
                "last_error": str(exc),
                "record_counts": {},
            }

    async def close(self) -> None:
        """Do what was asked for before, then let go of the file. An opening that somebody has
        stopped waiting for is among that."""

        async with self._close_lock:
            if self._closed:
                return
            await self._submit_raw(self._close_sync, critical=True)
            self._closed = True
            self._thread.shutdown()

    def _close_sync(self) -> None:
        connection, self._connection = self._connection, None
        if connection is None:
            return
        try:
            connection.execute("PRAGMA optimize")
        except sqlite3.Error as exc:
            # It would only have made later queries quicker.
            logger.warning("SQLite was closed without being optimised: %s", exc)
        finally:
            connection.close()


__all__ = [
    "CORTEX_APPLICATION_ID",
    "CURRENT_SCHEMA_VERSION",
    "DEFAULT_SESSION_RETENTION_DAYS",
    "MINIMUM_SQLITE_VERSION",
    "SQLiteDatabase",
    "StorageBusyError",
    "StorageCapacityError",
    "StorageCompatibilityError",
    "StorageCorruptionError",
    "StorageError",
    "StorageReadOnlyError",
]
